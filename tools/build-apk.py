#!/usr/bin/env python3
"""Build the patched, signed split APKs.

Usage: tools/build-apk.py --game <id> --server http://127.0.0.1:18384  (server on the host, see below)
       tools/build-apk.py --game <id> --embedded                        (server inside the APK)

  --server URL   where the game fetches its startup manifest (the local server). It must fit
                 in the length of the original URL (67 characters for SSOMG); it's padded with a filler
                 path the server ignores. For a server on the PC, use http://127.0.0.1:<port> (game.json
                 "port") with `adb reverse tcp:<port> tcp:<port>`: the same address as the server inside
                 the game, so the tables the game caches (they contain the server's address) stay valid
                 when switching between both kinds of builds. Start the server with the same
                 --public-url. Other examples: http://10.0.2.2:18384 (emulator -> host), http://192.168.1.10:18384.

Output: build/<game>/apk/base.apk and config.arm64_v8a.apk, aligned and signed with
keys/<game>.keystore (created on first run). Install both together:
  adb install-multiple build/<game>/apk/base.apk build/<game>/apk/config.arm64_v8a.apk

Changes made:
  base.apk    the file holding the manifest URL (game.json "manifestHeadFile": a KeyVault asset in
              SSOMG, global-metadata.dat in SSGF): every copy of the URL prefix ("manifestHead")
              -> --server (same length, so the file keeps its layout)
              bundled CSV tables (e.g. the loading screen's group logos): CDN URLs whose file is in the
              mirror -> the server's /cdn/<host>/ (bundled_csv_urls)
              AndroidManifest.xml: prompt/ad permissions renamed (DISABLED_PERMISSIONS);
              minSdkVersion raised to 21 (MIN_SDK) where lower, so bundletool doesn't add a
              standalone APK for pre-Lollipop phones (SSW: 19, a 2.3 GB extra copy of everything)
              classes*.dex (game.json "noPhoneCallListener"): UnityPlayer.addPhoneCallListener returns
              at once. Unity calls it on resume after the audio route changes (e.g. a Bluetooth
              headset connected while the game was in the background) and it needs READ_PHONE_STATE,
              which is disabled above: the SecurityException aborts the game.
              Unity data files (game.json "assetPatches", e.g. games/ssw/asset-patches.json): byte
              patches at file offsets, e.g. scene objects switched off or moved
  config.apk  lib/arm64-v8a/libil2cpp.so -> build/<game>/libil2cpp.so (tools/apply-patches.py)
"""

import argparse, os, shutil, subprocess, sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from game import ROOT, select

GAME, _ = select()
SDK = Path(os.environ.get("ANDROID_HOME") or sys.exit("set ANDROID_HOME to the Android SDK"))
BUILD_TOOLS = sorted((SDK / "build-tools").iterdir())[-1]
OUT = GAME.build / "apk"
UNPACKED = GAME.unpacked / "apks"
KEYSTORE = GAME.keystore
KEY_PASS = f"{GAME.id}-forever"  # local signing key, not a secret
HEAD_FILE = GAME["manifestHeadFile"]
ORIGINAL_MANIFEST_HEAD = GAME["manifestHead"].encode()


def manifest_head(server: str) -> bytes:
    """Same-length replacement; the game appends 'real/manifest/<version>.txt'."""
    base = server.rstrip("/")
    room = len(ORIGINAL_MANIFEST_HEAD) - len(base) - 2  # two slashes around the filler
    if room < 1:
        sys.exit(f"--server too long: max {len(ORIGINAL_MANIFEST_HEAD) - 3} characters")
    head_b = f"{base}/{(f'{GAME.id}-forever-' * 8)[:room]}/".encode()
    assert len(head_b) == len(ORIGINAL_MANIFEST_HEAD), (head_b, len(head_b))
    return head_b


# Permissions that cause runtime prompts (or only serve ads/tracking). They are renamed in
# the binary AndroidManifest.xml to names Android doesn't know, so they're never granted
# and requests for them are denied without a prompt.
DISABLED_PERMISSIONS = [
    "android.permission.READ_PHONE_STATE",
    "android.permission.POST_NOTIFICATIONS",
    "android.permission.CAMERA",
    "android.permission.READ_MEDIA_IMAGES",
    "android.permission.READ_MEDIA_VIDEO",
    "android.permission.READ_MEDIA_AUDIO",
    "android.permission.READ_EXTERNAL_STORAGE",
    "android.permission.WRITE_EXTERNAL_STORAGE",
    "android.permission.ACCESS_ADSERVICES_AD_ID",
    "android.permission.ACCESS_ADSERVICES_ATTRIBUTION",
    "android.permission.ACCESS_ADSERVICES_TOPICS",
    "com.google.android.gms.permission.AD_ID",
]


