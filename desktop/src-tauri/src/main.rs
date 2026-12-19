#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use futures_util::{future::join, StreamExt};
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
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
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

#[derive(Debug, Deserialize, Serialize)]
struct BackupExportReceipt {
    name: String,
    path: String,
    files: usize,
    bytes: u64,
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

#[derive(Serialize)]
struct MediaEngineDiscovery {
    root: String,
    ffmpeg_path: Option<String>,
    ytdlp_path: Option<String>,
    directories_scanned: usize,
    scan_limited: bool,
    message: String,
}

#[derive(Serialize)]
struct MediaEngineInfo {
    executable_path: Option<String>,
    installed_version: Option<String>,
    latest_version: Option<String>,
    update_available: Option<bool>,
    status: String,
}

#[derive(Serialize)]
struct MediaEngineUpdateReport {
    ffmpeg: MediaEngineInfo,
    ytdlp: MediaEngineInfo,
}

#[derive(Deserialize)]
struct GithubReleaseMetadata {
    tag_name: String,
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

fn find_executable_on_path(program: &str) -> Option<PathBuf> {
    #[cfg(windows)]
    let output = {
        let mut command = Command::new("where.exe");
        command
            .arg(program)
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW);
        command.output().ok()?
    };

    #[cfg(not(windows))]
    let output = Command::new("which").arg(program).output().ok()?;

    if !output.status.success() {
        return None;
    }

    String::from_utf8_lossy(&output.stdout)
        .lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .map(PathBuf::from)
        .find(|path| path.is_file())
}

fn resolve_media_executable(configured: &str, program: &str) -> Option<PathBuf> {
    let configured = configured.trim().trim_matches('"');
    if !configured.is_empty() {
        let path = PathBuf::from(configured);
        if path.is_file() {
            return Some(path);
        }
    }
    find_executable_on_path(program)
}

fn run_media_version_command(executable: &Path, argument: &str) -> Result<String, String> {
    let mut command = Command::new(executable);
    command
        .arg(argument)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);

    let mut child = command
        .spawn()
        .map_err(|error| format!("Tidak dapat menjalankan {}: {error}", executable.display()))?;
    let deadline = Instant::now() + Duration::from_secs(6);

    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                let output = child
                    .wait_with_output()
                    .map_err(|error| format!("Tidak dapat membaca versi enjin: {error}"))?;
                if !status.success() {
                    let detail = String::from_utf8_lossy(&output.stderr);
                    return Err(format!(
                        "Arahan versi keluar dengan kod {}: {}",
                        status.code().unwrap_or(-1),
                        detail.trim().chars().take(180).collect::<String>()
                    ));
                }

                let stdout = String::from_utf8_lossy(&output.stdout);
                let stderr = String::from_utf8_lossy(&output.stderr);
                let combined = if stdout.trim().is_empty() { stderr.as_ref() } else { stdout.as_ref() };
                return extract_media_version(combined, argument)
                    .ok_or_else(|| "Output versi enjin tidak dapat dikenal pasti.".to_string());
            }
            Ok(None) if Instant::now() < deadline => thread::sleep(Duration::from_millis(40)),
            Ok(None) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err("Semakan versi melebihi had masa 6 saat.".to_string());
            }
            Err(error) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("Gagal memeriksa proses enjin: {error}"));
            }
        }
    }
}

fn extract_media_version(output: &str, argument: &str) -> Option<String> {
    let first_line = output.lines().find(|line| !line.trim().is_empty())?.trim();
    let token = if argument == "-version" {
        let words = first_line.split_whitespace().collect::<Vec<_>>();
        let version_index = words.iter().position(|word| *word == "version")?;
        *words.get(version_index + 1)?
    } else {
        first_line.split_whitespace().next()?
    };

    let token = token.trim_matches(|character: char| {
        !(character.is_ascii_alphanumeric() || character == '.' || character == '-' || character == '_')
    });
    if token.is_empty() {
        None
    } else {
        Some(token.to_string())
    }
}

fn parse_media_version(value: &str) -> Option<Version> {
    let value = value.trim().trim_start_matches(|character| character == 'v' || character == 'V');
    let lower = value.to_ascii_lowercase();
    if lower.contains("git") || lower.starts_with("n-") || lower.starts_with("unknown") {
        return None;
    }

    let core = value.split(|character| character == '-' || character == '+' || character == '_').next()?;
    let numbers = core
        .split('.')
        .map(|part| part.parse::<u64>().ok())
        .collect::<Option<Vec<_>>>()?;

    match numbers.as_slice() {
        [major, minor] => Some(Version::new(*major, *minor, 0)),
        [major, minor, patch] => Some(Version::new(*major, *minor, *patch)),
        _ => None,
    }
}

