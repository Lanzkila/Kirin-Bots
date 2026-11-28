#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use keyring::Entry;
use serde::Serialize;
use std::{
    fs::{self, OpenOptions},
    io::{BufRead, BufReader, Read, Write},
    net::{SocketAddr, TcpListener, TcpStream},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::Mutex,
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, State};
#[cfg(windows)]
use std::os::windows::process::CommandExt;

const CREDENTIAL_SERVICE: &str = "com.lanzkila.kirinbots.desktop";
const CREDENTIAL_USER: &str = "discord-token";
const CREATE_NO_WINDOW: u32 = 0x08000000;

#[derive(Default)]
struct BotManager {
    process: Mutex<Option<ManagedBot>>,
    operation: Mutex<()>,
}

struct ManagedBot {
    child: Child,
    control_port: u16,
    pid: u32,
}

#[derive(Serialize)]
struct BotStatus {
    running: bool,
    pid: Option<u32>,
    token_saved: bool,
    runtime_ready: bool,
    ffmpeg_ready: bool,
    ytdlp_ready: bool,
    log_path: String,
}

#[cfg(windows)]
fn command_available(program: &str) -> bool {
    let mut command = Command::new("where.exe");
    command
        .arg(program)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(CREATE_NO_WINDOW);
    command.status().map(|status| status.success()).unwrap_or(false)
}

#[cfg(not(windows))]
fn command_available(program: &str) -> bool {
    Command::new("which")
        .arg(program)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|status| status.success())
        .unwrap_or(false)
}

fn app_data_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let path = app.path().app_data_dir().map_err(|error| error.to_string())?;
    fs::create_dir_all(&path).map_err(|error| format!("Cannot create app data directory: {error}"))?;
    Ok(path)
}

fn log_path(app: &AppHandle) -> Result<PathBuf, String> {
    let directory = app_data_dir(app)?.join("logs");
    fs::create_dir_all(&directory).map_err(|error| error.to_string())?;
    Ok(directory.join("bot.log"))
}

fn append_log_to(path: &Path, line: &str) {
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(file, "{line}");
    }
}

fn append_log(app: &AppHandle, line: &str) {
    if let Ok(path) = log_path(app) {
        append_log_to(&path, line);
    }
}

fn capture_output<R: Read + Send + 'static>(stream: R, path: PathBuf, label: &'static str) {
    thread::spawn(move || {
        let reader = BufReader::new(stream);
        for line in reader.lines() {
            match line {
                Ok(line) => append_log_to(&path, &format!("[{label}] {line}")),
                Err(error) => {
                    append_log_to(&path, &format!("[Desktop] Log stream error: {error}"));
                    break;
                }
            }
        }
    });
}

fn runtime_root(app: &AppHandle) -> Result<PathBuf, String> {
    let resource_dir = app.path().resource_dir().map_err(|error| error.to_string())?;
    let bundled = resource_dir.join("runtime");
    if bundled.join("bot").join("src").join("index.js").is_file() {
        return Ok(bundled);
    }

    #[cfg(debug_assertions)]
    {
        let development = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../runtime");
        if development.join("bot").join("src").join("index.js").is_file() {
            return Ok(development);
        }
    }

    Err("Desktop runtime belum disediakan. Jalankan npm run prepare:runtime dahulu.".to_string())
}

fn copy_directory(source: &Path, destination: &Path) -> Result<(), String> {
    fs::create_dir_all(destination).map_err(|error| error.to_string())?;
    for entry in fs::read_dir(source).map_err(|error| error.to_string())? {
        let entry = entry.map_err(|error| error.to_string())?;
        let source_path = entry.path();
        let destination_path = destination.join(entry.file_name());
        let file_type = entry.file_type().map_err(|error| error.to_string())?;
        if file_type.is_dir() {
            copy_directory(&source_path, &destination_path)?;
        } else if file_type.is_file() {
            if let Some(parent) = destination_path.parent() {
                fs::create_dir_all(parent).map_err(|error| error.to_string())?;
            }
            fs::copy(&source_path, &destination_path).map_err(|error| error.to_string())?;
        }
    }
    Ok(())
}

fn replace_directory(source: &Path, destination: &Path) -> Result<(), String> {
    if destination.exists() {
        fs::remove_dir_all(destination).map_err(|error| error.to_string())?;
    }
    copy_directory(source, destination)
}

fn materialize_bot(app: &AppHandle, runtime: &Path) -> Result<PathBuf, String> {
    let source = runtime.join("bot");
    let destination = app_data_dir(app)?.join("bot");
    let source_manifest = source.join("runtime-manifest.json");
    let destination_manifest = destination.join("runtime-manifest.json");

    if !source.join("src").join("index.js").is_file()
        || !source.join("node_modules").join("discord.js").is_dir()
        || !source_manifest.is_file()
    {
        return Err("Fail runtime bot tidak lengkap. Bina semula dengan npm run prepare:runtime.".to_string());
    }

    let source_fingerprint = fs::read_to_string(&source_manifest).map_err(|error| error.to_string())?;
    let destination_fingerprint = fs::read_to_string(&destination_manifest).unwrap_or_default();
    if source_fingerprint != destination_fingerprint {
        replace_directory(&source.join("src"), &destination.join("src"))?;
        replace_directory(&source.join("node_modules"), &destination.join("node_modules"))?;
        for name in ["package.json", "desktop-control.cjs", "runtime-manifest.json"] {
            fs::copy(source.join(name), destination.join(name)).map_err(|error| error.to_string())?;
        }
        append_log(app, "[Desktop] Bot runtime files updated. Existing bot data was preserved.");
    }

    fs::create_dir_all(destination.join("data")).map_err(|error| error.to_string())?;
    Ok(destination)
}