def disable_permissions(axml: bytes) -> bytes:
    """Same-length rename inside the manifest's UTF-16 string pool: the leading 'android.'
    or 'com.' becomes 'disabled' / 'off.'. Matches whole pool entries only (length prefix
    + string + terminator), so substrings of other strings are untouched."""
    for perm in DISABLED_PERMISSIONS:
        old = perm.encode("utf-16-le")
        new_name = ("disabled" + perm[8:]) if perm.startswith("android.") else ("off." + perm[4:])
        new = new_name.encode("utf-16-le")
        assert len(new) == len(old)
        entry = len(perm).to_bytes(2, "little") + old + b"\0\0"
        n = axml.count(entry)
        if n == 0:
            continue  # this game doesn't request it
        if n > 1:
            sys.exit(f"permission {perm} found {n} times in AndroidManifest.xml")
        axml = axml.replace(entry, len(perm).to_bytes(2, "little") + new + b"\0\0")
    return axml


MIN_SDK = 21  # split APKs need Android 5; arm64 phones have at least that anyway
MIN_SDK_ATTR = 0x0101020C  # android:minSdkVersion


def raise_min_sdk(axml: bytes) -> bytes:
    """Set android:minSdkVersion in the binary manifest to MIN_SDK if it's lower (in place:
    the attribute's typed int value)."""
    import struct

    out = bytearray(axml)
    res_ids, found = [], 0
    pos = struct.unpack_from("<H", axml, 2)[0]  # skip the file header
    while pos < len(axml):
        ctype, hsize, csize = struct.unpack_from("<HHI", axml, pos)
        if ctype == 0x0180:  # resource map: string index -> resource id
            res_ids = list(struct.unpack_from(f"<{(csize - hsize) // 4}I", axml, pos + hsize))
        elif ctype == 0x0102:  # start element
            attr_start, attr_size, attr_count = struct.unpack_from("<HHH", axml, pos + hsize + 8)
            for i in range(attr_count):
                a = pos + hsize + attr_start + i * attr_size
                name = struct.unpack_from("<I", axml, a + 4)[0]
                if name < len(res_ids) and res_ids[name] == MIN_SDK_ATTR:
                    dtype, value = struct.unpack_from("<BI", axml, a + 15)
                    if dtype not in (0x10, 0x11):
                        sys.exit(f"minSdkVersion isn't an int (type {dtype:#x})")
                    if value < MIN_SDK:
                        print(f"minSdkVersion {value} -> {MIN_SDK}")
                        struct.pack_into("<I", out, a + 16, MIN_SDK)
                    found += 1
        pos += csize
    if found != 1:
        sys.exit(f"minSdkVersion found {found} times in AndroidManifest.xml")
    return bytes(out)