fn build_media_engine_info(
    path: Option<PathBuf>,
    installed: Option<Result<String, String>>,
    latest: Result<String, String>,
) -> MediaEngineInfo {
    let executable_path = path.as_ref().map(|value| value.to_string_lossy().into_owned());
    let installed_version = installed.as_ref().and_then(|result| result.as_ref().ok().cloned());
    let latest_version = latest.as_ref().ok().cloned();

    let status = match (&path, &installed, &latest) {
        (None, _, Ok(_)) => "Executable tidak dijumpai. Pilih fail secara manual atau gunakan Find on D:.".to_string(),
        (None, _, Err(error)) => format!("Executable tidak dijumpai; semakan versi terbaru gagal: {error}"),
        (Some(_), Some(Err(error)), _) => format!("Versi terpasang tidak dapat dibaca: {error}"),
        (Some(_), None, _) => "Versi terpasang tidak tersedia.".to_string(),
        (Some(_), Some(Ok(_)), Err(error)) => format!("Versi terpasang berjaya dibaca; semakan terbaru gagal: {error}"),
        (Some(_), Some(Ok(installed)), Ok(latest)) => {
            match (parse_media_version(installed), parse_media_version(latest)) {
                (Some(installed_version), Some(latest_version)) if latest_version > installed_version => {
                    "Update tersedia.".to_string()
                }
                (Some(_), Some(_)) => "Versi sudah terkini.".to_string(),
                _ => "Versi dikesan, tetapi binaan Git/snapshot tidak boleh dibandingkan secara stabil.".to_string(),
            }
        }
    };

    let update_available = match (installed.as_ref(), latest.as_ref()) {
        (Some(Ok(installed)), Ok(latest)) => {
            match (parse_media_version(installed), parse_media_version(latest)) {
                (Some(installed_version), Some(latest_version)) => Some(latest_version > installed_version),
                _ => None,
            }
        }
        _ => None,
    };

    MediaEngineInfo {
        executable_path,
        installed_version,
        latest_version,
        update_available,
        status,
    }
}

async fn latest_ytdlp_stable_version() -> Result<String, String> {
    let client = reqwest::Client::builder()
        .user_agent("KirinBotsDesktop-EngineChecker")
        .timeout(Duration::from_secs(12))
        .build()
        .map_err(|error| format!("HTTP client gagal: {error}"))?;

    let release = client
        .get("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest")
        .send()
        .await
        .map_err(|error| format!("GitHub tidak dapat dicapai: {error}"))?
        .error_for_status()
        .map_err(|error| format!("GitHub memulangkan ralat HTTP: {error}"))?
        .json::<GithubReleaseMetadata>()
        .await
        .map_err(|error| format!("Maklumat release yt-dlp tidak sah: {error}"))?;

    let version = release.tag_name.trim().trim_start_matches('v').to_string();
    parse_media_version(&version)
        .map(|_| version)
        .ok_or_else(|| format!("Tag yt-dlp tidak dikenali: {}", release.tag_name))
}

async fn latest_ffmpeg_stable_version() -> Result<String, String> {
    let client = reqwest::Client::builder()
        .user_agent("KirinBotsDesktop-EngineChecker")
        .timeout(Duration::from_secs(12))
        .build()
        .map_err(|error| format!("HTTP client gagal: {error}"))?;

    let version = client
        .get("https://www.gyan.dev/ffmpeg/builds/release-version")
        .send()
        .await
        .map_err(|error| format!("Server binaan FFmpeg tidak dapat dicapai: {error}"))?
        .error_for_status()
        .map_err(|error| format!("Server binaan FFmpeg memulangkan ralat HTTP: {error}"))?
        .text()
        .await
        .map_err(|error| format!("Versi FFmpeg tidak dapat dibaca: {error}"))?
        .trim()
        .to_string();

    parse_media_version(&version)
        .map(|_| version.clone())
        .ok_or_else(|| format!("Versi release FFmpeg tidak sah: {version}"))
}

