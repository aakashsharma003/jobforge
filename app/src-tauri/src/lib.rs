//! The JobForge window. It starts the Python backend (`jobforge serve`) on a free local port with a fresh access
//! token, gives both to the UI, and stops the backend when the window closes. The backend also watches this
//! process and exits on its own if the app dies without closing it.

use std::net::TcpListener;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use serde::Serialize;
use tauri::{Manager, RunEvent};

#[derive(Clone, Serialize)]
struct BackendInfo {
    base: String,
    token: String,
}

struct Backend {
    info: BackendInfo,
    child: Mutex<Option<Child>>,
}

#[tauri::command]
fn backend_info(state: tauri::State<'_, Backend>) -> BackendInfo {
    state.info.clone()
}

fn free_port() -> u16 {
    TcpListener::bind("127.0.0.1:0")
        .and_then(|l| l.local_addr())
        .map(|a| a.port())
        .unwrap_or(8765)
}

fn token() -> String {
    let mut bytes = [0u8; 24];
    getrandom::fill(&mut bytes).expect("no randomness available");
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// The backend to start: $JOBFORGE_BIN, then the one packaged next to this app (installed copies), then the project's
/// own virtualenv (a dev checkout), then `jobforge` on PATH.
fn jobforge_bin() -> PathBuf {
    if let Ok(p) = std::env::var("JOBFORGE_BIN") {
        return PathBuf::from(p);
    }
    let exe = if cfg!(windows) { "jobforge-backend.exe" } else { "jobforge-backend" };
    if let Some(dir) = std::env::current_exe().ok().and_then(|p| p.parent().map(|d| d.to_path_buf())) {
        let packaged = dir.join(exe);
        if packaged.exists() {
            return packaged;
        }
    }
    let venv = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..").join(if cfg!(windows) {
        ".venv/Scripts/jobforge.exe"
    } else {
        ".venv/bin/jobforge"
    });
    if venv.exists() {
        return venv;
    }
    PathBuf::from("jobforge")
}

fn start_backend() -> (BackendInfo, Option<Child>) {
    let port = free_port();
    let token = token();
    let mut command = Command::new(jobforge_bin());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: no black console window next to the app
    }
    let child = command
        .args(["serve", "--port", &port.to_string(), "--parent-pid", &std::process::id().to_string()])
        .env("JOBFORGE_TOKEN", &token) // not on the command line, where other users' `ps` could read it
        .stdin(Stdio::null())
        .spawn()
        .map_err(|e| eprintln!("could not start jobforge serve: {e}"))
        .ok();
    (BackendInfo { base: format!("http://127.0.0.1:{port}"), token }, child)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let (info, child) = start_backend();
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(Backend { info, child: Mutex::new(child) })
        .invoke_handler(tauri::generate_handler![backend_info])
        .build(tauri::generate_context!())
        .expect("error while building JobForge");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(mut child) = handle.state::<Backend>().child.lock().unwrap().take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    });
}