fn credential_entry() -> Result<Entry, String> {
    Entry::new(CREDENTIAL_SERVICE, CREDENTIAL_USER).map_err(|error| format!("Windows Credential Manager: {error}"))
}

fn saved_token() -> Result<String, String> {
    credential_entry()?
        .get_password()
        .map_err(|error| format!("Discord token belum disimpan atau tidak dapat dibaca: {error}"))
}

fn validate_token(token: &str) -> Result<&str, String> {
    if token.is_empty() {
        return Err("Discord token tidak boleh kosong.".to_string());
    }
    if token.len() > 2048 {
        return Err("Discord token terlalu panjang. Semak semula token yang ditampal.".to_string());
    }
    if token.trim() != token || token.chars().any(|character| character.is_whitespace() || character.is_control()) {
        return Err("Discord token tidak boleh mengandungi ruang atau aksara baris baharu.".to_string());
    }
    Ok(token)
}

#[cfg(test)]
mod token_tests {
    use super::validate_token;

    #[test]
    fn accepts_a_non_empty_token_without_whitespace() {
        assert_eq!(validate_token("discord.token_example_123").unwrap(), "discord.token_example_123");
    }

    #[test]
    fn rejects_empty_or_whitespace_tokens() {
        assert!(validate_token("").is_err());
        assert!(validate_token("   ").is_err());
        assert!(validate_token("token with spaces").is_err());
    }

    #[test]
    fn rejects_control_characters_and_oversized_tokens() {
        assert!(validate_token("token\nvalue").is_err());
        assert!(validate_token(&"x".repeat(2049)).is_err());
    }
}

fn ensure_bot_stopped(manager: &BotManager) -> Result<(), String> {
    let mut guard = manager.process.lock().map_err(|_| "Bot process lock poisoned.".to_string())?;
    let process_status = match guard.as_mut() {
        Some(managed) => Some(managed.child.try_wait().map_err(|error| error.to_string())?),
        None => None,
    };
    if matches!(process_status, Some(None)) {
        return Err("Hentikan Kirin-Bots dahulu sebelum mengubah token.".to_string());
    }
    if matches!(process_status, Some(Some(_))) {
        *guard = None;
    }
    Ok(())
}

#[tauri::command]
fn bot_save_token(token: String, manager: State<'_, BotManager>) -> Result<(), String> {
    let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
    ensure_bot_stopped(&manager)?;
    let token = validate_token(&token)?;
    credential_entry()?
        .set_password(token)
        .map_err(|error| format!("Gagal menyimpan token ke Windows Credential Manager: {error}"))
}

#[tauri::command]
fn bot_clear_token(manager: State<'_, BotManager>) -> Result<(), String> {
    let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
    ensure_bot_stopped(&manager)?;
    let entry = credential_entry()?;
    match entry.delete_credential() {
        Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
        Err(error) => Err(format!("Gagal membuang token: {error}")),
    }
}

#[tauri::command]
fn bot_status(app: AppHandle, manager: State<'_, BotManager>) -> Result<BotStatus, String> {
    let mut guard = manager.process.lock().map_err(|_| "Bot process lock poisoned.".to_string())?;
    let mut running = false;
    let mut pid = None;
    let mut exit_note = None;

    if let Some(managed) = guard.as_mut() {
        match managed.child.try_wait() {
            Ok(None) => {
                running = true;
                pid = Some(managed.pid);
            }
            Ok(Some(status)) => exit_note = Some(format!("[Desktop] Bot process exited: {status}")),
            Err(error) => exit_note = Some(format!("[Desktop] Could not inspect bot process: {error}")),
        }
    }
    if !running && guard.is_some() {
        *guard = None;
    }
    drop(guard);

    if let Some(note) = exit_note {
        append_log(&app, &note);
    }

    let runtime_ready = runtime_root(&app)
        .map(|root| {
            root.join("node").join("node.exe").is_file()
                && root.join("bot").join("node_modules").join("discord.js").is_dir()
        })
        .unwrap_or(false);
    let token_saved = credential_entry().and_then(|entry| entry.get_password().map_err(|error| error.to_string())).is_ok();

    Ok(BotStatus {
        running,
        pid,
        token_saved,
        runtime_ready,
        ffmpeg_ready: command_available("ffmpeg"),
        ytdlp_ready: command_available("yt-dlp"),
        log_path: log_path(&app)?.display().to_string(),
    })
}