#[cfg(windows)]
fn discover_media_engines_on_d() -> MediaEngineDiscovery {
    use std::collections::VecDeque;

    const MAX_DIRECTORIES: usize = 8_000;
    const MAX_DEPTH: usize = 9;
    const MAX_SCAN_TIME: Duration = Duration::from_secs(10);

    let root = PathBuf::from("D:\\");
    let mut queue = VecDeque::new();
    queue.push_back((root.clone(), 0usize));
    let mut ffmpeg_path = None;
    let mut ytdlp_path = None;
    let mut directories_scanned = 0usize;
    let started = Instant::now();
    let mut scan_limited = false;

    let ignored = [
        "$recycle.bin",
        "system volume information",
        "recovery",
        "windows",
        "programdata",
        "node_modules",
        ".git",
        ".cache",
        ".gradle",
        "target",
    ];

    while let Some((directory, depth)) = queue.pop_front() {
        if directories_scanned >= MAX_DIRECTORIES || started.elapsed() >= MAX_SCAN_TIME {
            scan_limited = true;
            break;
        }
        directories_scanned += 1;

        let Ok(entries) = fs::read_dir(&directory) else {
            continue;
        };
        let mut child_directories = Vec::new();

        for entry in entries.flatten() {
            if started.elapsed() >= MAX_SCAN_TIME {
                scan_limited = true;
                break;
            }
            let path = entry.path();
            let Ok(file_type) = entry.file_type() else {
                continue;
            };

            if file_type.is_file() {
                let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
                if name == "ffmpeg.exe" && ffmpeg_path.is_none() {
                    ffmpeg_path = Some(path.clone());
                } else if name == "yt-dlp.exe" && ytdlp_path.is_none() {
                    ytdlp_path = Some(path.clone());
                }
            } else if file_type.is_dir() && depth < MAX_DEPTH {
                let name = entry.file_name().to_string_lossy().to_ascii_lowercase();
                if !ignored.contains(&name.as_str()) {
                    child_directories.push(path);
                }
            }

            if ffmpeg_path.is_some() && ytdlp_path.is_some() {
                break;
            }
        }

        if ffmpeg_path.is_some() && ytdlp_path.is_some() {
            break;
        }

        child_directories.sort_by_key(|path: &PathBuf| {
            let name = path
                .file_name()
                .map(|value| value.to_string_lossy().to_ascii_lowercase())
                .unwrap_or_default();
            match name.as_str() {
                "mpc-hc" | "mpc-hc x64" | "k-lite codec pack" => 0,
                "tools" | "apps" | "utilities" => 1,
                "ffmpeg" | "yt-dlp" | "bin" => 2,
                "program files" | "program files (x86)" => 3,
                _ => 4,
            }
        });
        for child in child_directories {
            queue.push_back((child, depth + 1));
        }
    }

    let ffmpeg_path = ffmpeg_path.or_else(|| find_executable_on_path("ffmpeg.exe"));
    let ytdlp_path = ytdlp_path.or_else(|| find_executable_on_path("yt-dlp.exe"));
    let mut found = Vec::new();
    if let Some(path) = &ffmpeg_path {
        found.push(format!("FFmpeg: {}", path.display()));
    }
    if let Some(path) = &ytdlp_path {
        found.push(format!("yt-dlp: {}", path.display()));
    }

    let suffix = if scan_limited {
        " Imbasan dihentikan pada had keselamatan; lokasi lebih dalam mungkin belum diperiksa."
    } else {
        ""
    };
    let message = if found.is_empty() {
        format!("Tiada ffmpeg.exe atau yt-dlp.exe dijumpai pada D:\\ atau Windows PATH selepas memeriksa {directories_scanned} folder.{suffix}")
    } else {
        format!("Dijumpai: {}. Laluan belum disimpan; tekan Save settings untuk menggunakannya.{}", found.join(" · "), suffix)
    };

    MediaEngineDiscovery {
        root: root.to_string_lossy().into_owned(),
        ffmpeg_path: ffmpeg_path.map(|path| path.to_string_lossy().into_owned()),
        ytdlp_path: ytdlp_path.map(|path| path.to_string_lossy().into_owned()),
        directories_scanned,
        scan_limited,
        message,
    }
}

