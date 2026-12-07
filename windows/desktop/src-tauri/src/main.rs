#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use futures_util::StreamExt;
use keyring::Entry;
use semver::Version;
use sha2::{Digest, Sha256};
use rfd::FileDialog;
use serde::{Deserialize, Serialize};
use std::{
    fs::{self, OpenOptions},
    io::{BufRead, BufReader, Read, Seek, SeekFrom, Write},
    net::{SocketAddr, TcpListener, TcpStream},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{Mutex, OnceLock},
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Emitter, Manager, State};
use tokio::io::AsyncWriteExt;
#[cfg(windows)]
use std::os::windows::process::CommandExt;

const CREDENTIAL_SERVICE: &str = "com.lanzkila.kirinbots.desktop";
const CREDENTIAL_USER: &str = "discord-token";
const CREATE_NO_WINDOW: u32 = 0x08000000;
const MAX_LOG_BYTES: u64 = 8 * 1024 * 1024;
static LOG_LOCK: OnceLock<Mutex<()>> = OnceLock::new();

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

#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
struct DesktopSettings {
    client_id: String,
    guild_id: String,
    ffmpeg_path: String,
    ytdlp_path: String,
}

#[derive(Serialize)]
struct BotStatus {
    running: bool,
    pid: Option<u32>,
    token_saved: bool,
    runtime_ready: bool,
    client_id_configured: bool,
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

fn settings_path(app: &AppHandle) -> Result<PathBuf, String> {
    Ok(app_data_dir(app)?.join("desktop-settings.json"))
}

fn load_desktop_settings(app: &AppHandle) -> Result<DesktopSettings, String> {
    let path = settings_path(app)?;
    match fs::read_to_string(path) {
        Ok(content) => serde_json::from_str(&content)
            .map_err(|error| format!("Desktop settings tidak sah: {error}")),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(DesktopSettings::default()),
        Err(error) => Err(format!("Tidak dapat membaca desktop settings: {error}")),
    }
}

fn save_desktop_settings(app: &AppHandle, settings: &DesktopSettings) -> Result<(), String> {
    let path = settings_path(app)?;
    let content = serde_json::to_vec_pretty(settings)
        .map_err(|error| format!("Tidak dapat serialize desktop settings: {error}"))?;
    fs::write(path, content).map_err(|error| format!("Tidak dapat menyimpan desktop settings: {error}"))
}

fn valid_snowflake(value: &str) -> bool {
    (17..=20).contains(&value.len()) && value.bytes().all(|byte| byte.is_ascii_digit())
}

fn validate_executable_path(value: &str, label: &str) -> Result<String, String> {
    let value = value.trim().trim_matches('"');
    if value.is_empty() {
        return Ok(String::new());
    }
    let path = Path::new(value);
    if !path.is_file() {
        return Err(format!("{label} executable tidak dijumpai: {value}"));
    }
    Ok(path.to_string_lossy().into_owned())
}
fn sanitize_imported_env(content: &str) -> (String, usize) {
    let mut lines = Vec::new();
    let mut removed = 0usize;

    for line in content.lines() {
        let candidate = line.trim_start();
        let candidate = candidate.strip_prefix("export ").unwrap_or(candidate);
        let key = candidate
            .split_once('=')
            .map(|(key, _)| key.trim())
            .unwrap_or("");

        if matches!(key, "DISCORD_TOKEN" | "CLIENT_ID" | "GUILD_ID") {
            lines.push(format!("# {key} is managed by Kirin Bots Desktop."));
            removed += 1;
        } else {
            lines.push(line.to_string());
        }
    }

    let mut sanitized = lines.join("\n");
    if content.ends_with('\n') {
        sanitized.push('\n');
    }
    (sanitized, removed)
}

fn log_path(app: &AppHandle) -> Result<PathBuf, String> {
    let directory = app_data_dir(app)?.join("logs");
    fs::create_dir_all(&directory).map_err(|error| error.to_string())?;
    Ok(directory.join("bot.log"))
}

fn append_log_to(path: &Path, line: &str) {
    let _guard = LOG_LOCK.get_or_init(|| Mutex::new(())).lock().ok();
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if fs::metadata(path).map(|metadata| metadata.len() > MAX_LOG_BYTES).unwrap_or(false) {
        let rotated = PathBuf::from(format!("{}.1", path.display()));
        let _ = fs::remove_file(&rotated);
        let _ = fs::rename(path, rotated);
    }
    if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(file, "{line}");
    }
}

