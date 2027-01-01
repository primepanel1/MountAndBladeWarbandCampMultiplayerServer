//! The launcher's window. What it shows is ../ui; login, settings and starting
//! the game are done by ../helper.py, a hidden Python process that answers in
//! JSON lines (see there).
#![windows_subsystem = "windows"]

use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{mpsc, Mutex};
use tauri::{ipc::Response, AppHandle, Emitter, Manager, State, WebviewWindow, WindowEvent};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const HELPER: &str = "launcher_new/helper.py";

#[derive(Default)]
struct Helper {
    pipe: Mutex<Option<ChildStdin>>,
    waiting: Mutex<HashMap<u64, mpsc::Sender<Value>>>,
    next: AtomicU64,
    playing: AtomicBool,
    twice: AtomicBool,
}

fn problem(code: &str) -> Value {
    json!({ "code": code })
}

/// The folder with the game: the first one above this program that has the helper.
fn root() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    exe.ancestors().skip(1).find(|p| p.join(HELPER).is_file()).map(PathBuf::from)
}

fn start_helper(app: &AppHandle) -> Option<()> {
    let root = root()?;
    let own = root.join("python/python.exe");
    let mut command = if own.is_file() {
        Command::new(own)
    } else {
        // "py" without ".exe" misreads the command line Rust makes
        let mut py = Command::new("py.exe");
        py.arg("-3");
        py
    };
    // Only what goes wrong before the helper has opened its own log lands here.
    let logs = root.join("logs");
    let _ = std::fs::create_dir_all(&logs);
    let errors = std::fs::File::create(logs.join("launcher_start.log")).map_or(Stdio::null(), Stdio::from);
    let mut child = command
        .arg("-u")
        .arg(root.join(HELPER))
        .current_dir(&root)
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(errors)
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map_err(|e| std::fs::write(logs.join("launcher_start.log"), e.to_string()))
        .ok()?;
    let out = child.stdout.take()?;
    *app.state::<Helper>().pipe.lock().unwrap() = child.stdin.take();
    let app = app.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            if let Ok(message) = serde_json::from_str::<Value>(&line) {
                hear(&app, message);
            }
        }
        // The helper is gone: nobody will answer those still waiting.
        let helper = app.state::<Helper>();
        *helper.pipe.lock().unwrap() = None;
        helper.waiting.lock().unwrap().clear();
        helper.playing.store(false, Ordering::SeqCst);
        hide(&app, false);
    });
    Some(())
}

/// Out of the way while the player is on the map, back when the game is over.
fn hide(app: &AppHandle, away: bool) {
    let Some(w) = app.get_webview_window("main") else { return };
    if away {
        let _ = w.hide();
    } else if !w.is_visible().unwrap_or(false) {
        let _ = w.show();
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
}

fn hear(app: &AppHandle, message: Value) {
    let helper = app.state::<Helper>();
    if let Some(id) = message["id"].as_u64() {
        if let Some(who) = helper.waiting.lock().unwrap().remove(&id) {
            let _ = who.send(message);
        }
        return;
    }
    match message["event"].as_str() {
        Some("playing") => {
            let on = message["on"] == true;
            helper.playing.store(on, Ordering::SeqCst);
            hide(app, on);
        }
        Some("twice") => helper.twice.store(true, Ordering::SeqCst),
        Some("over") => {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }
        _ => {}
    }
    let _ = app.emit("helper", message);
}

/// One question to the helper, answered in a thread of its own.
#[tauri::command(async)]
fn ask(name: String, args: Value, helper: State<Helper>) -> Result<Value, Value> {
    let id = helper.next.fetch_add(1, Ordering::SeqCst);
    let (tell, answer) = mpsc::channel();
    helper.waiting.lock().unwrap().insert(id, tell);
    let line = format!("{}\n", json!({ "id": id, "name": name, "args": args }));
    let sent = match helper.pipe.lock().unwrap().as_mut() {
        Some(pipe) => pipe.write_all(line.as_bytes()).is_ok(),
        None => false,
    };
    if !sent {
        helper.waiting.lock().unwrap().remove(&id);
    }
    let gone = || problem(if helper.twice.load(Ordering::SeqCst) { "twice" } else { "helper" });
    let mut message = if sent { answer.recv().map_err(|_| gone())? } else { return Err(gone()) };
    if message["error"].is_object() {
        return Err(message["error"].take());
    }
    Ok(message["ok"].take())
}

/// The launcher's music, empty when this copy has none.
#[tauri::command(async)]
fn music() -> Response {
    let file = root().map(|r| r.join("launcher/audio/hall.mp3"));
    Response::new(file.and_then(|f| std::fs::read(f).ok()).unwrap_or_default())
}

#[tauri::command]
fn minimize(window: WebviewWindow) {
    let _ = window.minimize();
}

#[tauri::command]
fn close(window: WebviewWindow) {
    let _ = window.close();
}

#[link(name = "user32")]
extern "system" {
    fn MessageBoxW(owner: isize, text: *const u16, title: *const u16, kind: u32) -> i32;
}

/// For when there is no window to say it in.
fn no_window(why: &tauri::Error) {
    let text = format!(
        "Launcher penceresi açılamadı. Windows'ta \"Microsoft Edge WebView2\" kurulu olmalı.\n\n\
         The launcher's window could not be opened. \"Microsoft Edge WebView2\" has to be installed.\n\n{why}"
    );
    let wide = |s: &str| s.encode_utf16().chain([0]).collect::<Vec<u16>>();
    unsafe { MessageBoxW(0, wide(&text).as_ptr(), wide("War Of Realms").as_ptr(), 0x10) };
}

/// On a small screen (or one with everything enlarged) the same window, smaller.
fn fit(w: &WebviewWindow, width: f64, height: f64) {
    let Ok(Some(screen)) = w.current_monitor() else { return };
    let size = screen.size().to_logical::<f64>(screen.scale_factor());
    let part = (size.width / width).min((size.height - 48.0) / height);       // 48: the taskbar
    if part < 1.0 {
        let _ = w.set_size(tauri::LogicalSize::new(width * part, height * part));
        let _ = w.set_zoom(part);
        let _ = w.center();
    }
}

fn main() {
    let ended = tauri::Builder::default()
        .manage(Helper::default())
        .invoke_handler(tauri::generate_handler![ask, music, minimize, close])
        .setup(|app| {
            // The helper first: the page's first question must find it.
            start_helper(app.handle());
            let window = &app.config().app.windows[0];
            let built = tauri::WebviewWindowBuilder::from_config(app.handle(), window).and_then(|w| w.build());
            match built {
                Ok(w) => fit(&w, window.width, window.height),
                Err(e) => {
                    no_window(&e);
                    std::process::exit(1);       // an error returned from here would only be a silent crash
                }
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // The game's connection runs in our helper: closing would end the game.
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.state::<Helper>().playing.load(Ordering::SeqCst) {
                    api.prevent_close();
                    let _ = window.minimize();
                }
            }
        })
        .run(tauri::generate_context!());
    if let Err(e) = ended {
        no_window(&e);
    }
}