#[cfg(not(windows))]
fn discover_media_engines_on_d() -> MediaEngineDiscovery {
    MediaEngineDiscovery {
        root: "D:\\\\".to_string(),
        ffmpeg_path: find_executable_on_path("ffmpeg").map(|path| path.to_string_lossy().into_owned()),
        ytdlp_path: find_executable_on_path("yt-dlp").map(|path| path.to_string_lossy().into_owned()),
        directories_scanned: 0,
        scan_limited: false,
        message: "Carian pemacu D: hanya tersedia pada Windows; laluan PATH diperiksa sebagai gantian.".to_string(),
    }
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
        || !source.join("backup").join("src").join("index.js").is_file()
        || !source_manifest.is_file()
    {
        return Err("Fail runtime bot tidak lengkap. Bina semula dengan npm run prepare:runtime.".to_string());
    }

    let source_fingerprint = fs::read_to_string(&source_manifest).map_err(|error| error.to_string())?;
    let destination_fingerprint = fs::read_to_string(&destination_manifest).unwrap_or_default();
    if source_fingerprint != destination_fingerprint {
        replace_directory(&source.join("src"), &destination.join("src"))?;
        replace_directory(&source.join("node_modules"), &destination.join("node_modules"))?;
        replace_directory(&source.join("backup"), &destination.join("backup"))?;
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
fn bot_discover_media_engines() -> MediaEngineDiscovery {
    discover_media_engines_on_d()
}

#[tauri::command]
async fn bot_check_media_engine_updates(
    ffmpeg_path: String,
    ytdlp_path: String,
) -> Result<MediaEngineUpdateReport, String> {
    let ffmpeg_path = validate_executable_path(&ffmpeg_path, "FFmpeg")?;
    let ytdlp_path = validate_executable_path(&ytdlp_path, "yt-dlp")?;
    let ffmpeg_executable = resolve_media_executable(&ffmpeg_path, "ffmpeg.exe");
    let ytdlp_executable = resolve_media_executable(&ytdlp_path, "yt-dlp.exe");

    let (latest_ffmpeg, latest_ytdlp) = join(
        latest_ffmpeg_stable_version(),
        latest_ytdlp_stable_version()
    )
    .await;

    let ffmpeg_for_read = ffmpeg_executable.clone();
    let ytdlp_for_read = ytdlp_executable.clone();
    let local_versions = tokio::task::spawn_blocking(move || {
        let ffmpeg = ffmpeg_for_read.map(|path| run_media_version_command(&path, "-version"));
        let ytdlp = ytdlp_for_read.map(|path| run_media_version_command(&path, "--version"));
        (ffmpeg, ytdlp)
    })
    .await
    .map_err(|error| format!("Worker semakan enjin gagal: {error}"))?;

    Ok(MediaEngineUpdateReport {
        ffmpeg: build_media_engine_info(ffmpeg_executable, local_versions.0, latest_ffmpeg),
        ytdlp: build_media_engine_info(ytdlp_executable, local_versions.1, latest_ytdlp),
    })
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
                && root.join("bot").join("backup").join("src").join("index.js").is_file()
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

fn send_bot_control_request(
    manager: &BotManager,
    request: serde_json::Value,
) -> Result<serde_json::Value, String> {
    let control_port = {
        let mut guard = manager
            .process
            .lock()
            .map_err(|_| "Bot process lock poisoned.".to_string())?;
        let process_exited = match guard.as_mut() {
            Some(managed) => managed
                .child
                .try_wait()
                .map_err(|error| format!("Could not inspect the bot process: {error}"))?
                .is_some(),
            None => return Err("Start the bot before using Desktop controls.".to_string()),
        };

        if process_exited {
            *guard = None;
            return Err("The bot process has stopped. Start it again to manage Presence.".to_string());
        }

        guard
            .as_ref()
            .map(|managed| managed.control_port)
            .ok_or_else(|| "The bot process is no longer available.".to_string())?
    };

    let address = SocketAddr::from(([127, 0, 0, 1], control_port));
    let mut stream = TcpStream::connect_timeout(&address, Duration::from_secs(2))
        .map_err(|error| format!("Cannot connect to the local Desktop control bridge: {error}"))?;
    stream
        .set_read_timeout(Some(Duration::from_secs(125)))
        .map_err(|error| format!("Cannot set Desktop control bridge timeout: {error}"))?;
    stream
        .set_write_timeout(Some(Duration::from_secs(2)))
        .map_err(|error| format!("Cannot set Desktop control bridge write timeout: {error}"))?;

    let mut payload = serde_json::to_string(&request)
        .map_err(|error| format!("Cannot encode Desktop control request: {error}"))?;
    payload.push('\n');
    stream
        .write_all(payload.as_bytes())
        .map_err(|error| format!("Cannot send Desktop control request: {error}"))?;
    stream
        .flush()
        .map_err(|error| format!("Cannot flush Desktop control request: {error}"))?;

    let mut response = String::new();
    let bytes = BufReader::new(stream)
        .take(64 * 1024)
        .read_line(&mut response)
        .map_err(|error| format!("Cannot read Desktop control bridge response: {error}"))?;
    if bytes == 0 {
        return Err("The local Desktop control bridge closed without a response.".to_string());
    }

    let envelope: serde_json::Value = serde_json::from_str(&response)
        .map_err(|error| format!("The local Desktop control bridge returned invalid data: {error}"))?;
    if envelope.get("ok").and_then(serde_json::Value::as_bool) != Some(true) {
        let detail = envelope
            .get("error")
            .and_then(serde_json::Value::as_str)
            .unwrap_or("Desktop control action failed.");
        return Err(detail.to_string());
    }

    envelope
        .get("data")
        .cloned()
        .ok_or_else(|| "The local Desktop control bridge response is missing data.".to_string())
}

#[tauri::command]
fn bot_presence_status(manager: State<'_, BotManager>) -> Result<serde_json::Value, String> {
    let _operation = manager
        .operation
        .lock()
        .map_err(|_| "Bot operation lock poisoned.".to_string())?;
    send_bot_control_request(&manager, serde_json::json!({ "action": "status" }))
}

#[tauri::command]
fn bot_presence_set(
    manager: State<'_, BotManager>,
    activity_type: String,
    text: String,
) -> Result<serde_json::Value, String> {
    let _operation = manager
        .operation
        .lock()
        .map_err(|_| "Bot operation lock poisoned.".to_string())?;
    send_bot_control_request(
        &manager,
        serde_json::json!({
            "action": "set",
            "activityType": activity_type,
            "text": text
        }),
    )
}

#[tauri::command]
fn bot_presence_auto(
    manager: State<'_, BotManager>,
    enabled: bool,
    interval_seconds: u64,
) -> Result<serde_json::Value, String> {
    let _operation = manager
        .operation
        .lock()
        .map_err(|_| "Bot operation lock poisoned.".to_string())?;
    send_bot_control_request(
        &manager,
        serde_json::json!({
            "action": "auto",
            "enabled": enabled,
            "intervalSeconds": interval_seconds
        }),
    )
}

#[tauri::command]
fn bot_presence_reset(manager: State<'_, BotManager>) -> Result<serde_json::Value, String> {
    let _operation = manager
        .operation
        .lock()
        .map_err(|_| "Bot operation lock poisoned.".to_string())?;
    send_bot_control_request(&manager, serde_json::json!({ "action": "reset" }))
}

#[tauri::command]
fn bot_create_backup(
    app: AppHandle,
    manager: State<'_, BotManager>,
) -> Result<Option<BackupExportReceipt>, String> {
    let _operation = manager
        .operation
        .lock()
        .map_err(|_| "Bot operation lock poisoned.".to_string())?;
    ensure_bot_stopped(&manager)?;

    let timestamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    let default_name = format!("KirinBots-{timestamp}.kbu");
    let Some(mut target_path) = FileDialog::new()
        .set_title("Save Kirin Bots universal backup")
        .set_file_name(&default_name)
        .add_filter("Kirin Bots universal backup", &["kbu"])
        .save_file()
    else {
        return Ok(None);
    };
    if !target_path
        .extension()
        .and_then(|extension| extension.to_str())
        .is_some_and(|extension| extension.eq_ignore_ascii_case("kbu"))
    {
        target_path.set_extension("kbu");
    }

    let runtime = runtime_root(&app)?;
    let bot_dir = materialize_bot(&app, &runtime)?;
    let node_exe = runtime.join("node").join("node.exe");
    let script = bot_dir.join("src").join("kirin-backup-cli.js");
    if !node_exe.is_file() || !script.is_file() {
        return Err("Runtime KirinBackup tidak lengkap. Bina semula Desktop runtime dahulu.".to_string());
    }

    let mut command = Command::new(&node_exe);
    command
        .arg("src/kirin-backup-cli.js")
        .arg("create")
        .arg(&target_path)
        .current_dir(&bot_dir)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);

    let output = command
        .output()
        .map_err(|error| format!("Tidak dapat menjalankan engine eksport KirinBackup: {error}"))?;
    if !output.status.success() {
        let detail = String::from_utf8_lossy(&output.stderr)
            .trim()
            .chars()
            .take(400)
            .collect::<String>();
        return Err(if detail.is_empty() {
            "Eksport KirinBackup gagal.".to_string()
        } else {
            format!("Eksport KirinBackup gagal: {detail}")
        });
    }
    let receipt = serde_json::from_slice::<BackupExportReceipt>(&output.stdout)
        .map_err(|error| format!("Engine eksport memulangkan receipt tidak sah: {error}"))?;
    Ok(Some(receipt))
}

#[tauri::command]
fn bot_inspect_backup(
    app: AppHandle,
    manager: State<'_, BotManager>,
) -> Result<Option<serde_json::Value>, String> {
    let _operation = manager
        .operation
        .lock()
        .map_err(|_| "Bot operation lock poisoned.".to_string())?;
    ensure_bot_stopped(&manager)?;

    let Some(backup_path) = FileDialog::new()
        .set_title("Select a Kirin Bots universal backup to preview")
        .add_filter("Kirin Bots universal backup", &["kbu"])
        .pick_file()
    else {
        return Ok(None);
    };
    if !backup_path
        .extension()
        .and_then(|extension| extension.to_str())
        .is_some_and(|extension| extension.eq_ignore_ascii_case("kbu"))
    {
        return Err("Pilih fail backup .kbu yang sah.".to_string());
    }
    let backup_path = backup_path
        .canonicalize()
        .map_err(|error| format!("Tidak dapat mengesahkan fail backup: {error}"))?;
    let metadata = fs::metadata(&backup_path).map_err(|error| error.to_string())?;
    if !metadata.is_file() || metadata.len() == 0 || metadata.len() > 64 * 1024 * 1024 {
        return Err("Fail backup kosong atau melebihi had 64 MiB.".to_string());
    }
    let archive = fs::read(&backup_path).map_err(|error| error.to_string())?;
    let fingerprint = format!("{:x}", Sha256::digest(&archive));

    let runtime = runtime_root(&app)?;
    let bot_dir = materialize_bot(&app, &runtime)?;
    let node_exe = runtime.join("node").join("node.exe");
    let script = bot_dir.join("src").join("kirin-backup-cli.js");
    if !node_exe.is_file() || !script.is_file() {
        return Err("Runtime KirinBackup tidak lengkap. Bina semula Desktop runtime dahulu.".to_string());
    }

    let mut command = Command::new(&node_exe);
    command
        .arg("src/kirin-backup-cli.js")
        .arg("inspect")
        .arg(&backup_path)
        .current_dir(&bot_dir)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);

    let output = command
        .output()
        .map_err(|error| format!("Tidak dapat menjalankan preview KirinBackup: {error}"))?;
    if !output.status.success() {
        let detail = String::from_utf8_lossy(&output.stderr)
            .trim()
            .chars()
            .take(400)
            .collect::<String>();
        return Err(if detail.is_empty() {
            "Pengesahan KirinBackup gagal.".to_string()
        } else {
            format!("Pengesahan KirinBackup gagal: {detail}")
        });
    }
    let preview = serde_json::from_slice::<serde_json::Value>(&output.stdout)
        .map_err(|error| format!("Engine preview memulangkan data tidak sah: {error}"))?;
    Ok(Some(serde_json::json!({
        "backupPath": backup_path.to_string_lossy(),
        "fingerprint": fingerprint,
        "preview": preview
    })))
}

#[tauri::command]
fn bot_restore_backup(
    app: AppHandle,
    manager: State<'_, BotManager>,
    backup_path: String,
    expected_sha256: String,
) -> Result<Option<serde_json::Value>, String> {
    let _operation = manager
        .operation
        .lock()
        .map_err(|_| "Bot operation lock poisoned.".to_string())?;
    ensure_bot_stopped(&manager)?;

    let path = PathBuf::from(backup_path)
        .canonicalize()
        .map_err(|error| format!("Fail backup tidak dapat dibuka: {error}"))?;
    if !path
        .extension()
        .and_then(|extension| extension.to_str())
        .is_some_and(|extension| extension.eq_ignore_ascii_case("kbu"))
    {
        return Err("Pilih fail backup .kbu yang sah.".to_string());
    }
    let metadata = fs::metadata(&path).map_err(|error| error.to_string())?;
    if !metadata.is_file() || metadata.len() == 0 || metadata.len() > 64 * 1024 * 1024 {
        return Err("Fail backup kosong atau melebihi had 64 MiB.".to_string());
    }
    let archive = fs::read(&path).map_err(|error| error.to_string())?;
    let actual_sha256 = format!("{:x}", Sha256::digest(&archive));
    if actual_sha256 != expected_sha256 {
        return Err("Fail backup berubah selepas preview. Buka semula preview sebelum restore.".to_string());
    }

    let runtime = runtime_root(&app)?;
    let bot_dir = materialize_bot(&app, &runtime)?;
    let node_exe = runtime.join("node").join("node.exe");
    let script = bot_dir.join("src").join("kirin-backup-cli.js");
    if !node_exe.is_file() || !script.is_file() {
        return Err("Runtime KirinBackup tidak lengkap. Bina semula Desktop runtime dahulu.".to_string());
    }

    let mut command = Command::new(&node_exe);
    command
        .arg("src/kirin-backup-cli.js")
        .arg("restore")
        .arg(&path)
        .arg("--yes")
        .current_dir(&bot_dir)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);

    let output = command
        .output()
        .map_err(|error| format!("Tidak dapat menjalankan engine restore KirinBackup: {error}"))?;
    if !output.status.success() {
        let detail = String::from_utf8_lossy(&output.stderr)
            .trim()
            .chars()
            .take(400)
            .collect::<String>();
        return Err(if detail.is_empty() {
            "Restore KirinBackup gagal tanpa mesej ralat.".to_string()
        } else {
            format!("Restore KirinBackup gagal: {detail}")
        });
    }
    let receipt = serde_json::from_slice::<serde_json::Value>(&output.stdout)
        .map_err(|error| format!("Engine restore memulangkan receipt tidak sah: {error}"))?;
    Ok(Some(receipt))
}