fn read_log_tail(path: &Path) -> Result<String, String> {
    if !path.is_file() {
        return Ok(String::new());
    }
    let mut file = fs::File::open(path).map_err(|error| error.to_string())?;
    let length = file.metadata().map_err(|error| error.to_string())?.len();
    const MAX_READ_BYTES: u64 = 512 * 1024;
    let start = length.saturating_sub(MAX_READ_BYTES);
    file.seek(SeekFrom::Start(start)).map_err(|error| error.to_string())?;
    let mut content = String::new();
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes).map_err(|error| error.to_string())?;
    let mut content = String::from_utf8_lossy(&bytes).into_owned();
    if start > 0 {
        content = match content.find('\n') {
            Some(index) => content[index + 1..].to_string(),
            None => String::new(),
        };
    }
    let lines: Vec<&str> = content.lines().collect();
    let first = lines.len().saturating_sub(400);
    Ok(lines[first..].join("\n"))
}

fn append_log(app: &AppHandle, line: &str) {
    if let Ok(path) = log_path(app) {
        append_log_to(&path, line);
    }
}

fn log_command_error(app: &AppHandle, action: &str, error: &str) {
    let compact = error
        .lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .collect::<Vec<_>>()
        .join(" | ");
    let detail: String = compact.chars().take(3000).collect();
    append_log(app, &format!("[Desktop][ERROR] {action}: {detail}"));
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
    use super::{validate_token, valid_snowflake};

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

    #[test]
    fn validates_discord_snowflake_ids() {
        assert!(valid_snowflake("12345678901234567"));
        assert!(valid_snowflake("12345678901234567890"));
        assert!(!valid_snowflake(""));
        assert!(!valid_snowflake("1234567890123456"));
        assert!(!valid_snowflake("12345678901234567x"));
        assert!(!valid_snowflake("123456789012345678901"));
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
fn bot_get_settings(app: AppHandle) -> Result<DesktopSettings, String> {
    load_desktop_settings(&app)
}

#[tauri::command]
fn bot_save_settings(
    app: AppHandle,
    manager: State<'_, BotManager>,
    client_id: String,
    guild_id: String,
    ffmpeg_path: String,
    ytdlp_path: String,
) -> Result<DesktopSettings, String> {
    let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
    ensure_bot_stopped(&manager)?;

    let client_id = client_id.trim().to_string();
    let guild_id = guild_id.trim().to_string();
    if !client_id.is_empty() && !valid_snowflake(&client_id) {
        return Err("Discord Application ID mesti mengandungi 17–20 digit.".to_string());
    }
    if !guild_id.is_empty() && !valid_snowflake(&guild_id) {
        return Err("Discord Test Server ID mesti mengandungi 17–20 digit.".to_string());
    }
    if !guild_id.is_empty() && client_id.is_empty() {
        return Err("Isi Discord Application ID sebelum menetapkan Test Server ID.".to_string());
    }

    let settings = DesktopSettings {
        client_id,
        guild_id,
        ffmpeg_path: validate_executable_path(&ffmpeg_path, "FFmpeg")?,
        ytdlp_path: validate_executable_path(&ytdlp_path, "yt-dlp")?,
    };
    save_desktop_settings(&app, &settings)?;
    Ok(settings)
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
fn bot_import_env(app: AppHandle, manager: State<'_, BotManager>) -> Result<String, String> {
    let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
    ensure_bot_stopped(&manager)?;

    let Some(source) = FileDialog::new()
        .set_title("Select your existing Kirin Bots .env file")
        .pick_file()
    else {
        return Ok("Import cancelled.".to_string());
    };

    let source_content = fs::read_to_string(&source)
        .map_err(|error| format!("Tidak dapat membaca fail .env yang dipilih: {error}"))?;
    let runtime = runtime_root(&app)?;
    let bot_dir = materialize_bot(&app, &runtime)?;
    let destination = bot_dir.join(".env");

    if destination.is_file()
        && source.canonicalize().ok() == destination.canonicalize().ok()
    {
        return Ok("The selected .env is already connected to this desktop app.".to_string());
    }

    if destination.is_file() {
        let mut suffix = 0usize;
        let backup = loop {
            let candidate = if suffix == 0 {
                bot_dir.join(".env.backup")
            } else {
                bot_dir.join(format!(".env.backup.{suffix}"))
            };
            if !candidate.exists() {
                break candidate;
            }
            suffix += 1;
        };
        fs::copy(&destination, &backup)
            .map_err(|error| format!("Tidak dapat membuat backup .env lama: {error}"))?;
    }

    let (safe_content, removed) = sanitize_imported_env(&source_content);
    fs::write(&destination, safe_content)
        .map_err(|error| format!("Tidak dapat menyimpan .env ke folder desktop: {error}"))?;

    append_log(&app, &format!(
        "[Desktop] Imported local .env; {removed} desktop-managed entries were excluded."
    ));

    Ok(format!(
        "Existing .env imported. {removed} Discord credential/ID entries were excluded because Desktop Settings and Windows Credential Manager manage them. Restart the bot to load the imported integrations."
    ))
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
    let settings = load_desktop_settings(&app)?;

    Ok(BotStatus {
        running,
        pid,
        token_saved,
        runtime_ready,
        client_id_configured: valid_snowflake(&settings.client_id),
        ffmpeg_ready: if settings.ffmpeg_path.is_empty() { command_available("ffmpeg") } else { Path::new(&settings.ffmpeg_path).is_file() },
        ytdlp_ready: if settings.ytdlp_path.is_empty() { command_available("yt-dlp") } else { Path::new(&settings.ytdlp_path).is_file() },
        log_path: log_path(&app)?.display().to_string(),
    })
}

fn start_bot(app: &AppHandle, manager: &BotManager) -> Result<(), String> {
    ensure_bot_stopped(manager)?;
    let token = saved_token()?;
    let runtime = runtime_root(app)?;
    let bot_dir = materialize_bot(app, &runtime)?;
    let settings = load_desktop_settings(app)?;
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

    if !settings.ffmpeg_path.is_empty() {
        command.env("FFMPEG_PATH", &settings.ffmpeg_path);
    }
    if !settings.ytdlp_path.is_empty() {
        command.env("YTDLP_PATH", &settings.ytdlp_path);
    }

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
    let result = (|| {
        let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
        start_bot(&app, &manager)
    })();

    if let Err(error) = &result {
        log_command_error(&app, "Bot start failed", error);
    }
    result
}

#[tauri::command]
fn bot_stop(app: AppHandle, manager: State<'_, BotManager>) -> Result<(), String> {
    let result = (|| {
        let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
        stop_bot_process(&manager, &app)
    })();

    if let Err(error) = &result {
        log_command_error(&app, "Bot stop failed", error);
    }
    result
}

#[tauri::command]
fn bot_restart(app: AppHandle, manager: State<'_, BotManager>) -> Result<(), String> {
    let result = (|| {
        let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
        stop_bot_process(&manager, &app)?;
        start_bot(&app, &manager)
    })();

    if let Err(error) = &result {
        log_command_error(&app, "Bot restart failed", error);
    }
    result
}

#[tauri::command]
fn bot_deploy_commands(app: AppHandle, manager: State<'_, BotManager>) -> Result<String, String> {
    let result = (|| -> Result<String, String> {
            let _operation = manager.operation.lock().map_err(|_| "Bot operation lock poisoned.".to_string())?;
            ensure_bot_stopped(&manager)?;
            let settings = load_desktop_settings(&app)?;
            if !valid_snowflake(&settings.client_id) {
                return Err("Isi Discord Application ID dalam Settings dahulu.".to_string());
            }
            let token = saved_token()?;
            let runtime = runtime_root(&app)?;
            let bot_dir = materialize_bot(&app, &runtime)?;
            let node_exe = runtime.join("node").join("node.exe");
            if !node_exe.is_file() {
                return Err("node.exe tidak dijumpai dalam desktop runtime.".to_string());
            }
        
            let mut command = Command::new(&node_exe);
            command
                .arg("src/deploy-commands.js")
                .current_dir(&bot_dir)
                .env("DISCORD_TOKEN", token)
                .env("CLIENT_ID", &settings.client_id);
            if settings.guild_id.is_empty() {
                command.env("GUILD_ID", "");
            } else {
                command.env("GUILD_ID", &settings.guild_id);
            }
            #[cfg(windows)]
            command.creation_flags(CREATE_NO_WINDOW);
        
            append_log(&app, "[Desktop] Registering Discord slash commands.");
            let output = command.output().map_err(|error| format!("Gagal menjalankan command deploy: {error}"))?;
            let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
            let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
            let logs = log_path(&app)?;
            for line in stdout.lines() {
                append_log_to(&logs, &format!("[Deploy] {line}"));
            }
            for line in stderr.lines() {
                append_log_to(&logs, &format!("[Deploy] {line}"));
            }
        
            if !output.status.success() {
                let detail = if !stderr.is_empty() { stderr } else { stdout };
                let detail: String = detail.chars().take(3500).collect();
                return Err(if detail.is_empty() {
                    "Discord command deployment gagal tanpa maklumat tambahan. Semak Runtime Console.".to_string()
                } else {
                    format!("Discord command deployment gagal: {detail}")
                });
            }
            Ok(if stdout.is_empty() {
                "Slash commands berjaya disegerakkan.".to_string()
            } else {
                stdout
            })
    })();

    if let Err(error) = &result {
        log_command_error(&app, "Slash-command deployment failed", error);
    }
    result
}
#[tauri::command]
fn bot_read_logs(app: AppHandle) -> Result<String, String> {
    let path = log_path(&app)?;
    if !path.is_file() {
        return Ok(String::new());
    }
    read_log_tail(&path)
}

#[tauri::command]
fn bot_read_notifications(app: AppHandle) -> Result<Vec<serde_json::Value>, String> {
    let path = app_data_dir(&app)?.join("bot").join("data").join("notification-feed.json");
    let content = match fs::read_to_string(path) {
        Ok(content) => content,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(error) => return Err(format!("Tidak dapat membaca notification feed: {error}")),
    };
    let root: serde_json::Value = serde_json::from_str(&content)
        .map_err(|error| format!("Fail notification feed tidak sah: {error}"))?;
    Ok(root.get("notifications").and_then(serde_json::Value::as_array).cloned().unwrap_or_default())
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct UpdateServiceAsset {
    id: u64,
    name: String,
    size: u64,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct UpdateServiceRelease {
    version: String,
    tag_name: String,
    release_notes: Option<String>,
    published_at: Option<String>,
    assets: Vec<UpdateServiceAsset>,
}

#[derive(Debug, Deserialize)]
struct UpdateServiceResponse {
    ok: bool,
    release: Option<UpdateServiceRelease>,
    error: Option<String>,
}

#[derive(Debug)]
struct UpdateServiceConfig {
    base_url: String,
    token: String,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct AppUpdateInfo {
    current_version: String,
    latest_version: String,
    release_tag: String,
    release_notes: String,
    published_at: Option<String>,
    installer_size_bytes: u64,
}

const WINDOWS_INSTALLER_ASSET: &str = "Kirin-Bots-Desktop-Setup.exe";
const WINDOWS_CHECKSUM_ASSETS: [&str; 2] = ["SHA256SUMS-WINDOWS.txt", "SHA256SUMS.txt"];
const MAX_WINDOWS_INSTALLER_BYTES: u64 = 1024 * 1024 * 1024;

struct PartialUpdateGuard(PathBuf);

impl Drop for PartialUpdateGuard {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

fn dotenv_value(content: &str, expected_key: &str) -> Option<String> {
    let mut selected = None;
    for line in content.lines() {
        let mut candidate = line.trim();
        if candidate.is_empty() || candidate.starts_with('#') {
            continue;
        }
        if let Some(exported) = candidate.strip_prefix("export ") {
            candidate = exported.trim_start();
        }
        let Some((key, raw_value)) = candidate.split_once('=') else {
            continue;
        };
        if key.trim() != expected_key {
            continue;
        }

        let raw_value = raw_value.trim();
        let value = if let Some(quoted) = raw_value.strip_prefix('"') {
            quoted.split_once('"').map(|(value, _)| value.to_string())
        } else if let Some(quoted) = raw_value.strip_prefix('\'') {
            quoted.split_once('\'').map(|(value, _)| value.to_string())
        } else {
            Some(
                raw_value
                    .split_once(" #")
                    .map(|(value, _)| value)
                    .unwrap_or(raw_value)
                    .trim()
                    .to_string(),
            )
        };
        if let Some(value) = value.filter(|value| !value.is_empty()) {
            selected = Some(value);
        }
    }
    selected
}

fn update_service_config(app: &AppHandle) -> Result<UpdateServiceConfig, String> {
    let env_path = app_data_dir(app)?.join("bot").join(".env");
    let content = fs::read_to_string(&env_path).map_err(|_| {
        "Import your Windows bot .env containing KIRIN_SYNC_URL and KIRIN_SYNC_TOKEN in Settings first."
            .to_string()
    })?;
    let endpoint = dotenv_value(&content, "KIRIN_SYNC_URL")
        .ok_or_else(|| "KIRIN_SYNC_URL is missing from the imported bot .env file.".to_string())?;
    let token = dotenv_value(&content, "KIRIN_SYNC_TOKEN")
        .ok_or_else(|| "KIRIN_SYNC_TOKEN is missing from the imported bot .env file.".to_string())?;

    let parsed = reqwest::Url::parse(&endpoint)
        .map_err(|_| "KIRIN_SYNC_URL must be a valid HTTPS Worker URL.".to_string())?;
    if parsed.scheme() != "https"
        || parsed.host_str().is_none()
        || parsed.query().is_some()
        || parsed.fragment().is_some()
        || parsed.path() != "/"
        || !parsed.username().is_empty()
        || parsed.password().is_some()
    {
        return Err("KIRIN_SYNC_URL must be an HTTPS Worker base URL without a path, query or credentials.".to_string());
    }
    if !(32..=256).contains(&token.len()) {
        return Err("KIRIN_SYNC_TOKEN must contain between 32 and 256 characters.".to_string());
    }

    Ok(UpdateServiceConfig {
        base_url: endpoint.trim().trim_end_matches('/').to_string(),
        token,
    })
}

fn app_update_http_client() -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .user_agent("Kirin-Bots-Desktop-Updater")
        .connect_timeout(Duration::from_secs(15))
        .timeout(Duration::from_secs(900))
        .redirect(reqwest::redirect::Policy::none())
        .build()
        .map_err(|error| format!("Could not prepare the update network client: {error}"))
}

fn stable_windows_version(tag: &str) -> Option<Version> {
    let value = tag.strip_prefix("desktop-v")?;
    let version = Version::parse(value).ok()?;
    if !version.pre.is_empty() || !version.build.is_empty() {
        return None;
    }
    Some(version)
}

async fn latest_stable_windows_release(
    client: &reqwest::Client,
    service: &UpdateServiceConfig,
) -> Result<Option<(UpdateServiceRelease, Version)>, String> {
    let response = client
        .get(format!("{}/v1/app-updates/windows", service.base_url))
        .bearer_auth(&service.token)
        .header("Accept", "application/json")
        .send()
        .await
        .map_err(|error| format!("Could not check stable Windows updates through Cloud Sync: {error}"))?;

    if !response.status().is_success() {
        let status = response.status();
        let detail = response.text().await.unwrap_or_default();
        return Err(format!(
            "Update Worker request failed with HTTP {status}: {}",
            detail.chars().take(240).collect::<String>()
        ));
    }

    let payload: UpdateServiceResponse = response
        .json()
        .await
        .map_err(|error| format!("Update Worker returned invalid release metadata: {error}"))?;
    if !payload.ok {
        return Err(payload.error.unwrap_or_else(|| "Update Worker could not read stable releases.".to_string()));
    }

    let Some(release) = payload.release else {
        return Ok(None);
    };
    let version = stable_windows_version(&release.tag_name)
        .ok_or_else(|| "Update Worker returned a non-stable Windows release tag.".to_string())?;
    if version.to_string() != release.version {
        return Err("Windows release version does not match its stable tag.".to_string());
    }

    Ok(Some((release, version)))
}

fn find_release_asset<'a>(
    release: &'a UpdateServiceRelease,
    expected_name: &str,
) -> Result<&'a UpdateServiceAsset, String> {
    let asset = release
        .assets
        .iter()
        .find(|asset| asset.name == expected_name)
        .ok_or_else(|| format!("Stable release is missing {expected_name}."))?;
    if asset.id == 0 || asset.size == 0 {
        return Err(format!("Stable release asset metadata is invalid for {expected_name}."));
    }
    Ok(asset)
}

fn find_windows_checksum_asset(
    release: &UpdateServiceRelease,
) -> Result<&UpdateServiceAsset, String> {
    WINDOWS_CHECKSUM_ASSETS
        .iter()
        .find_map(|name| release.assets.iter().find(|asset| asset.name == *name))
        .filter(|asset| asset.id > 0 && asset.size > 0)
        .ok_or_else(|| "Stable Windows release is missing SHA256SUMS-WINDOWS.txt.".to_string())
}

fn parse_release_checksum(content: &str, expected_name: &str) -> Option<String> {
    for line in content.lines() {
        let mut fields = line.split_whitespace();
        let Some(hash_field) = fields.next() else {
            continue;
        };
        let Some(name_field) = fields.next() else {
            continue;
        };
        let hash = hash_field.to_ascii_lowercase();
        let name = name_field.trim_start_matches('*');
        if name == expected_name
            && hash.len() == 64
            && hash.bytes().all(|byte| byte.is_ascii_hexdigit())
        {
            return Some(hash);
        }
    }
    None
}

fn update_asset_worker_url(
    service: &UpdateServiceConfig,
    release: &UpdateServiceRelease,
    asset: &UpdateServiceAsset,
) -> String {
    format!(
        "{}/v1/app-updates/windows/releases/{}/assets/{}",
        service.base_url, release.tag_name, asset.id
    )
}

async fn request_release_asset(
    client: &reqwest::Client,
    service: &UpdateServiceConfig,
    release: &UpdateServiceRelease,
    asset: &UpdateServiceAsset,
) -> Result<reqwest::Response, String> {
    let worker_url = update_asset_worker_url(service, release, asset);
    let response = client
        .get(worker_url)
        .bearer_auth(&service.token)
        .header("Accept", "application/octet-stream")
        .send()
        .await
        .map_err(|error| format!("Could not request the private Windows release asset: {error}"))?;

    let status = response.status();
    if matches!(status.as_u16(), 301 | 302 | 303 | 307 | 308) {
        let location = response
            .headers()
            .get(reqwest::header::LOCATION)
            .and_then(|value| value.to_str().ok())
            .ok_or_else(|| "Update Worker did not provide a signed GitHub asset URL.".to_string())?
            .to_string();
        drop(response);

        let target = reqwest::Url::parse(&location)
            .map_err(|_| "Update Worker returned an invalid asset redirect URL.".to_string())?;
        let host = target.host_str().unwrap_or_default();
        let trusted_host = host.ends_with(".githubusercontent.com")
            || host == "github-cloud.s3.amazonaws.com";
        if target.scheme() != "https" || !trusted_host {
            return Err("Update Worker returned an untrusted GitHub asset redirect.".to_string());
        }

        let redirected = client
            .get(target)
            .header("Accept", "application/octet-stream")
            .send()
            .await
            .map_err(|error| format!("Could not download the signed release asset: {error}"))?;
        if !redirected.status().is_success() {
            return Err(format!(
                "GitHub release asset download failed with HTTP {}.",
                redirected.status()
            ));
        }
        return Ok(redirected);
    }

    if !status.is_success() {
        let detail = response.text().await.unwrap_or_default();
        return Err(format!(
            "Update Worker asset request failed with HTTP {status}: {}",
            detail.chars().take(240).collect::<String>()
        ));
    }

    Ok(response)
}

async fn check_for_stable_windows_update(
    app: &AppHandle,
    current_version: &str,
) -> Result<Option<AppUpdateInfo>, String> {
    let current = Version::parse(current_version)
        .map_err(|error| format!("Installed desktop version is invalid: {error}"))?;
    let service = update_service_config(app)?;
    let client = app_update_http_client()?;
    let Some((release, latest)) = latest_stable_windows_release(&client, &service).await? else {
        return Ok(None);
    };

    if latest <= current {
        return Ok(None);
    }

    let installer = find_release_asset(&release, WINDOWS_INSTALLER_ASSET)?;
    let _checksum = find_windows_checksum_asset(&release)?;
    if installer.size > MAX_WINDOWS_INSTALLER_BYTES {
        return Err("Stable Windows installer exceeds the 1 GB safety limit.".to_string());
    }

    Ok(Some(AppUpdateInfo {
        current_version: current.to_string(),
        latest_version: latest.to_string(),
        release_tag: release.tag_name,
        release_notes: release.release_notes.unwrap_or_default().chars().take(12_000).collect(),
        published_at: release.published_at,
        installer_size_bytes: installer.size,
    }))
}

async fn download_windows_update(
    app: &AppHandle,
    client: &reqwest::Client,
    service: &UpdateServiceConfig,
    release: &UpdateServiceRelease,
) -> Result<PathBuf, String> {
    let installer = find_release_asset(release, WINDOWS_INSTALLER_ASSET)?;
    let checksum_asset = find_windows_checksum_asset(release)?;

    if installer.size > MAX_WINDOWS_INSTALLER_BYTES {
        return Err("Stable Windows installer exceeds the 1 GB safety limit.".to_string());
    }

    let checksum_response = request_release_asset(client, service, release, checksum_asset).await?;
    let checksum_text = checksum_response
        .text()
        .await
        .map_err(|error| format!("Could not read the Windows release checksum: {error}"))?;
    let expected_hash = parse_release_checksum(&checksum_text, WINDOWS_INSTALLER_ASSET)
        .ok_or_else(|| "The Windows release checksum does not contain the installer hash.".to_string())?;

    let update_directory = app_data_dir(app)?.join("updates");
    fs::create_dir_all(&update_directory)
        .map_err(|error| format!("Could not create the update folder: {error}"))?;
    let installer_path = update_directory.join(WINDOWS_INSTALLER_ASSET);
    let partial_path = update_directory.join(format!("{WINDOWS_INSTALLER_ASSET}.part"));
    let _ = fs::remove_file(&partial_path);
    let _partial_cleanup = PartialUpdateGuard(partial_path.clone());

    let response = request_release_asset(client, service, release, installer).await?;
    if let Some(content_length) = response.content_length() {
        if content_length != installer.size {
            return Err("Downloaded installer size does not match the release metadata.".to_string());
        }
    }

    let mut output = tokio::fs::File::create(&partial_path)
        .await
        .map_err(|error| format!("Could not create the installer file: {error}"))?;
    let mut stream = response.bytes_stream();
    let mut digest = Sha256::new();
    let mut downloaded = 0_u64;
    let mut last_progress = u64::MAX;

    while let Some(chunk) = stream.next().await {
        let chunk = chunk.map_err(|error| format!("Windows installer download failed: {error}"))?;
        downloaded = downloaded.saturating_add(chunk.len() as u64);
        if downloaded > installer.size || downloaded > MAX_WINDOWS_INSTALLER_BYTES {
            return Err("Windows installer download exceeded the advertised file size.".to_string());
        }
        digest.update(&chunk);
        output
            .write_all(&chunk)
            .await
            .map_err(|error| format!("Could not write the Windows installer: {error}"))?;

        let percent = ((downloaded.saturating_mul(100)) / installer.size).min(100);
        if percent != last_progress {
            last_progress = percent;
            let _ = app.emit(
                "app-update-progress",
                serde_json::json!({
                    "downloadedBytes": downloaded,
                    "totalBytes": installer.size,
                    "percent": percent
                }),
            );
        }
    }

    output
        .flush()
        .await
        .map_err(|error| format!("Could not flush the Windows installer to disk: {error}"))?;
    drop(output);

    if downloaded != installer.size {
        return Err("Windows installer download is incomplete.".to_string());
    }

    let actual_hash = format!("{:x}", digest.finalize());
    if actual_hash != expected_hash {
        return Err("Windows installer SHA-256 verification failed. The update was rejected.".to_string());
    }

    if installer_path.exists() {
        tokio::fs::remove_file(&installer_path)
            .await
            .map_err(|error| format!("Could not replace the previous installer: {error}"))?;
    }
    tokio::fs::rename(&partial_path, &installer_path)
        .await
        .map_err(|error| format!("Could not finalize the verified installer: {error}"))?;

    let _ = app.emit(
        "app-update-progress",
        serde_json::json!({
            "downloadedBytes": downloaded,
            "totalBytes": installer.size,
            "percent": 100
        }),
    );
    Ok(installer_path)
}

#[cfg(windows)]
fn schedule_windows_update_after_exit(
    app: &AppHandle,
    installer_path: &Path,
) -> Result<(), String> {
    let app_executable = std::env::current_exe()
        .map_err(|error| format!("Could not locate the desktop executable: {error}"))?;
    let update_directory = installer_path
        .parent()
        .ok_or_else(|| "The update installer folder is invalid.".to_string())?;
    let launcher_path = update_directory.join("apply-windows-update.cmd");
    let installer_text = installer_path.to_string_lossy();
    let app_executable_text = app_executable.to_string_lossy();

    let script = format!(
        "@echo off\r\ntimeout /t 2 /nobreak >nul\r\nstart \"\" /wait \"{}\" /S\r\nif errorlevel 1 goto cleanup\r\nstart \"\" \"{}\"\r\n:cleanup\r\ndel \"%~f0\"\r\n",
        installer_text, app_executable_text
    );
    fs::write(&launcher_path, script)
        .map_err(|error| format!("Could not prepare the Windows update launcher: {error}"))?;

    let mut command = Command::new("cmd.exe");
    command
        .arg("/D")
        .arg("/C")
        .arg(format!("\"{}\"", launcher_path.display()))
        .creation_flags(CREATE_NO_WINDOW);
    command
        .spawn()
        .map_err(|error| format!("Could not start the Windows update launcher: {error}"))?;

    append_log(app, "[Desktop] Verified stable update downloaded; starting NSIS installer after shutdown.");
    app.exit(0);
    Ok(())
}

#[tauri::command]
async fn check_app_update(app: AppHandle) -> Result<Option<AppUpdateInfo>, String> {
    let current_version = app.package_info().version.to_string();
    check_for_stable_windows_update(&app, &current_version).await
}

#[tauri::command]
async fn install_app_update(
    app: AppHandle,
    manager: State<'_, BotManager>,
    version: String,
) -> Result<(), String> {
    let current_version = app.package_info().version.to_string();
    let service = update_service_config(&app)?;
    let client = app_update_http_client()?;
    let Some((release, latest)) = latest_stable_windows_release(&client, &service).await? else {
        return Err("No published stable Windows release is available.".to_string());
    };

    if latest.to_string() != version {
        return Err("The stable release changed after the update check. Check for updates again.".to_string());
    }
    if latest <= Version::parse(&current_version).map_err(|error| error.to_string())? {
        return Err("The installed Windows version is already current.".to_string());
    }

    let installer_path = download_windows_update(&app, &client, &service, &release).await?;

    {
        let _operation = manager
            .operation
            .lock()
            .map_err(|_| "Bot operation lock poisoned.".to_string())?;
        stop_bot_process(&manager, &app)?;
    }

    #[cfg(windows)]
    schedule_windows_update_after_exit(&app, &installer_path)?;

    #[cfg(not(windows))]
    {
        let _ = installer_path;
        return Err("In-app installer updates are only supported on Windows.".to_string());
    }

    Ok(())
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
            bot_import_env,
            bot_clear_token,
            bot_get_settings,
            bot_save_settings,
            bot_deploy_commands,
            bot_read_logs,
            bot_read_notifications,
            check_app_update,
            install_app_update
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
#[cfg(test)]
mod log_tail_tests {
    use super::{read_log_tail, sanitize_imported_env};
    use std::{fs, path::PathBuf};

    #[test]
    fn imported_env_keeps_integrations_but_excludes_desktop_managed_secrets() {
        let source = "DISCORD_TOKEN=private-token\nCLIENT_ID=12345678901234567\nGUILD_ID=12345678901234567\nGEMINI_API_KEY=keep-this\nTELEGRAM_BOT_TOKEN=also-keep\n";
        let (sanitized, removed) = sanitize_imported_env(source);
        assert_eq!(removed, 3);
        assert!(!sanitized.contains("private-token"));
        assert!(!sanitized.contains("DISCORD_TOKEN="));
        assert!(!sanitized.contains("CLIENT_ID="));
        assert!(!sanitized.contains("GUILD_ID="));
        assert!(sanitized.contains("GEMINI_API_KEY=keep-this"));
        assert!(sanitized.contains("TELEGRAM_BOT_TOKEN=also-keep"));
    }

    #[test]
    fn keeps_only_the_latest_four_hundred_lines() {
        let path: PathBuf = std::env::temp_dir()
            .join(format!("kirin-bots-log-tail-{}.log", std::process::id()));
        let content = (0..450).map(|line| line.to_string()).collect::<Vec<_>>().join("\n");
        fs::write(&path, content).unwrap();
        let tail = read_log_tail(&path).unwrap();
        let lines: Vec<&str> = tail.lines().collect();
        assert_eq!(lines.len(), 400);
        assert_eq!(lines.first(), Some(&"50"));
        assert_eq!(lines.last(), Some(&"449"));
        let _ = fs::remove_file(path);
    }

    #[test]
    fn accepts_optional_media_paths_and_rejects_missing_files() {
        assert_eq!(super::validate_executable_path("", "FFmpeg").unwrap(), "");
        let path = std::env::temp_dir()
            .join(format!("kirin-bots-media-path-{}.exe", std::process::id()));
        fs::write(&path, b"test").unwrap();
        let quoted = format!("\"{}\"", path.display());
        let resolved = super::validate_executable_path(&quoted, "FFmpeg").unwrap();
        assert_eq!(resolved, path.to_string_lossy().into_owned());
        let missing = format!("{}.missing", path.display());
        assert!(super::validate_executable_path(&missing, "FFmpeg").is_err());
        let _ = fs::remove_file(path);
    }
}
#[cfg(test)]
mod app_update_tests {
    use super::{dotenv_value, parse_release_checksum, stable_windows_version};

    #[test]
    fn reads_sync_credentials_from_imported_dotenv_without_logging_them() {
        let content = concat!(
            "# Worker config\n",
            "export KIRIN_SYNC_URL=\"https://kirin-bots-sync.example.workers.dev\"\n",
            "KIRIN_SYNC_TOKEN='abcdefghijklmnopqrstuvwxyz0123456789'\n",
            "UNRELATED=value\n",
            "KIRIN_SYNC_URL=https://override.example.workers.dev # local override\n"
        );

        assert_eq!(
            dotenv_value(content, "KIRIN_SYNC_URL"),
            Some("https://override.example.workers.dev".to_string())
        );
        assert_eq!(
            dotenv_value(content, "KIRIN_SYNC_TOKEN"),
            Some("abcdefghijklmnopqrstuvwxyz0123456789".to_string())
        );
        assert_eq!(dotenv_value(content, "MISSING_KEY"), None);
    }

    #[test]
    fn selects_only_the_requested_windows_installer_checksum() {
        let hash = "a".repeat(64);
        let other = "b".repeat(64);
        let sums = format!(
            "invalid line\n{other}  another-file.exe\n{hash}  Kirin-Bots-Desktop-Setup.exe\n"
        );
        assert_eq!(
            parse_release_checksum(&sums, "Kirin-Bots-Desktop-Setup.exe"),
            Some(hash)
        );
        assert_eq!(parse_release_checksum(&sums, "not-present.exe"), None);
    }

    #[test]
    fn rejects_prerelease_and_unrelated_windows_tags() {
        assert_eq!(
            stable_windows_version("desktop-v0.2.0").map(|value| value.to_string()),
            Some("0.2.0".to_string())
        );
        assert!(stable_windows_version("desktop-v0.2.0-rc.1").is_none());
        assert!(stable_windows_version("v0.2.0").is_none());
    }
}