fn start_bot(app: &AppHandle, manager: &BotManager) -> Result<(), String> {
    ensure_bot_stopped(manager)?;
    let token = saved_token()?;
    let runtime = runtime_root(app)?;
    let bot_dir = materialize_bot(app, &runtime)?;
    let node_exe = runtime.join("node").join("node.exe");
    if !node_exe.is_file() {
        return Err("node.exe tidak dijumpai. Jalankan npm run prepare:runtime.".to_string());
    }

    // Resolve required file paths before spawning so setup errors cannot orphan a child process.
    let logs = log_path(app)?;
    let mut guard = manager.process.lock().map_err(|_| "Bot process lock poisoned.".to_string())?;
    if let Some(existing) = guard.as_mut() {
        if existing.child.try_wait().map_err(|error| error.to_string())?.is_none() {
            return Err("Kirin-Bots sudah berjalan.".to_string());
        }
        *guard = None;
    }

    let listener = TcpListener::bind(("127.0.0.1", 0)).map_err(|error| error.to_string())?;
    let control_port = listener.local_addr().map_err(|error| error.to_string())?.port();
    drop(listener);

    let mut command = Command::new(&node_exe);
    command
        .arg("--require")
        .arg(bot_dir.join("desktop-control.cjs"))
        .arg("src/index.js")
        .current_dir(&bot_dir)
        .env("DISCORD_TOKEN", token)
        .env("KIRIN_DESKTOP_CONTROL_PORT", control_port.to_string())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);

    let mut child = command.spawn().map_err(|error| format!("Gagal memulakan bot process: {error}"))?;
    let pid = child.id();
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    *guard = Some(ManagedBot { child, control_port, pid });
    drop(guard);

    if let Some(stdout) = stdout {
        capture_output(stdout, logs.clone(), "OUT");
    }
    if let Some(stderr) = stderr {
        capture_output(stderr, logs.clone(), "ERR");
    }
    append_log_to(&logs, &format!("[Desktop] Starting Kirin-Bots (PID {pid})."));
    Ok(())
}

fn stop_bot_process(manager: &BotManager, app: &AppHandle) -> Result<(), String> {
    let managed = manager
        .process
        .lock()
        .map_err(|_| "Bot process lock poisoned.".to_string())?
        .take();

    let Some(mut managed) = managed else {
        return Ok(());
    };

    let address = SocketAddr::from(([127, 0, 0, 1], managed.control_port));
    let deadline_connect = Instant::now() + Duration::from_secs(4);
    let mut notified = false;
    while Instant::now() < deadline_connect {
        if let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(300)) {
            if stream.write_all(b"KIRIN_SHUTDOWN\n").is_ok() {
                notified = true;
                break;
            }
        }
        if managed.child.try_wait().map_err(|error| error.to_string())?.is_some() {
            notified = true;
            break;
        }
        thread::sleep(Duration::from_millis(120));
    }

    if notified {
        let deadline = Instant::now() + Duration::from_secs(15);
        while Instant::now() < deadline {
            if let Some(status) = managed.child.try_wait().map_err(|error| error.to_string())? {
                append_log(app, &format!("[Desktop] Bot stopped gracefully: {status}"));
                return Ok(());
            }
            thread::sleep(Duration::from_millis(200));
        }
    }

    append_log(app, "[Desktop] Graceful shutdown timed out; forcing process exit.");
    managed.child.kill().map_err(|error| format!("Gagal menghentikan bot process: {error}"))?;
    let status = managed.child.wait().map_err(|error| error.to_string())?;
    append_log(app, &format!("[Desktop] Bot process terminated: {status}"));
    Ok(())
}

#[tauri::command]
fn bot_start(app: AppHandle, manager: State<'_, BotManager>) -> Result<(), String> {
    let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
    start_bot(&app, &manager)
}

#[tauri::command]
fn bot_stop(app: AppHandle, manager: State<'_, BotManager>) -> Result<(), String> {
    let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
    stop_bot_process(&manager, &app)
}

#[tauri::command]
fn bot_restart(app: AppHandle, manager: State<'_, BotManager>) -> Result<(), String> {
    let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
    stop_bot_process(&manager, &app)?;
    start_bot(&app, &manager)
}

#[tauri::command]
fn bot_read_logs(app: AppHandle) -> Result<String, String> {
    let path = log_path(&app)?;
    if !path.is_file() {
        return Ok(String::new());
    }
    let content = fs::read_to_string(path).map_err(|error| error.to_string())?;
    let lines: Vec<&str> = content.lines().collect();
    let start = lines.len().saturating_sub(400);
    Ok(lines[start..].join("\n"))
}

fn main() {
    tauri::Builder::default()
        .manage(BotManager::default())
        .invoke_handler(tauri::generate_handler![
            bot_status,
            bot_start,
            bot_stop,
            bot_restart,
            bot_save_token,
            bot_clear_token,
            bot_read_logs
        ])
        .on_window_event(|window, event| {
            if matches!(event, tauri::WindowEvent::CloseRequested { .. }) {
                let app = window.app_handle();
                let manager = app.state::<BotManager>();
                let _ = bot_stop(app.clone(), manager);
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Kirin Bots Desktop");
}