#[derive(Debug, Deserialize)]
struct GithubReleaseAsset {
    name: String,
    browser_download_url: String,
    size: u64,
}

#[derive(Debug, Deserialize)]
struct GithubRelease {
    tag_name: String,
    draft: bool,
    prerelease: bool,
    published_at: Option<String>,
    body: Option<String>,
    assets: Vec<GithubReleaseAsset>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct AppUpdateInfo {
    current_version: String,
    latest_version: String,
    release_tag: String,
    is_prerelease: bool,
    release_notes: String,
    published_at: Option<String>,
    installer_size_bytes: u64,
}

const GITHUB_RELEASES_API: &str =
    "https://api.github.com/repos/Lanzkila/Kirin-Bots/releases?per_page=100";
const WINDOWS_INSTALLER_ASSET: &str = "Kirin-Bots-Desktop-Setup.exe";
const WINDOWS_CHECKSUM_ASSET: &str = "SHA256SUMS-WINDOWS.txt";
const MAX_WINDOWS_INSTALLER_BYTES: u64 = 1024 * 1024 * 1024;

struct PartialUpdateGuard(PathBuf);

impl Drop for PartialUpdateGuard {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

fn app_update_http_client() -> Result<reqwest::Client, String> {
    reqwest::Client::builder()
        .user_agent("Kirin-Bots-Desktop-Updater")
        .connect_timeout(Duration::from_secs(15))
        .timeout(Duration::from_secs(300))
        .build()
        .map_err(|error| format!("Could not prepare the update network client: {error}"))
}

fn windows_release_version(tag: &str) -> Option<Version> {
    let value = tag.strip_prefix("desktop-v")?;
    let version = Version::parse(value).ok()?;
    if !version.build.is_empty() {
        return None;
    }
    Some(version)
}

async fn latest_published_windows_release(
    client: &reqwest::Client,
) -> Result<Option<(GithubRelease, Version)>, String> {
    let response = client
        .get(GITHUB_RELEASES_API)
        .header("Accept", "application/vnd.github+json")
        .send()
        .await
        .map_err(|error| format!("Could not check published GitHub Windows releases: {error}"))?;

    if !response.status().is_success() {
        return Err(format!(
            "GitHub release check failed with HTTP {}.",
            response.status()
        ));
    }

    let releases: Vec<GithubRelease> = response
        .json()
        .await
        .map_err(|error| format!("GitHub returned invalid release metadata: {error}"))?;

    Ok(releases
        .into_iter()
        .filter_map(|release| {
            if release.draft {
                return None;
            }
            let version = windows_release_version(&release.tag_name)?;
            Some((release, version))
        })
        .max_by(|left, right| left.1.cmp(&right.1)))
}

fn find_release_asset<'a>(
    release: &'a GithubRelease,
    expected_name: &str,
) -> Result<&'a GithubReleaseAsset, String> {
    let asset = release
        .assets
        .iter()
        .find(|asset| asset.name == expected_name)
        .ok_or_else(|| format!("Published Windows release is missing {expected_name}."))?;