def uleb128(data: bytes, pos: int):
    value = shift = 0
    while True:
        b = data[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        shift += 7
        if b < 0x80:
            return value, pos


def dex_method_code(dex: bytes, cls: str, method: str):
    """Offset of the code_item of cls.method (any signature) in a dex file, or None."""
    import struct

    def u32(off):
        return struct.unpack_from("<I", dex, off)[0]

    (str_n, str_off, type_n, type_off, _, _, _, _, meth_n, meth_off, cls_n, cls_off) = struct.unpack_from(
        "<12I", dex, 0x38
    )

    def string(i):
        _, pos = uleb128(dex, u32(str_off + 4 * i))
        return dex[pos : dex.index(b"\0", pos)].decode("utf-8", "replace")

    def type_name(i):
        return string(u32(type_off + 4 * i))

    for c in range(cls_n):
        entry = cls_off + 32 * c
        if type_name(u32(entry)) != cls:
            continue
        pos = u32(entry + 24)  # class_data_off
        if not pos:
            return None
        counts = []
        for _ in range(4):
            n, pos = uleb128(dex, pos)
            counts.append(n)
        for _ in range(counts[0] + counts[1]):  # fields
            _, pos = uleb128(dex, pos)
            _, pos = uleb128(dex, pos)
        idx = 0
        for group in (counts[2], counts[3]):  # direct, virtual methods
            idx = 0
            for _ in range(group):
                diff, pos = uleb128(dex, pos)
                _, pos = uleb128(dex, pos)
                code, pos = uleb128(dex, pos)
                idx += diff
                name_idx = u32(meth_off + 8 * idx + 4)
                if string(name_idx) == method and code:
                    return code
        return None
    return None


def stub_method(dex: bytes, cls: str, method: str):
    """Make cls.method (void) return at once: its first instruction becomes return-void.
    Recomputes the dex signature and checksum. None if the method isn't in this dex."""
    import hashlib, struct, zlib

    code = dex_method_code(dex, cls, method)
    if code is None:
        return None
    insns = code + 16
    out = bytearray(dex)
    struct.pack_into("<H", out, insns, 0x000E)  # return-void
    out[12:32] = hashlib.sha1(out[32:]).digest()
    struct.pack_into("<I", out, 8, zlib.adler32(bytes(out[12:])))
    return bytes(out)


def asset_patches(base_apk: Path) -> dict:
    """game.json "assetPatches": {path in base.apk: patched bytes}. Checks the original bytes."""
    import json

    if not GAME.cfg.get("assetPatches"):
        return {}
    spec = json.load(open(GAME.dir / GAME.cfg["assetPatches"], encoding="utf-8"))
    files = {}
    with zipfile.ZipFile(base_apk) as z:
        for patch in spec["patches"]:
            name = patch["file"]
            data = files.setdefault(name, bytearray(z.read(name)))
            off = int(patch["offset"], 16)
            orig, new = bytes.fromhex(patch["original"]), bytes.fromhex(patch["patched"])
            assert len(orig) == len(new), patch["name"]
            if data[off : off + len(orig)] != orig:
                sys.exit(f"asset patch {patch['name']}: original bytes don't match at {name}+{off:#x}")
            data[off : off + len(new)] = new
            print(f"+ {patch['name']}: {name}+{off:#x}")
    return {name: bytes(data) for name, data in files.items()}


def bundled_csv_urls(base_apk: Path, server: str) -> dict:
    """CSV tables bundled in base.apk (e.g. assets/ss/image/emblem/loading.csv, the loading screen's emblems) hold
    CDN URLs the server never sees. URLs whose file is in the game's mirror point to the server's /cdn/<host>/
    instead, like the URLs the server rewrites in the tables; others stay. A loading screen whose images are on a
    dead CDN fails to load the game."""
    import re
    from urllib.parse import urlsplit

    def local(m):
        url = m.group(0).decode()
        u = urlsplit(url)
        path = GAME.mirror / u.netloc / re.sub("/+", "/", u.path).lstrip("/")
        return f"{server}/cdn/{u.netloc}{u.path}{'?' + u.query if u.query else ''}".encode() if path.is_file() else m.group(0)

    files = {}
    with zipfile.ZipFile(base_apk) as z:
        for name in z.namelist():
            if name.startswith("assets/") and name.endswith(".csv"):
                original = z.read(name)
                data = re.sub(rb"https?://[A-Za-z0-9.-]+/[^\s,\"]+", local, original)
                if data != original:
                    files[name] = data
                    print(f"{name}: CDN URLs -> {server}/cdn/")
    return files


def repack(src: Path, dst: Path, replace: dict, add: dict = None):
    """Copy a zip entry by entry (same compression), replacing some files, adding new ones
    (stored uncompressed, as native libs must be) and dropping the old signature."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            name = info.filename
            if name.startswith("META-INF/") and name.rsplit(".", 1)[-1] in ("SF", "RSA", "DSA", "EC", "MF"):
                continue
            data = replace.pop(name) if name in replace else zin.read(name)
            new = zipfile.ZipInfo(name, date_time=info.date_time)
            new.compress_type = info.compress_type
            new.external_attr = info.external_attr
            zout.writestr(new, data)
        for name, data in (add or {}).items():
            new = zipfile.ZipInfo(name, date_time=(1981, 1, 1, 1, 1, 2))
            new.compress_type = zipfile.ZIP_STORED
            new.external_attr = 0o644 << 16
            zout.writestr(new, data)
    if replace:
        sys.exit(f"entries not found in {src.name}: {list(replace)}")


def redirect_libmain(libmain: bytes) -> bytes:
    """libmain.so (loaded first by Unity) depends on libdl.so; rename that dependency to
    libss.so (same length) so our server library loads at process start. libss.so itself
    depends on libdl.so, so libmain still gets its symbols."""
    old, new = b"\0libdl.so\0", b"\0libss.so\0"
    if libmain.count(old) != 1:
        sys.exit("libdl.so dependency not found exactly once in libmain.so")
    return libmain.replace(old, new)


def align_and_sign(unsigned: Path, final: Path):
    aligned = unsigned.with_suffix(".aligned.apk")
    # -P 16: page-align uncompressed .so files to 16 KB (works on 4 KB and 16 KB devices).
    subprocess.run([str(BUILD_TOOLS / "zipalign"), "-f", "-P", "16", "4", str(unsigned), str(aligned)], check=True)
    subprocess.run(
        [
            str(BUILD_TOOLS / "apksigner"),
            "sign",
            "--ks",
            str(KEYSTORE),
            "--ks-pass",
            f"pass:{KEY_PASS}",
            "--out",
            str(final),
            str(aligned),
        ],
        check=True,
    )
    unsigned.unlink()
    aligned.unlink()
    for idsig in final.parent.glob(final.name + ".idsig"):
        idsig.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", help="manifest server URL (default with --embedded: http://127.0.0.1:<game.json port>)")
    ap.add_argument(
        "--embedded",
        action="store_true",
        help="ship the server inside the APK (build/<game>/libss.so from tools/build-android.sh)",
    )
    args = ap.parse_args()
    if args.embedded and not args.server:
        args.server = f"http://127.0.0.1:{GAME.cfg.get('port', 18384)}"
    if not args.server:
        ap.error("--server is required (or use --embedded)")

    OUT.mkdir(parents=True, exist_ok=True)
    if not KEYSTORE.exists():
        KEYSTORE.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "keytool",
                "-genkeypair",
                "-keystore",
                str(KEYSTORE),
                "-alias",
                GAME.id,
                "-storepass",
                KEY_PASS,
                "-keypass",
                KEY_PASS,
                "-keyalg",
                "RSA",
                "-keysize",
                "2048",
                "-validity",
                "36500",
                "-dname",
                f"CN={GAME.id.upper()} Offline",
            ],
            check=True,
        )

    # base.apk: manifest URL
    with zipfile.ZipFile(UNPACKED / "base.apk") as z:
        head_file = z.read(HEAD_FILE)
        manifest = z.read("AndroidManifest.xml")
    if ORIGINAL_MANIFEST_HEAD not in head_file:
        sys.exit(f"manifest URL not found in {HEAD_FILE}")
    head = manifest_head(args.server)
    print(f"manifest URL prefix: {head.decode()}")
    base_replace = {
        HEAD_FILE: head_file.replace(ORIGINAL_MANIFEST_HEAD, head),
        "AndroidManifest.xml": raise_min_sdk(disable_permissions(manifest)),
    }
    if GAME.cfg.get("noPhoneCallListener"):
        with zipfile.ZipFile(UNPACKED / "base.apk") as z:
            dexes = [n for n in z.namelist() if n.startswith("classes") and n.endswith(".dex")]
            patched = [(n, stub_method(z.read(n), "Lcom/unity3d/player/UnityPlayer;", "addPhoneCallListener")) for n in dexes]
        patched = [(n, d) for n, d in patched if d is not None]
        if len(patched) != 1:
            sys.exit(f"UnityPlayer.addPhoneCallListener found in {len(patched)} dex files")
        base_replace[patched[0][0]] = patched[0][1]
        print(f"{patched[0][0]}: UnityPlayer.addPhoneCallListener -> return-void")
    base_replace.update(asset_patches(UNPACKED / "base.apk"))
    base_replace.update(bundled_csv_urls(UNPACKED / "base.apk", args.server))
    repack(UNPACKED / "base.apk", OUT / "base.unsigned.apk", base_replace)
    align_and_sign(OUT / "base.unsigned.apk", OUT / "base.apk")

    # config.arm64_v8a.apk: patched libil2cpp.so
    subprocess.run([sys.executable, str(ROOT / "tools/apply-patches.py"), "--game", GAME.id], check=True)
    replace = {"lib/arm64-v8a/libil2cpp.so": (GAME.build / "libil2cpp.so").read_bytes()}
    add = {}
    if args.embedded:
        libss = GAME.build / "libss.so"
        if not libss.exists():
            sys.exit(f"{libss.relative_to(ROOT)} missing: run tools/build-android.sh {GAME.id} first")
        with zipfile.ZipFile(UNPACKED / "config.arm64_v8a.apk") as z:
            replace["lib/arm64-v8a/libmain.so"] = redirect_libmain(z.read("lib/arm64-v8a/libmain.so"))
        add["lib/arm64-v8a/libss.so"] = libss.read_bytes()
        print("embedded server: libss.so added, libmain.so -> libss.so")
    repack(UNPACKED / "config.arm64_v8a.apk", OUT / "config.unsigned.apk", replace, add)
    align_and_sign(OUT / "config.unsigned.apk", OUT / "config.arm64_v8a.apk")

    print(
        f"\nInstall: adb install-multiple {OUT.relative_to(ROOT)}/base.apk {OUT.relative_to(ROOT)}/config.arm64_v8a.apk"
    )


if __name__ == "__main__":
    main()
