//! Offline replacement server for Dalcomsoft's SuperStar games.
//!
//! Routes:
//!   GET  /health                          -> "ok"
//!   GET  /                                -> save page: back up and restore in the phone's browser
//!   GET  /save                            -> the player's save (read-only, cards omitted)
//!   GET  /save/export                     -> the whole save as a download (<game>-save-<date>.json)
//!   GET  /save/full, PUT /save/full       -> export / replace the whole save (tools/save.py, save page)
//! The save routes answer only for Host 127.0.0.1/localhost (or the public URL's host), and the save
//! is replaced only by PUT: a website open in the phone's browser can't send either without asking.
//!   GET  .../manifest/<version>.txt       -> startup manifest (points the game at us)
//!   GET  /cdn/<host>/<path>               -> game files (images, songs, charts, master data)
//!   POST anything else                    -> RPC API (see api.rs)

#[cfg(target_os = "android")]
pub mod android;
pub mod api;
pub mod assets;
pub mod crypto;
pub mod data;
pub mod http;
pub mod progression;
pub mod state;

use std::io::Write;
use std::path::PathBuf;
use std::sync::Arc;
use http::{Request, Response};

pub struct Config {
    /// server-data/ folder, or the zip(s) holding it (the data split APKs on Android).
    pub data: Vec<PathBuf>,
    /// Address to listen on, e.g. "127.0.0.1:18384" or "0.0.0.0:18384".
    pub bind: String,
    /// Base URL the game should use to reach us, e.g. "http://192.168.1.10:18384".
    pub public_url: String,
    /// Save file for the player.
    pub save: PathBuf,
    /// Optional log file (in addition to stderr).
    pub log: Option<PathBuf>,
}

struct App {
    assets: assets::Assets,
    api: api::Api,
    log: Option<std::sync::Mutex<std::fs::File>>,
    /// server.json "game" and "title" (tools/build-server-data.py), for the save page and file name.
    game: String,
    title: String,
    /// Android package (server.json "package"), for the save page's "Open the game" link.
    package: String,
    /// Banner gradient (server.json "colors", game.json "newsBannerColors"), as CSS colors.
    colors: [String; 2],
    /// Hosts the save routes answer for.
    local_hosts: Vec<String>,
}

impl App {
    fn log(&self, line: &str) {
        eprintln!("{line}");
        if let Some(f) = &self.log {
            if let Ok(mut f) = f.lock() {
                let _ = writeln!(f, "{} {line}", state::now_ms());
            }
        }
    }
}

/// Starts the server and blocks forever (or until binding fails).
pub fn run(cfg: Config) -> Result<(), String> {
    let data = data::DataSource::open(&cfg.data)
        .map_err(|e| format!("cannot open data {:?}: {e}", cfg.data))?;
    let key = data.read("game.key").ok_or("game.key missing from the data (tools/build-server-data.py)")?;
    crypto::set_key(&key)?;
    let assets = assets::Assets::new(data, &cfg.public_url);

    let defaults = assets
        .data()
        .read("api-defaults.json")
        .and_then(|b| serde_json::from_slice::<serde_json::Value>(&b).ok())
        .and_then(|v| v.as_object().cloned())
        .unwrap_or_default();
    let prog = progression::Progression::load(&assets);
    let card_count = prog.card_count();
    let player_default = defaults
        .get("Account.login")
        .map(|l| l["user"].clone())
        .unwrap_or_default();
    let state = state::State::load_or_create(cfg.save.clone(), player_default, &prog);
    let profile_codes: Vec<i64> = assets
        .table("ProfileData")
        .and_then(|t| t.as_array().cloned())
        .unwrap_or_default()
        .iter()
        .filter_map(|p| p["code"].as_i64())
        .collect();

    // A log that can't be opened must not keep the server from starting: on a phone's very first
    // start, Android/data/<package>/files doesn't exist yet when the server inside the app starts
    // (Unity creates it a moment later), so the game showed "Please relaunch".
    let log = cfg.log.as_ref().and_then(|p| {
        match std::fs::OpenOptions::new().create(true).append(true).open(p) {
            Ok(f) => Some(std::sync::Mutex::new(f)),
            Err(e) => {
                eprintln!("superstar-server: cannot open log {}: {e} (continuing without)", p.display());
                None
            }
        }
    });
    let server_cfg: serde_json::Value = assets
        .data()
        .read("server.json")
        .and_then(|b| serde_json::from_slice(&b).ok())
        .unwrap_or_default();
    let game = server_cfg["game"].as_str().unwrap_or("superstar").to_string();
    let title = server_cfg["title"].as_str().unwrap_or("SuperStar").to_string();
    let color = |i: usize, default: &str| {
        let c = server_cfg["colors"][i].as_str().unwrap_or(default);
        let hex = if c.len() == 6 && c.chars().all(|ch| ch.is_ascii_hexdigit()) { c } else { default };
        format!("#{hex}")
    };
    let colors = [color(0, "6a4fd8"), color(1, "d070b8")];
    let package = server_cfg["package"].as_str().unwrap_or("").to_string();
    let package = if package.chars().all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '_') { package } else { String::new() };
    let public_host = cfg.public_url.split("://").nth(1).unwrap_or("").split(['/', ':']).next().unwrap_or("").to_string();
    let local_hosts = vec!["127.0.0.1".to_string(), "localhost".to_string(), public_host];
    let app = Arc::new(App { assets, api: api::Api::new(defaults, state, profile_codes, prog), log, game, title, package, colors, local_hosts });
    let listener = std::net::TcpListener::bind(&cfg.bind).map_err(|e| format!("bind {}: {e}", cfg.bind))?;
    app.log(&format!(
        "superstar-server listening on {} (public URL {}), {} cards, data {}",
        cfg.bind, cfg.public_url, card_count, cfg.data.iter().map(|p| p.display().to_string()).collect::<Vec<_>>().join(", ")
    ));
    http::serve(listener, move |req| handle(&app, req));
    Ok(())
}