    if !asset
        .browser_download_url
        .starts_with("https://github.com/Lanzkila/Kirin-Bots/releases/download/")
    {
        return Err("GitHub returned an unexpected update asset URL.".to_string());
    }
    Ok(asset)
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

async fn check_for_windows_update(
    current_version: &str,
) -> Result<Option<AppUpdateInfo>, String> {
    let current = Version::parse(current_version)
        .map_err(|error| format!("Installed desktop version is invalid: {error}"))?;
    let client = app_update_http_client()?;
    let Some((release, latest)) = latest_published_windows_release(&client).await? else {
        return Ok(None);
    };

    if latest <= current {
        return Ok(None);
    }

    let installer_size_bytes = {
        let installer = find_release_asset(&release, WINDOWS_INSTALLER_ASSET)?;
        if installer.size == 0 || installer.size > MAX_WINDOWS_INSTALLER_BYTES {
            return Err("Published Windows installer has an invalid file size.".to_string());
        }
        installer.size
    };

    Ok(Some(AppUpdateInfo {
        current_version: current.to_string(),
        latest_version: latest.to_string(),
        release_tag: release.tag_name,
        is_prerelease: release.prerelease,
        release_notes: release.body.unwrap_or_default().chars().take(12_000).collect(),
        published_at: release.published_at,
        installer_size_bytes,
    }))
}

async fn download_windows_update(
    app: &AppHandle,
    client: &reqwest::Client,
    release: &GithubRelease,
) -> Result<PathBuf, String> {
    let installer = find_release_asset(release, WINDOWS_INSTALLER_ASSET)?;
    let checksum_asset = find_release_asset(release, WINDOWS_CHECKSUM_ASSET)?;

    if installer.size == 0 || installer.size > MAX_WINDOWS_INSTALLER_BYTES {
        return Err("Published Windows installer has an invalid file size.".to_string());
    }

    let checksum_response = client
        .get(&checksum_asset.browser_download_url)
        .send()
        .await
        .map_err(|error| format!("Could not download the Windows release checksum: {error}"))?;
    if !checksum_response.status().is_success() {
        return Err(format!(
            "Windows release checksum request failed with HTTP {}.",
            checksum_response.status()
        ));
    }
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

    let response = client
        .get(&installer.browser_download_url)
        .header("Accept", "application/octet-stream")
        .send()
        .await
        .map_err(|error| format!("Could not download the Windows installer: {error}"))?;
    if !response.status().is_success() {
        return Err(format!(
            "Windows installer download failed with HTTP {}.",
            response.status()
        ));
    }
    if let Some(content_length) = response.content_length() {
        if content_length != installer.size {
            return Err("Downloaded installer size does not match GitHub release metadata.".to_string());
        }
    }

    let mut output = tokio::fs::File::create(&partial_path)
        .await
        .map_err(|error| format!("Could not create the installer file: {error}"))?;
    let mut stream = response.bytes_stream();
    let mut digest = Sha256::new();
    let mut downloaded = 0_u64;

    while let Some(chunk) = stream.next().await {
        let chunk = chunk.map_err(|error| format!("Windows installer download failed: {error}"))?;
        downloaded = downloaded.saturating_add(chunk.len() as u64);
        if downloaded > installer.size || downloaded > MAX_WINDOWS_INSTALLER_BYTES {
            let _ = tokio::fs::remove_file(&partial_path).await;
            return Err("Windows installer download exceeded the advertised file size.".to_string());
        }
        digest.update(&chunk);
        output
            .write_all(&chunk)
            .await
            .map_err(|error| format!("Could not write the Windows installer: {error}"))?;

        let percent = ((downloaded.saturating_mul(100)) / installer.size).min(100);
        let _ = app.emit(
            "app-update-progress",
            serde_json::json!({
                "downloadedBytes": downloaded,
                "totalBytes": installer.size,
                "percent": percent
            }),
        );
    }

    output
        .flush()
        .await
        .map_err(|error| format!("Could not flush the Windows installer to disk: {error}"))?;
    drop(output);

    if downloaded != installer.size {
        let _ = tokio::fs::remove_file(&partial_path).await;
        return Err("Windows installer download is incomplete.".to_string());
    }

    let actual_hash = format!("{:x}", digest.finalize());
    if actual_hash != expected_hash {
        let _ = tokio::fs::remove_file(&partial_path).await;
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
        "@echo off\r\nsetlocal\r\ntimeout /t 2 /nobreak >nul\r\nstart \"\" /wait \"{}\" /S\r\nif errorlevel 1 goto restart_existing\r\nstart \"\" \"{}\"\r\ngoto cleanup\r\n:restart_existing\r\nstart \"\" \"{}\"\r\n:cleanup\r\ndel \"%~f0\"\r\n",
        installer_text, app_executable_text, app_executable_text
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

    append_log(app, "[Desktop] Verified Windows update downloaded; starting the NSIS installer after shutdown.");
    app.exit(0);
    Ok(())
}

#[tauri::command]
fn get_desktop_app_version(app: AppHandle) -> String {
    app.package_info().version.to_string()
}

#[tauri::command]
async fn check_app_update(app: AppHandle) -> Result<Option<AppUpdateInfo>, String> {
    let current_version = app.package_info().version.to_string();
    check_for_windows_update(&current_version).await
}

#[tauri::command]
async fn install_app_update(
    app: AppHandle,
    manager: State<'_, BotManager>,
    version: String,
) -> Result<(), String> {
    let current_version = app.package_info().version.to_string();
    let client = app_update_http_client()?;
    let Some((release, latest)) = latest_published_windows_release(&client).await? else {
        return Err("No published Windows desktop release is available.".to_string());
    };

    if latest.to_string() != version {
        return Err("The published Windows release changed after the update check. Check for updates again.".to_string());
    }
    if latest <= Version::parse(&current_version).map_err(|error| error.to_string())? {
        return Err("The installed Windows version is already current.".to_string());
    }

    let installer_path = download_windows_update(&app, &client, &release).await?;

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
            bot_discover_media_engines,
            bot_check_media_engine_updates,
            bot_deploy_commands,
            bot_read_logs,
            bot_read_notifications,
            bot_presence_status,
            bot_presence_set,
            bot_presence_auto,
            bot_presence_reset,
            bot_create_backup,
            bot_inspect_backup,
            bot_restore_backup,
            get_desktop_app_version,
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
mod media_engine_tests {
    use super::{extract_media_version, parse_media_version};

    #[test]
    fn extracts_versions_from_yt_dlp_and_ffmpeg_output() {
        assert_eq!(
            extract_media_version("2026.12.19\n", "--version"),
            Some("2026.12.19".to_string())
        );
        assert_eq!(
            extract_media_version("ffmpeg version 9.1-full_build Copyright (c)\n", "-version"),
            Some("9.1-full_build".to_string())
        );
    }

    #[test]
    fn compares_yt_dlp_date_versions_and_ffmpeg_release_versions() {
        let installed_ytdlp = parse_media_version("2026.10.26").unwrap();
        let latest_ytdlp = parse_media_version("2026.12.19").unwrap();
        assert!(latest_ytdlp > installed_ytdlp);

        let installed_ffmpeg = parse_media_version("7.1.1-full_build").unwrap();
        let latest_ffmpeg = parse_media_version("9.1").unwrap();
        assert!(latest_ffmpeg > installed_ffmpeg);
    }

    #[test]
    fn does_not_claim_git_snapshot_versions_are_stable_comparable_releases() {
        assert!(parse_media_version("2026-12-17-git-56e11dfd4e").is_none());
        assert!(parse_media_version("N-119202-gabc123").is_none());
    }
}

#[cfg(test)]
mod app_update_tests {
    use super::{parse_release_checksum, windows_release_version};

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
    fn parses_published_windows_release_tags_and_prerelease_versions() {
        assert_eq!(
            windows_release_version("desktop-v0.2.0").map(|value| value.to_string()),
            Some("0.2.0".to_string())
        );
        assert_eq!(
            windows_release_version("desktop-v0.2.1-rc.1").map(|value| value.to_string()),
            Some("0.2.1-rc.1".to_string())
        );
        assert!(windows_release_version("v0.2.0").is_none());
        assert!(windows_release_version("desktop-vinvalid").is_none());
        assert!(windows_release_version("desktop-v0.2.0+build.7").is_none());
    }

    #[test]
    fn semantic_version_ordering_prevents_downgrades() {
        let current = windows_release_version("desktop-v0.2.0").unwrap();
        let prerelease = windows_release_version("desktop-v0.2.1-rc.1").unwrap();
        let final_release = windows_release_version("desktop-v0.2.1").unwrap();
        assert!(prerelease > current);
        assert!(final_release > prerelease);
        assert!(current > windows_release_version("desktop-v0.2.0-rc.2").unwrap());
    }
}
