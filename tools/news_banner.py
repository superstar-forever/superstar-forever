#!/usr/bin/env python3
"""Draw the lobby news banner: the game's title logo as "SUPER STAR Forever" + the group's name, and a link line.

Usage: tools/news_banner.py --game <id> [OUT.png]   (preview; the default is work/<game>/news-banner.png)

tools/build-server-data.py calls draw() and puts the result at
server-data/cdn/offline.local/news/offline-edition.png, the image of the Promotion.getNewsData entry in
games/<game>/api-overrides.json. The logo is the title screen's, two textures in the game's Unity
data ("SUPER STAR" and the group's name), read with UnityPy from work/<game>/unpacked/, so the
picture isn't in git. "Forever" follows "SUPER STAR" at the height of its letters; below the group's name,
"Project page ›" with the repository's address next to it, smaller and dimmer (the banner opens it,
games/<game>/api-overrides.json). The text is set in Montserrat (tools/fonts/, SIL Open Font License),
close to the group-name lettering. game.json "newsBannerColors": the background gradient.

The lobby slot is about 2.7:1 and stretches the image to fill it; its page dots sit at the bottom
center, just below the link line.
"""

import random, sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from game import ROOT

W, H = 680, 250
LOGO_PARTS = ("title_logo_left", "title_logo_right")  # stacked like on the title screen
FOREVER = "Forever"
LINK_TEXT = "Project page ›"
LINK_URL = "github.com/superstar-forever"
FONT = ROOT / "tools/fonts/Montserrat.ttf"


def logo_parts(game) -> list[Image.Image]:
    """The title logo textures, found by name in the game's Unity data files."""
    import UnityPy

    data = game.unpacked / "base/assets/bin/Data"
    found = {}
    names = [n.encode() for n in LOGO_PARTS]
    for path in sorted(p for p in data.iterdir() if p.is_file()):
        blob = path.read_bytes()
        if not any(n in blob for n in names):  # loading every file with UnityPy takes minutes
            continue
        for obj in UnityPy.load(str(path)).objects:
            if obj.type.name != "Texture2D":
                continue
            tex = obj.read()
            if tex.m_Name in LOGO_PARTS and tex.m_Name not in found:
                found[tex.m_Name] = tex.image.convert("RGBA")
        if len(found) == len(LOGO_PARTS):
            return [found[n] for n in LOGO_PARTS]
    raise SystemExit(
        f"news banner: textures {', '.join(n for n in LOGO_PARTS if n not in found)} "
        f"not found in {data} (run tools/unpack.sh first)"
    )


def background(left, right) -> Image.Image:
    img = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(img)
    for x in range(W):
        t = x / (W - 1)
        d.line([(x, 0), (x, H)], fill=tuple(int(a + (b - a) * t) for a, b in zip(left, right)) + (255,))
    rnd = random.Random(3)
    sparkles = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sparkles)
    for _ in range(60):
        x, y, r = rnd.randrange(W), rnd.randrange(H), rnd.choice([1, 1, 2, 3])
        sd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randrange(60, 170)))
    return Image.alpha_composite(img, sparkles)


def with_shadow(img: Image.Image, layer: Image.Image) -> Image.Image:
    """Composite a white layer over img with a soft dark shadow, so it reads on light colors too."""
    alpha = layer.getchannel("A")
    shadow = Image.new("RGBA", layer.size, (20, 10, 60, 0))
    shadow.putalpha(alpha.point(lambda a: a * 0.55).filter(ImageFilter.GaussianBlur(4)))
    moved = Image.new("RGBA", img.size, (0, 0, 0, 0))
    moved.paste(shadow, (2, 3))
    return Image.alpha_composite(Image.alpha_composite(img, moved), layer)


def font(size, weight):
    f = ImageFont.truetype(str(FONT), size)
    f.set_variation_by_axes([weight])
    return f