fn handle(app: &App, req: &Request) -> Response {
    let path = req.url.split('?').next().unwrap_or("").to_string();
    let get = req.method == "GET" || req.method == "HEAD";
    let save_route = path == "/" || path == "/save" || path.starts_with("/save/");
    let host = req.header("Host").unwrap_or("").rsplit_once(':').map_or(req.header("Host").unwrap_or(""), |(h, _)| h);
    if save_route && !app.local_hosts.iter().any(|h| h == host) {
        return Response::new(b"forbidden\n".to_vec()).with_status(403);
    }

    if get && path == "/health" {
        Response::new(b"ok".to_vec())
    } else if get && path == "/" {
        let page = include_str!("save_page.html")
            .replace("{{TITLE}}", &html_escape(&app.title))
            .replace("{{COLOR1}}", &app.colors[0])
            .replace("{{COLOR2}}", &app.colors[1])
            .replace("{{PACKAGE}}", &app.package);
        Response::new(page.into_bytes()).with_type("text/html; charset=utf-8")
    } else if get && path == "/save/export" {
        let body = serde_json::to_vec_pretty(&app.api.export_save()).unwrap_or_default();
        let name = format!("{}-save-{}.json", app.game, state::today());
        Response::new(body)
            .with_type("application/json")
            .with_header("Content-Disposition", &format!("attachment; filename=\"{name}\""))
    } else if get && path == "/save/full" {
        let body = serde_json::to_vec_pretty(&app.api.export_save()).unwrap_or_default();
        Response::new(body).with_type("application/json")
    } else if req.method == "PUT" && path == "/save/full" {
        match app.api.import_save(&req.body) {
            Ok(()) => {
                app.log("PUT /save/full -> save replaced");
                quit_game_soon();
                Response::new(b"ok, restart the game to see the changes\n".to_vec())
            }
            Err(e) => Response::new(format!("{e}\n").into_bytes()).with_status(400),
        }
    } else if path == "/save/full" {
        Response::new(b"use PUT to replace the save\n".to_vec()).with_status(405)
    } else if get && path == "/save" {
        let body = serde_json::to_vec_pretty(&app.api.save_summary()).unwrap_or_default();
        Response::new(body).with_type("application/json")
    } else if get && path.contains("/manifest/") {
        app.log(&format!("GET {path} -> manifest"));
        Response::new(app.assets.manifest()).with_type("application/json")
    } else if get && path.starts_with("/cdn/") {
        // Names with non-ASCII characters (e.g. SSGF's "回LABYRINTH.png") arrive percent-encoded.
        match app.assets.cdn_file(&percent_decode(&path["/cdn/".len()..])) {
            Some(bytes) => {
                if std::env::var_os("SUPERSTAR_LOG_CDN").is_some() {
                    app.log(&format!("GET {path} -> {} bytes", bytes.len()));
                }
                Response::new(bytes).with_type(assets::content_type(&path))
            }
            None => {
                app.log(&format!("GET {path} -> 404"));
                Response::new(b"not found".to_vec()).with_status(404)
            }
        }
    } else if req.method == "POST" {
        let reply = app.api.handle(&app.assets, &req.body, req.header("X-SuperStar-AES-IV"));
        app.log(&format!("API {}", reply.log));
        Response::new(reply.body).with_type("application/json")
    } else {
        app.log(&format!("{} {path} -> 404", req.method));
        Response::new(b"not found".to_vec()).with_status(404)
    }
}

/// The game keeps its own copy of the player until it logs in again. Inside the app (Android) the server
/// shares the game's process, so after a restore it closes the game; elsewhere the player restarts it.
/// `_exit`, not `std::process::exit`: exit() runs Unity's C++ destructors while the game's threads are still
/// running, which crashed, and Unity's crash handler then left the process hanging.
fn quit_game_soon() {
    #[cfg(target_os = "android")]
    std::thread::spawn(|| {
        extern "C" {
            fn _exit(status: i32) -> !;
        }
        std::thread::sleep(std::time::Duration::from_millis(1500));
        unsafe { _exit(0) }
    });
}

fn html_escape(s: &str) -> String {
    s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;")
}

/// Decodes %XX escapes (UTF-8); anything malformed is kept as it is.
fn percent_decode(s: &str) -> String {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' && i + 2 < b.len() {
            let hex = |c: u8| (c as char).to_digit(16);
            if let (Some(h), Some(l)) = (hex(b[i + 1]), hex(b[i + 2])) {
                out.push((h * 16 + l) as u8);
                i += 3;
                continue;
            }
        }
        out.push(b[i]);
        i += 1;
    }
    String::from_utf8(out).unwrap_or_else(|_| s.to_string())
}