def letters_box(img: Image.Image):
    """Right edge of the lettering in the SUPER STAR texture and the rows of its last letters ("STAR").
    Letter columns have enough opaque pixels; from the last one, the letter's thin end runs on to the first
    empty column, so a decoration line after a gap (SSGF's) isn't part of it."""
    px = img.getchannel("A").load()
    w, h = img.size
    cols = [x for x in range(w) if sum(1 for y in range(h) if px[x, y] > 128) >= h * 0.25]
    right = cols[-1]
    while right + 1 < w and any(px[right + 1, y] > 0 for y in range(h)):
        right += 1
    star = range(max(0, right - (right - cols[0]) // 3), right + 1)
    rows = [y for y in range(h) if any(px[x, y] > 128 for x in star)]
    return right + 1, rows[0], rows[-1]


def draw(game, out: Path):
    left, right = logo_parts(game)
    left = left.crop((0, 0, letters_box(left)[0], left.height))
    colors = [tuple(int(c[i : i + 2], 16) for i in (0, 2, 4)) for c in game.cfg["newsBannerColors"]]
    img = background(*colors)

    # Logo block: both parts at one scale, stacked and left-aligned, filling the banner's height (minus a margin
    # for the slot's frame), and narrower if "SUPER STAR Forever" wouldn't fit the width.
    margin = round(H * 0.09)
    gap_r, text_r = 0.18, 0.36  # gaps and link size, relative to the height of the group name
    weight = 800
    unit_h = left.height + right.height * (1 + 3 * gap_r) + right.height * text_r * 0.75
    scale = min((H - 2 * margin) / unit_h, (W - 2 * margin) / right.width)
    l0, r0 = left, right
    while True:
        left = l0.resize((round(l0.width * scale), round(l0.height * scale)), Image.LANCZOS)
        right = r0.resize((round(r0.width * scale), round(r0.height * scale)), Image.LANCZOS)
        _, top, bottom = letters_box(left)
        size = 10  # "Forever"'s capital height = the height of the STAR letters
        while (b := font(size, weight).getbbox("F"))[3] - b[1] < bottom - top + 1:
            size += 1
        if left.width + round(left.height * 0.3) + font(size, weight).getlength(FOREVER) <= W - 2 * margin:
            break
        scale *= 0.97
    gap = round(right.height * gap_r)
    forever = font(size, weight)

    link = font(round(right.height * text_r), 700)
    url = font(round(right.height * text_r * 0.62), 600)
    box = link.getbbox(LINK_TEXT)
    # The link line keeps clear of the slot's page dots (bottom center, about 0.93 of the height): a smaller gap
    # above it, and the block a little above the middle.
    link_gap = round(gap * 1.4)
    block_h = left.height + gap + right.height + link_gap + box[3] - box[1]
    x0, y0 = margin, max(round(margin * 0.75), (H - block_h) // 2 - round(H * 0.025))

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    layer.alpha_composite(left, (x0, y0))
    d.text((x0 + left.width + round(left.height * 0.3), y0 + top - forever.getbbox("F")[1]), FOREVER, font=forever,
           fill=(255, 255, 255, 255))  # its capitals' top level with the STAR letters'
    layer.alpha_composite(right, (x0, y0 + left.height + gap))
    tx, ty = x0 + round(scale * 4), y0 + left.height + gap + right.height + link_gap - box[1]
    d.text((tx, ty), LINK_TEXT, font=link, fill=(255, 255, 255, 255))
    arrow = link.getbbox("›")
    ub = url.getbbox(LINK_URL)  # the address, centered vertically on the arrow
    d.text((tx + link.getlength(LINK_TEXT) + round(link.size * 0.45), ty + (arrow[1] + arrow[3] - ub[1] - ub[3]) / 2),
           LINK_URL, font=url, fill=(255, 255, 255, 190))

    img = with_shadow(img, layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out, optimize=True)


def draw_backup(game, out: Path):
    """Second banner, for the save page (http://127.0.0.1:<port>/): a download icon and "Back up your save",
    on the game's gradient in reverse, left-aligned like the first banner."""
    colors = [tuple(int(c[i : i + 2], 16) for i in (0, 2, 4)) for c in game.cfg["newsBannerColors"]]
    img = background(*reversed(colors))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    white = (255, 255, 255, 255)
    margin = round(H * 0.09)

    # Icon: an arrow into a tray, in a ring.
    r = round(H * 0.27)
    cx, cy = margin + r, H // 2
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=white, width=7)
    stem_top, stem_bottom = cy - round(r * 0.5), cy + round(r * 0.12)
    d.line([(cx, stem_top), (cx, stem_bottom)], fill=white, width=9)
    head = round(r * 0.28)
    d.polygon(
        [(cx - head, stem_bottom - head + 6), (cx + head, stem_bottom - head + 6), (cx, stem_bottom + 10)], fill=white
    )
    tray_y, tray_w = cy + round(r * 0.42), round(r * 0.55)
    d.line([(cx - tray_w, tray_y), (cx + tray_w, tray_y)], fill=white, width=8)

    title, sub = font(52, 800), font(25, 600)
    x = cx + r + round(H * 0.12)
    lines = [("Back up", title), ("your save", title)]
    heights = [f.getbbox(t)[3] - f.getbbox(t)[1] for t, f in lines]
    sub_text = "Download or restore it in your browser"
    while sub.getlength(sub_text) > W - x - margin:  # fit the width
        sub = font(sub.size - 1, 600)
    sub_h = sub.getbbox(sub_text)[3] - sub.getbbox(sub_text)[1]
    gap = 10
    block = sum(heights) + gap + 18 + sub_h
    y = (H - block) // 2
    for (t, f), h in zip(lines, heights):
        d.text((x, y - f.getbbox(t)[1]), t, font=f, fill=white)
        y += h + gap
    d.text((x, y + 8 - sub.getbbox(sub_text)[1]), sub_text, font=sub, fill=(255, 255, 255, 230))

    img = with_shadow(img, layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out, optimize=True)


if __name__ == "__main__":
    from game import select

    game, argv = select()
    out = Path(argv[1]) if len(argv) > 1 else game.work / "news-banner.png"
    draw(game, out)
    backup = out.with_name(out.stem + "-backup" + out.suffix)
    draw_backup(game, backup)
    print(out, backup)
