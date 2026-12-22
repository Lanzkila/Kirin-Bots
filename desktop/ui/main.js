'use strict';

const invoke = window.__TAURI__?.core?.invoke;
const appUpdatePolicy = window.KirinAppUpdatePolicy;
const notificationTime = window.KirinNotificationTime;
const settingsPreferences = window.KirinSettingsPreferences;
const settingsStorage = (() => { try { return window.localStorage; } catch { return null; } })();
const settingsPreferenceStore = settingsPreferences?.createStore(settingsStorage) || null;

const elements = {
  pageEyebrow: document.getElementById('page-eyebrow'),
  pageTitle: document.getElementById('page-title'),
  pageSubtitle: document.getElementById('page-subtitle'),
  settingsResetBox: document.getElementById('settings-reset-box'),
  botStatusChip: document.getElementById('bot-status-chip'),
  botStatusDot: document.getElementById('bot-status-dot'),
  botStatusLabel: document.getElementById('bot-status-label'),
  heroInlineStatus: document.getElementById('hero-inline-status'),
  statusTitle: document.getElementById('status-title'),
  statusDescription: document.getElementById('status-description'),
  pidLabel: document.getElementById('pid-label'),
  runtimeLabel: document.getElementById('runtime-label'),
  startButton: document.getElementById('start-button'),
  stopButton: document.getElementById('stop-button'),
  restartButton: document.getElementById('restart-button'),
  tokenInput: document.getElementById('token-input'),
  tokenState: document.getElementById('token-state'),
  tokenOverviewState: document.getElementById('token-overview-state'),
  saveToken: document.getElementById('save-token'),
  removeToken: document.getElementById('remove-token'),
  toggleToken: document.getElementById('toggle-token'),
  nodeState: document.getElementById('node-state'),
  ffmpegState: document.getElementById('ffmpeg-state'),
  ytdlpState: document.getElementById('ytdlp-state'),
  consoleOutput: document.getElementById('console-output'),
  overviewLogPreview: document.getElementById('overview-log-preview'),
  logState: document.getElementById('log-state'),
  copyLogs: document.getElementById('copy-logs'),
  toast: document.getElementById('toast'),
  clientId: document.getElementById('client-id'),
  guildId: document.getElementById('guild-id'),
  ffmpegPath: document.getElementById('ffmpeg-path'),
  ytdlpPath: document.getElementById('ytdlp-path'),
  ffmpegEngineStatus: document.getElementById('ffmpeg-engine-status'),
  ffmpegEngineInstalled: document.getElementById('ffmpeg-engine-installed'),
  ffmpegEngineLatest: document.getElementById('ffmpeg-engine-latest'),
  ffmpegEnginePath: document.getElementById('ffmpeg-engine-path'),
  ytdlpEngineStatus: document.getElementById('ytdlp-engine-status'),
  ytdlpEngineInstalled: document.getElementById('ytdlp-engine-installed'),
  ytdlpEngineLatest: document.getElementById('ytdlp-engine-latest'),
  ytdlpEnginePath: document.getElementById('ytdlp-engine-path'),
  findMediaEngines: document.getElementById('find-media-engines'),
  checkMediaEngineUpdates: document.getElementById('check-media-engine-updates'),
  engineUpdateNote: document.getElementById('engine-update-note'),
  saveSettings: document.getElementById('save-settings'),
  deployCommands: document.getElementById('deploy-commands'),
  settingsState: document.getElementById('settings-state'),
  settingsLanding: document.getElementById('settings-landing'),
  settingsPages: document.getElementById('settings-pages'),
  settingsActions: document.getElementById('settings-actions'),
  settingsPreferenceStatus: document.getElementById('settings-preference-status'),
  aboutDesktopVersion: document.getElementById('about-desktop-version'),
  importEnv: document.getElementById('import-env'),
  envState: document.getElementById('env-state'),
  notificationList: document.getElementById('notification-list'),
  notificationLoadState: document.getElementById('notification-load-state'),
  notificationCountTotal: document.getElementById('notification-count-total'),
  notificationCountYoutube: document.getElementById('notification-count-youtube'),
  notificationCountTwitch: document.getElementById('notification-count-twitch'),
  notificationCountGithub: document.getElementById('notification-count-github'),
  notificationCountTelegram: document.getElementById('notification-count-telegram'),
  presenceEngineState: document.getElementById('presence-engine-state'),
  presenceEffectiveType: document.getElementById('presence-effective-type'),
  presenceEffectiveText: document.getElementById('presence-effective-text'),
  presenceSourceLabel: document.getElementById('presence-source-label'),
  presenceModeLabel: document.getElementById('presence-mode-label'),
  presenceRuntimeLabel: document.getElementById('presence-runtime-label'),
  presenceAutoLabel: document.getElementById('presence-auto-label'),
  presenceRotationBadge: document.getElementById('presence-rotation-badge'),
  presenceRotationList: document.getElementById('presence-rotation-list'),
  presenceManualForm: document.getElementById('presence-manual-form'),
  presenceManualType: document.getElementById('presence-manual-type'),
  presenceTypeDropdown: document.getElementById('presence-type-dropdown'),
  presenceTypeTrigger: document.getElementById('presence-type-trigger'),
  presenceTypeValue: document.getElementById('presence-type-value'),
  presenceTypeMenu: document.getElementById('presence-type-menu'),
  presenceManualText: document.getElementById('presence-manual-text'),
  presenceManualCount: document.getElementById('presence-manual-count'),
  presenceSaveManual: document.getElementById('presence-save-manual'),
  presenceInterval: document.getElementById('presence-interval'),
  presenceEnableAuto: document.getElementById('presence-enable-auto'),
  presenceDisableAuto: document.getElementById('presence-disable-auto'),
  presenceReset: document.getElementById('presence-reset'),
  presenceLoadState: document.getElementById('presence-load-state'),
  presenceRefresh: document.getElementById('presence-refresh'),
  backupEngineStatus: document.getElementById('backup-engine-status'),
  backupCreateButton: document.getElementById('backup-create-button'),
  backupCreateNote: document.getElementById('backup-create-note'),
  backupRestoreButton: document.getElementById('backup-restore-button'),
  backupRestoreNote: document.getElementById('backup-restore-note'),
  backupRestorePreview: document.getElementById('backup-restore-preview'),
  backupPreviewTitle: document.getElementById('backup-preview-title'),
  backupPreviewMeta: document.getElementById('backup-preview-meta'),
  backupPreviewStores: document.getElementById('backup-preview-stores'),
  backupPreviewSkipped: document.getElementById('backup-preview-skipped'),
  backupConfirmRestoreButton: document.getElementById('backup-confirm-restore-button'),
  backupCancelRestoreButton: document.getElementById('backup-cancel-restore-button'),
  backupHistoryCount: document.getElementById('backup-history-count'),
  backupHistoryTitle: document.getElementById('backup-history-title'),
  backupHistoryDetail: document.getElementById('backup-history-detail'),
  checkAppUpdates: document.getElementById('check-app-updates'),
  autoUpdateChecks: document.getElementById('auto-update-checks'),
  appUpdateStatus: document.getElementById('app-update-status'),
  updateDialog: document.getElementById('app-update-dialog'),
  updateVersion: document.getElementById('update-version'),
  updateReleaseDate: document.getElementById('update-release-date'),
  updateReleaseChannel: document.getElementById('update-release-channel'),
  updateReleaseNotes: document.getElementById('update-release-notes'),
  appUpdateProgress: document.getElementById('app-update-progress'),
  updateDialogStatus: document.getElementById('update-dialog-status'),
  installAppUpdate: document.getElementById('install-app-update'),
  closeUpdateDialog: document.getElementById('close-update-dialog'),
  desktopHeaderVersion: document.getElementById('desktop-header-version'),
  footerYear: document.getElementById('footer-year')
};

function applyDesktopTheme() {
  if (!settingsPreferenceStore) return;
  const preference=settingsPreferenceStore.get('theme_mode')||'SYSTEM';
  const systemDark=window.matchMedia?.('(prefers-color-scheme: dark)').matches??true;
  const resolved=preference==='SYSTEM'?(systemDark?'dark':'light'):preference.toLowerCase();
  document.documentElement.dataset.theme=resolved;
  document.documentElement.style.colorScheme=resolved;
}
function updateSettingsPreferenceStatus(message){if(elements.settingsPreferenceStatus)elements.settingsPreferenceStatus.textContent=message;}
function handleSettingsPreferenceChange(key,value){
  if(!settingsPreferenceStore)return;
  const persisted=settingsPreferenceStore.set(key,value);
  if(key==='theme_mode')applyDesktopTheme();
  updateSettingsPreferenceStatus(persisted?'Saved on this PC. Preference-only values do not change bot runtime behavior until explicitly connected.':'This preference changed for this session but could not be saved to local storage.');
}
function renderSettingsPreferences(){
  if(!settingsPreferences||!settingsPreferenceStore){updateSettingsPreferenceStatus('Local preferences are unavailable in this WebView.');return;}
  document.querySelectorAll('[data-preference-group]').forEach(container=>settingsPreferences.renderGroup(document,container,container.dataset.preferenceGroup,settingsPreferenceStore,handleSettingsPreferenceChange));
  applyDesktopTheme();
}
function showSettingsLanding(){
  if(elements.settingsLanding)elements.settingsLanding.hidden=false;
  if(elements.settingsPages)elements.settingsPages.hidden=true;
  if(elements.settingsActions)elements.settingsActions.hidden=true;
  document.querySelectorAll('[data-settings-page]').forEach(item=>{item.hidden=true;});
  if(elements.deployCommands)elements.deployCommands.hidden=true;
}
function openSettingsPage(pageKey){
  const target=document.querySelector('[data-settings-page="'+pageKey+'"]');
  if(!target)return false;
  if(elements.settingsLanding)elements.settingsLanding.hidden=true;
  if(elements.settingsPages)elements.settingsPages.hidden=false;
  document.querySelectorAll('[data-settings-page]').forEach(item=>{item.hidden=item!==target;});
  if(elements.settingsActions)elements.settingsActions.hidden=false;
  if(elements.deployCommands)elements.deployCommands.hidden=pageKey!=='general';
  return true;
}
if (elements.footerYear) {
  const currentYear = new Date().getFullYear();
  elements.footerYear.textContent = String(currentYear);
  elements.footerYear.dateTime = String(currentYear);
}

const views = Array.from(document.querySelectorAll('[data-view]'));
const navButtons = Array.from(document.querySelectorAll('[data-view-target]'));
const navColorPicker = window.KirinNavigationColor?.createRandomColorPicker() || null;
let activeViewName = navButtons.find(button => button.classList.contains('is-active'))?.dataset.viewTarget || 'overview';
const pageDetails = {
  overview: {
    eyebrow: 'CONTROL CENTER',
    title: 'Overview',
    subtitle: 'Bot status, runtime health and recent activity.'
  },
  console: {
    eyebrow: 'DIAGNOSTICS',
    title: 'Runtime console',
    subtitle: 'Live output from the existing Kirin Bots process.'
  },
  notifications: {
    eyebrow: '',
    title: 'Notifications',
    subtitle: 'One timeline for YouTube, Twitch, GitHub and Telegram.'
  },
  presence: {
    eyebrow: '',
    title: 'Presence',
    subtitle: 'Manage the live activity shown by your Discord bot.'
  },
  backup: {
    eyebrow: 'KIRIN BOTS / DATA MANAGEMENT',
    title: 'Backup & Restore',
    subtitle: 'Manage validated .kbu snapshots from the shared Windows bot runtime.'
  },
  settings: {
    eyebrow: 'KIRIN BOTS / PREFERENCES',
    title: 'Settings',
    subtitle: 'Manage credentials and review local desktop storage.'
  }
};

let toastTimer;
let statusTimer;
let logTimer;
let actionBusy = false;
let statusInFlight = false;
let logInFlight = false;
let latestLogContent = '';
let statusErrorVisible = false;
let lastStatus = null;
let notificationsInFlight = false;
let notificationRefreshFailed = false;
let notificationLastRefreshedAt = 0;
let notificationItems = [];
let notificationFilter = 'all';
let notificationsTimer = null;
let notificationAgeTimer = null;
let presenceTimer = null;
let presenceInFlight = false;
let presenceBusy = false;
let presenceManualDirty = false;
let presenceIntervalDirty = false;
let presenceStatus = null;
let presenceLastUpdatedAt = 0;
let presenceLastUpdatedMessage = '';
let backupBusy = false;
let pendingBackupRestore = null;
let appUpdateTimer = null;
let appUpdateCheckInFlight = false;
let appUpdateInstallInFlight = false;
let availableAppUpdate = null;
const APP_UPDATE_CHECK_INTERVAL_MS = 24 * 60 * 60 * 1000;
const APP_UPDATE_LAST_CHECK_KEY = 'kirinbots.desktop.lastStableUpdateCheck';
const APP_UPDATE_AUTO_INSTALL_KEY = 'kirinbots.desktop.autoInstallUpdates';
const LEGACY_APP_UPDATE_AUTO_CHECK_KEY = 'kirinbots.desktop.autoStableUpdateCheck';

async function refreshDesktopAppVersion() {
  if (!invoke) return;

  try {
    const version = await invoke('get_desktop_app_version');
    if (typeof version !== 'string' || !/^[0-9]+[.][0-9]+[.][0-9]+(?:-[0-9A-Za-z.-]+)?$/.test(version)) {
      throw new Error('The desktop executable returned an invalid version.');
    }
    elements.desktopHeaderVersion.textContent = version;
    if(elements.aboutDesktopVersion)elements.aboutDesktopVersion.textContent=version;
  } catch (error) {
    elements.desktopHeaderVersion.textContent = 'Unknown';
    if(elements.aboutDesktopVersion)elements.aboutDesktopVersion.textContent='Unknown';
    setAppUpdateStatus('Could not read installed app version: ' + String(error?.message || error).slice(0, 140));
  }
}

function formatUpdateSize(bytes) {
  const value = Number(bytes);
  if (!Number.isFinite(value) || value <= 0) return 'Unknown size';
  const units = ['B', 'KB', 'MB', 'GB'];
  let size = value;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return size.toFixed(index === 0 ? 0 : 1) + ' ' + units[index];
}

function setAppUpdateStatus(message) {
  if (elements.appUpdateStatus) elements.appUpdateStatus.textContent = message;
}

function showAppUpdateDialog(update, automatic = false) {
  availableAppUpdate = update;
  elements.updateVersion.textContent = update.latestVersion || 'Unknown';
  elements.updateReleaseChannel.textContent = update.isPrerelease ? 'TESTING PRERELEASE' : 'STABLE RELEASE';
  elements.updateReleaseNotes.textContent = update.releaseNotes?.trim() || 'No release notes were provided.';
  const releaseDate = update.publishedAt
    ? 'Published ' + new Date(update.publishedAt).toLocaleDateString()
    : '';
  elements.updateReleaseDate.textContent = [
    update.currentVersion ? 'Installed ' + update.currentVersion : '',
    releaseDate
  ].filter(Boolean).join(' · ');
  elements.appUpdateProgress.value = 0;
  elements.appUpdateProgress.hidden = true;
  elements.updateDialogStatus.textContent = automatic
    ? 'A newer version was found. Download and installation are starting automatically.'
    : (update.isPrerelease ? 'Testing prerelease package · ' : 'Stable release package · ') +
      formatUpdateSize(update.installerSizeBytes);
  elements.installAppUpdate.hidden = automatic;
  elements.closeUpdateDialog.hidden = automatic;
  elements.installAppUpdate.disabled = false;
  elements.installAppUpdate.textContent = 'Download and update';
  elements.closeUpdateDialog.disabled = false;
  if (!elements.updateDialog.open) elements.updateDialog.showModal();
}

async function checkForAppUpdates(manual = false) {
  if (!invoke || appUpdateCheckInFlight) return;
  appUpdateCheckInFlight = true;
  elements.checkAppUpdates.disabled = true;
  elements.checkAppUpdates.textContent = 'Checking…';
  setAppUpdateStatus('Checking published Windows desktop releases…');

  try {
    const update = await invoke('check_app_update');
    try { localStorage.setItem(APP_UPDATE_LAST_CHECK_KEY, String(Date.now())); } catch {}

    if (!update) {
      availableAppUpdate = null;
      setAppUpdateStatus('No newer published Windows desktop release is available.');
      if (manual) toast('Kirin Bots is already up to date.');
      return;
    }

    const automatic = appUpdatePolicy.shouldInstallAutomatically(manual, elements.autoUpdateChecks.checked);
    showAppUpdateDialog(update, automatic);
    setAppUpdateStatus(
      (update.isPrerelease ? 'Testing prerelease ' : 'Stable release ') +
      update.latestVersion + (automatic ? ' is installing automatically.' : ' is available.')
    );
    if (automatic) {
      await installAvailableAppUpdate();
    }
  } catch (error) {
    const message = String(error?.message || error).slice(0, 220);
    setAppUpdateStatus('Update check failed: ' + message);
    if (manual) toast('Could not check Windows updates: ' + message);
  } finally {
    appUpdateCheckInFlight = false;
    elements.checkAppUpdates.disabled = false;
    elements.checkAppUpdates.textContent = 'Check now';
  }
}

async function installAvailableAppUpdate() {
  if (!invoke || !availableAppUpdate || appUpdateInstallInFlight) return;
  appUpdateInstallInFlight = true;
  elements.installAppUpdate.disabled = true;
  elements.closeUpdateDialog.disabled = true;
  elements.installAppUpdate.textContent = 'Preparing update…';
  elements.appUpdateProgress.hidden = false;
  elements.appUpdateProgress.value = 0;
  elements.updateDialogStatus.textContent = 'Downloading and verifying the Windows installer…';
  setAppUpdateStatus('Downloading Windows version ' + availableAppUpdate.latestVersion + '…');

  try {
    await invoke('install_app_update', { version: availableAppUpdate.latestVersion });
  } catch (error) {
    const message = String(error?.message || error).slice(0, 240);
    elements.updateDialogStatus.textContent = 'Update failed: ' + message;
    setAppUpdateStatus('Update failed: ' + message);
    elements.installAppUpdate.hidden = false;
    elements.closeUpdateDialog.hidden = false;
    elements.installAppUpdate.disabled = false;
    elements.closeUpdateDialog.disabled = false;
    elements.installAppUpdate.textContent = 'Try again';
    try { localStorage.removeItem(APP_UPDATE_LAST_CHECK_KEY); } catch {}
    appUpdateInstallInFlight = false;
  }
}

async function runAutomaticAppUpdateCheck() {
  if (!elements.autoUpdateChecks?.checked) return;
  let lastCheck = 0;
  try { lastCheck = Number(localStorage.getItem(APP_UPDATE_LAST_CHECK_KEY) || 0); } catch {}
  if (Date.now() - lastCheck < APP_UPDATE_CHECK_INTERVAL_MS) return;
  await checkForAppUpdates(false);
}


function toast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => elements.toast.classList.remove('visible'), 3400);
}

function setActiveView(viewName) {
  const details = pageDetails[viewName];
  if (!details) return;

  if (activeViewName !== viewName) {
    const rgb = navColorPicker?.next();
    if (rgb) document.documentElement.style.setProperty('--nav-active-rgb', rgb.join(', '));
    activeViewName = viewName;
  }

  for (const view of views) {
    const active = view.dataset.view === viewName;
    view.classList.toggle('is-active', active);
    view.hidden = !active;
  }

  for (const button of navButtons) {
    const active = button.dataset.viewTarget === viewName;
    button.classList.toggle('is-active', active);
    if (active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }

  elements.pageEyebrow.textContent = details.eyebrow;
  elements.pageEyebrow.hidden = !details.eyebrow;
  elements.pageTitle.textContent = details.title;
  elements.pageSubtitle.textContent = details.subtitle;
  elements.presenceRefresh.hidden = viewName !== 'presence';
  elements.settingsResetBox.hidden = viewName !== 'settings';
  if (viewName === 'notifications') refreshNotifications();
  if (viewName === 'presence') refreshPresence();
}

function setComponentState(element, available, availableText = 'Ready', unavailableText = 'Missing') {
  if (!element) return;
  element.textContent = available ? availableText : unavailableText;
  element.className = available ? 'state-badge' : 'state-badge pending';
}

function updateBackupButtons() {
  const running = Boolean(lastStatus?.running);
  const busy = actionBusy || backupBusy;
  const canCreate = !running && !busy;
  const canRestore = !running && !busy && !pendingBackupRestore;

  elements.backupEngineStatus.textContent = running
    ? 'STOP BOT TO BACK UP OR RESTORE'
    : 'KIRINBACKUP ENGINE READY';
  elements.backupEngineStatus.className = running
    ? 'backup-engine-status pending'
    : 'backup-engine-status connected';
  elements.backupCreateButton.disabled = !canCreate;
  elements.backupCreateButton.textContent = backupBusy ? 'Creating backup…' : 'Save backup (.kbu)';
  elements.backupCreateNote.textContent = backupBusy
    ? 'Building the portable archive and its SHA-256 manifest…'
    : running
      ? 'Stop the Desktop bot before creating a consistent snapshot.'
      : 'Uses the same five-store registry and .kbu core as the Windows CMD adapter.';
  elements.backupRestoreButton.disabled = !canRestore;
  elements.backupRestoreButton.textContent = busy
    ? 'Working…'
    : pendingBackupRestore
      ? 'Preview loaded — confirm or cancel below'
      : running
        ? 'Stop the bot to restore'
        : 'Choose .kbu and preview';
  elements.backupConfirmRestoreButton.disabled = running || busy || !pendingBackupRestore;
  elements.backupCancelRestoreButton.disabled = busy;
}

function formatBackupBytes(bytes) {
  const value = Number(bytes);
  if (!Number.isFinite(value) || value < 0) return 'Unknown size';
  if (value < 1024) return value + ' B';
  const units = ['KB', 'MB', 'GB'];
  let size = value / 1024;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return size.toFixed(size >= 10 ? 1 : 2) + ' ' + units[index];
}

function updateActionButtons() {
  const status = lastStatus || {};
  const running = Boolean(status.running);
  const tokenSaved = Boolean(status.token_saved);
  const runtimeReady = Boolean(status.runtime_ready);
  const tokenEntered = Boolean(elements.tokenInput.value.trim());

  elements.startButton.disabled = actionBusy || running || !runtimeReady || (!tokenSaved && !tokenEntered);
  elements.stopButton.disabled = actionBusy || !running;
  elements.restartButton.disabled = actionBusy || !running;
  elements.saveToken.disabled = actionBusy || running || !tokenEntered;
  elements.removeToken.disabled = actionBusy || !tokenSaved || running;
  const clientIdReady = /^[0-9]{17,20}$/.test(elements.clientId.value.trim());
  elements.saveSettings.disabled = actionBusy || running;
  elements.importEnv.disabled = actionBusy || running;
  elements.deployCommands.disabled = actionBusy || running || !tokenSaved || !clientIdReady;
  updatePresenceButtons();
  updateBackupButtons();
}

function setBusy(busy) {
  actionBusy = busy;
  updateActionButtons();
}

async function refreshLogs() {
  if (!invoke) return latestLogContent;
  if (logInFlight) return latestLogContent;
  logInFlight = true;
  try {
    const content = await invoke('bot_read_logs');
    latestLogContent = typeof content === 'string' ? content : '';
    const safeContent = latestLogContent || 'No bot output yet. Start the bot to see logs.';
    elements.consoleOutput.textContent = safeContent;
    elements.logState.textContent = latestLogContent ? 'Latest output' : 'Waiting for bot output';

    const lines = safeContent.split(/\r?\n/);
    elements.overviewLogPreview.textContent = lines.slice(-4).join('\n');
    elements.consoleOutput.scrollTop = elements.consoleOutput.scrollHeight;
    elements.copyLogs.disabled = !latestLogContent.trim();
    return latestLogContent;
  } catch (error) {
    elements.logState.textContent = String(error);
    elements.overviewLogPreview.textContent = 'Unable to read the latest runtime output.';
    elements.copyLogs.disabled = !latestLogContent.trim();
    return latestLogContent;
  } finally {
    logInFlight = false;
  }
}

function buildRuntimeLogExport(content) {
  return [
    'Kirin Bots Desktop — Runtime Logs',
    'Captured: ' + new Date().toISOString(),
    'Source: local desktop runtime',
    '',
    content.trim()
  ].join('\n');
}

async function writeClipboard(text) {
  let clipboardError = null;

  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch (error) {
      clipboardError = error;
    }
  }

  const temporary = document.createElement('textarea');
  temporary.value = text;
  temporary.setAttribute('readonly', '');
  temporary.style.position = 'fixed';
  temporary.style.opacity = '0';
  temporary.style.pointerEvents = 'none';
  document.body.appendChild(temporary);
  temporary.focus();
  temporary.select();
  temporary.setSelectionRange(0, temporary.value.length);

  let copied = false;
  try {
    copied = document.execCommand('copy');
  } finally {
    temporary.remove();
  }

  if (!copied) {
    const detail = clipboardError ? ': ' + String(clipboardError) : '';
    throw new Error('Clipboard access is unavailable' + detail);
  }
}

async function copyLogs() {
  if (!invoke || !elements.copyLogs || elements.copyLogs.disabled) return;

  elements.copyLogs.disabled = true;
  try {
    const content = await refreshLogs();
    if (!content.trim()) {
      toast('No runtime logs are available to copy yet.');
      return;
    }

    await writeClipboard(buildRuntimeLogExport(content));
    toast('Runtime logs copied to clipboard.');
  } catch (error) {
    toast('Unable to copy runtime logs: ' + String(error).slice(0, 180));
  } finally {
    elements.copyLogs.disabled = !latestLogContent.trim();
  }
}



const notificationPlatforms = ['youtube', 'twitch', 'github', 'telegram'];
const notificationLabels = { youtube: 'YouTube', twitch: 'Twitch', github: 'GitHub', telegram: 'Telegram' };
const notificationLinkHosts = {
  youtube: ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'],
  twitch: ['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'],
  github: ['github.com', 'www.github.com'],
  telegram: ['t.me', 'www.t.me', 'telegram.me', 'www.telegram.me']
};
const notificationImageHosts = ['i.ytimg.com', 'static-cdn.jtvnw.net', 'avatars.githubusercontent.com', 'user-images.githubusercontent.com'];

function safeNotificationUrl(value, allowedHosts) {
  if (typeof value !== 'string' || value.length > 2048) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || url.username || url.password || url.port || !allowedHosts.includes(url.hostname.toLowerCase())) return null;
    return url.href;
  } catch { return null; }
}
function formatNotificationTime(value) {
  const timestamp = Number(value);
  if (!Number.isFinite(timestamp) || timestamp <= 0) return 'Time unavailable';
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(timestamp));
}
function updateNotificationCounts(items) {
  elements.notificationCountTotal.textContent = String(items.length);
  for (const platform of notificationPlatforms) {
    const count = items.filter(item => item.platform === platform).length;
    const target = elements['notificationCount' + platform[0].toUpperCase() + platform.slice(1)];
    if (target) target.textContent = String(count);
  }
}
function createNotificationCard(item) {
  const platform = notificationPlatforms.includes(item.platform) ? item.platform : 'unknown';
  const card = document.createElement('article');
  card.className = 'notification-card platform-' + platform;
  const visual = document.createElement('div');
  visual.className = 'notification-card-visual';
  const imageUrl = safeNotificationUrl(item.imageUrl, notificationImageHosts);
  if (imageUrl) {
    const image = document.createElement('img');
    image.src = imageUrl;
    image.alt = '';
    image.loading = 'lazy';
    image.referrerPolicy = 'no-referrer';
    image.addEventListener('error', () => { image.remove(); visual.classList.add('is-empty'); }, { once: true });
    visual.append(image);
  } else {
    visual.classList.add('is-empty');
    const initials = document.createElement('span');
    initials.textContent = platform === 'github' ? 'GH' : platform === 'telegram' ? 'TG' : platform.slice(0, 2).toUpperCase();
    visual.append(initials);
  }
  const content = document.createElement('div');
  content.className = 'notification-card-content';
  const meta = document.createElement('div');
  meta.className = 'notification-card-meta';
  const label = document.createElement('span');
  label.className = 'notification-platform-label ' + platform;
  label.textContent = notificationLabels[platform] || 'Notification';
  const status = document.createElement('span');
  status.className = 'notification-status ' + (item.status === 'queued' ? 'queued' : 'sent');
  status.textContent = item.status === 'queued' ? 'Quiet Hours queue' : 'Delivered';
  const time = document.createElement('time');
  const epoch = Number(item.publishedAt);
  if (Number.isFinite(epoch) && epoch > 0) time.dateTime = new Date(epoch).toISOString();
  time.textContent = formatNotificationTime(item.publishedAt);
  meta.append(label, status, time);
  const title = document.createElement('h3');
  title.textContent = String(item.title || 'Untitled update').slice(0, 180);
  const source = document.createElement('p');
  source.className = 'notification-card-source';
  source.textContent = String(item.source || notificationLabels[platform] || '').slice(0, 180);
  const body = document.createElement('p');
  body.className = 'notification-card-body';
  body.textContent = String(item.body || '').slice(0, 1600);
  const footer = document.createElement('div');
  footer.className = 'notification-card-footer';
  if (item.channelId) {
    const channel = document.createElement('span');
    channel.textContent = 'Discord channel · ' + String(item.channelId).slice(0, 24);
    footer.append(channel);
  }
  const sourceUrl = safeNotificationUrl(item.url, notificationLinkHosts[platform] || []);
  if (sourceUrl) {
    const link = document.createElement('a');
    link.className = 'notification-open-link';
    link.href = sourceUrl;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = 'Open ' + (notificationLabels[platform] || 'source');
    footer.append(link);
  }
  content.append(meta, title);
  if (source.textContent) content.append(source);
  if (body.textContent) content.append(body);
  content.append(footer);
  card.append(visual, content);
  return card;
}
function renderNotifications() {
  const countable = notificationItems.filter(item => notificationPlatforms.includes(item.platform));
  updateNotificationCounts(countable);
  const visible = notificationFilter === 'all' ? countable : countable.filter(item => item.platform === notificationFilter);
  elements.notificationList.replaceChildren();
  if (!visible.length) {
    const empty = document.createElement('div');
    empty.className = 'notification-empty';
    const mark = document.createElement('span');
    mark.className = 'notification-empty-mark';
    mark.textContent = 'N';
    const heading = document.createElement('strong');
    heading.textContent = notificationFilter === 'all' ? 'No notifications yet' : 'No ' + notificationLabels[notificationFilter] + ' updates yet';
    const text = document.createElement('p');
    text.textContent = 'New updates appear here after the bot receives them. Existing subscriptions and Telegram bridges are kept unchanged.';
    empty.append(mark, heading, text);
    elements.notificationList.append(empty);
    return;
  }
  const fragment = document.createDocumentFragment();
  for (const item of visible) fragment.append(createNotificationCard(item));
  elements.notificationList.append(fragment);
}
function updateNotificationLoadState() {
  if (!notificationLastRefreshedAt || notificationsInFlight || notificationRefreshFailed) return;

  const count = notificationItems.filter(item => notificationPlatforms.includes(item.platform)).length;
  const countLabel = count + ' recent event' + (count === 1 ? '' : 's');
  const updatedLabel = 'Dikemas Kini : ' + notificationTime.formatRelativeTime(notificationLastRefreshedAt);
  elements.notificationLoadState.textContent = countLabel + ' · ' + updatedLabel;
}

async function refreshNotifications() {
  if (!invoke || notificationsInFlight) return;
  notificationsInFlight = true;
  notificationRefreshFailed = false;
  elements.notificationLoadState.textContent = 'Refreshing…';

  try {
    const result = await invoke('bot_read_notifications');
    notificationItems = Array.isArray(result) ? result : [];
    renderNotifications();
    notificationLastRefreshedAt = Date.now();
  } catch (error) {
    notificationRefreshFailed = true;
    elements.notificationLoadState.textContent = 'Could not load notifications: ' + String(error).slice(0, 160);
  } finally {
    notificationsInFlight = false;
    if (!notificationRefreshFailed) updateNotificationLoadState();
  }
}
for (const filter of document.querySelectorAll('[data-notification-filter]')) {
  filter.addEventListener('click', () => {
    notificationFilter = filter.dataset.notificationFilter || 'all';
    for (const button of document.querySelectorAll('[data-notification-filter]')) {
      const active = button === filter;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', active ? 'true' : 'false');
    }
    renderNotifications();
  });
}
document.getElementById('refresh-notifications').addEventListener('click', refreshNotifications);

function renderMediaEngineInfo(prefix, info) {
  const statusElement = elements[prefix + 'EngineStatus'];
  const installedElement = elements[prefix + 'EngineInstalled'];
  const latestElement = elements[prefix + 'EngineLatest'];
  const pathElement = elements[prefix + 'EnginePath'];
  if (!info) return;

  installedElement.textContent = info.installed_version || 'Not detected';
  latestElement.textContent = info.latest_version || 'Unavailable';
  pathElement.textContent = info.executable_path || 'Executable not found; set a path or search D:.';
  statusElement.textContent = info.status || 'No status available';
  statusElement.classList.toggle('available', info.update_available === true);
  statusElement.classList.toggle('current', info.update_available === false);
  statusElement.classList.toggle('unknown', info.update_available === null || info.update_available === undefined);
}

async function discoverMediaEngines() {
  if (!invoke || actionBusy) return;
  elements.findMediaEngines.disabled = true;
  elements.engineUpdateNote.textContent = 'Scanning D: for standalone ffmpeg.exe and yt-dlp.exe…';
  try {
    const result = await invoke('bot_discover_media_engines');
    if (result.ffmpeg_path) elements.ffmpegPath.value = result.ffmpeg_path;
    if (result.ytdlp_path) elements.ytdlpPath.value = result.ytdlp_path;
    elements.engineUpdateNote.textContent = result.message
      + ' Save settings to keep the detected paths for the next bot start.';
    if (result.ffmpeg_path || result.ytdlp_path) {
      toast('Media executable paths detected. Review them and save settings.');
    }
  } catch (error) {
    elements.engineUpdateNote.textContent = 'Engine discovery failed: ' + String(error?.message || error).slice(0, 220);
  } finally {
    elements.findMediaEngines.disabled = false;
  }
}

async function checkMediaEngineUpdates() {
  if (!invoke || actionBusy) return;
  elements.checkMediaEngineUpdates.disabled = true;
  elements.engineUpdateNote.textContent = 'Reading local engine versions and checking current Stable releases…';
  try {
    const report = await invoke('bot_check_media_engine_updates', {
      ffmpegPath: elements.ffmpegPath.value.trim(),
      ytdlpPath: elements.ytdlpPath.value.trim()
    });
    renderMediaEngineInfo('ffmpeg', report.ffmpeg);
    renderMediaEngineInfo('ytdlp', report.ytdlp);
    const available = [report.ffmpeg, report.ytdlp]
      .filter(item => item?.update_available === true).length;
    elements.engineUpdateNote.textContent = available
      ? available + ' engine update(s) available. This check does not install or replace anything.'
      : 'Engine version check completed. Review each engine status; Git/snapshot builds may not be comparable to Stable.';
  } catch (error) {
    elements.engineUpdateNote.textContent = 'Engine update check failed: ' + String(error?.message || error).slice(0, 220);
  } finally {
    elements.checkMediaEngineUpdates.disabled = false;
  }
}

async function refreshDesktopSettings() {
  if (!invoke) return;
  try {
    const settings = await invoke('bot_get_settings');
    elements.clientId.value = settings.client_id || '';
    elements.guildId.value = settings.guild_id || '';
    elements.ffmpegPath.value = settings.ffmpeg_path || '';
    elements.ytdlpPath.value = settings.ytdlp_path || '';
    elements.settingsState.textContent = settings.guild_id
      ? 'Saved locally · slash commands target the selected test server.'
      : 'Saved locally · slash commands will be registered globally.';
    updateActionButtons();
  } catch (error) {
    elements.settingsState.textContent = 'Unable to load desktop settings: ' + error;
  }
}

async function refreshStatus() {
  if (!invoke || statusInFlight) return;
  statusInFlight = true;
  try {
    const status = await invoke('bot_status');
    lastStatus = status;
    statusErrorVisible = false;
    const running = Boolean(status.running);
    const tokenSaved = Boolean(status.token_saved);
    const runtimeReady = Boolean(status.runtime_ready);

    elements.statusTitle.textContent = running ? 'Bot is running' : 'Not running';
    elements.statusDescription.textContent = running
      ? 'Kirin Bots is running in the background. You can minimize this window.'
      : tokenSaved
        ? 'Your token is saved. Start the bot whenever you are ready.'
        : 'Save your Discord bot token in Settings, then start Kirin Bots.';

    elements.pidLabel.innerHTML = '<span class="meta-key">PROCESS</span> ' + (status.pid ? String(status.pid) : '—');
    elements.runtimeLabel.innerHTML = '<span class="meta-key">RUNTIME</span> ' + (runtimeReady ? 'Ready' : 'Not prepared');
    elements.botStatusLabel.textContent = running ? 'Running' : 'Stopped';
    elements.heroInlineStatus.textContent = running ? 'Running' : 'Stopped';
    elements.botStatusDot.className = running ? 'status-dot running' : 'status-dot idle';
    elements.botStatusChip.classList.toggle('is-running', running);

    setComponentState(elements.nodeState, runtimeReady);
    setComponentState(elements.ffmpegState, Boolean(status.ffmpeg_ready), 'Detected', 'Not found');
    setComponentState(elements.ytdlpState, Boolean(status.ytdlp_ready), 'Detected', 'Not found');

    elements.tokenState.textContent = tokenSaved
      ? 'Token saved securely in Windows Credential Manager.'
      : 'No token saved yet.';
    elements.tokenOverviewState.textContent = tokenSaved
      ? 'Discord token is securely saved'
      : 'No Discord token saved yet';
    elements.removeToken.dataset.saved = tokenSaved ? 'true' : 'false';
    elements.stopButton.dataset.running = running ? 'true' : 'false';
    updateActionButtons();
    if (!running && !document.getElementById('view-presence').hidden) {
      presenceStatus = null;
      renderPresence();
    }
  } catch (error) {
    if (!statusErrorVisible) toast('Unable to read desktop status: ' + error);
    statusErrorVisible = true;
  } finally {
    statusInFlight = false;
    updateActionButtons();
  }
}


function getPresenceTypeOptions() {
  return Array.from(elements.presenceTypeMenu.querySelectorAll('[role="option"]'));
}

function syncPresenceActivityTypeMenu() {
  const options = getPresenceTypeOptions();
  const selected = options.find(option => option.dataset.value === elements.presenceManualType.value);
  if (!selected) return;

  const selectedLabel = selected.querySelector('.presence-option-copy strong');
  elements.presenceTypeValue.textContent = selectedLabel?.textContent || selected.dataset.value;
  for (const option of options) {
    const isSelected = option === selected;
    option.setAttribute('aria-selected', String(isSelected));
    option.tabIndex = isSelected ? 0 : -1;
  }
}

function setPresenceTypeMenuOpen(open, focusCurrent = false, restoreTrigger = false) {
  if (open && elements.presenceTypeTrigger.disabled) return;

  elements.presenceTypeMenu.hidden = !open;
  elements.presenceTypeTrigger.setAttribute('aria-expanded', String(open));
  elements.presenceTypeTrigger.classList.toggle('is-open', open);

  if (open && focusCurrent) {
    const options = getPresenceTypeOptions();
    const selected = options.find(option => option.dataset.value === elements.presenceManualType.value);
    (selected || options[0])?.focus();
  } else if (!open && restoreTrigger) {
    elements.presenceTypeTrigger.focus();
  }
}

function focusPresenceTypeOption(index) {
  const options = getPresenceTypeOptions();
  if (!options.length) return;

  const nextIndex = (index + options.length) % options.length;
  for (let optionIndex = 0; optionIndex < options.length; optionIndex += 1) {
    options[optionIndex].tabIndex = optionIndex === nextIndex ? 0 : -1;
  }
  options[nextIndex].focus();
}

function selectPresenceActivityType(value) {
  const isSupported = getPresenceTypeOptions().some(option => option.dataset.value === value);
  if (!isSupported || elements.presenceManualType.disabled) return;

  elements.presenceManualType.value = value;
  syncPresenceActivityTypeMenu();
  elements.presenceManualType.dispatchEvent(new Event('change', { bubbles: true }));
  setPresenceTypeMenuOpen(false, false, true);
}

function updatePresenceButtons() {
  const ready = Boolean(lastStatus?.running && presenceStatus?.running);
  const disabled = !ready || actionBusy || presenceBusy;
  elements.presenceManualType.disabled = disabled;
  elements.presenceTypeTrigger.disabled = disabled;
  if (disabled && !elements.presenceTypeMenu.hidden) setPresenceTypeMenuOpen(false);
  elements.presenceManualText.disabled = disabled;
  elements.presenceInterval.disabled = disabled;
  elements.presenceSaveManual.disabled = disabled;
  elements.presenceEnableAuto.disabled = disabled;
  elements.presenceEnableAuto.textContent = presenceStatus?.autoEnabled ? 'Apply Auto interval' : 'Enable Auto';
  elements.presenceDisableAuto.disabled = disabled || !presenceStatus?.autoEnabled;
  elements.presenceReset.disabled = disabled;
  elements.presenceRefresh.disabled = presenceInFlight || !lastStatus?.running;
}

function renderPresenceRotation(entries) {
  const rotation = Array.isArray(entries)
    ? entries.filter(entry => entry && typeof entry.type === 'string' && typeof entry.text === 'string')
    : [];

  elements.presenceRotationList.replaceChildren();
  elements.presenceRotationBadge.textContent = rotation.length
    ? rotation.length + ' activities'
    : 'Not available';

  if (!rotation.length) {
    const empty = document.createElement('p');
    empty.className = 'presence-rotation-empty';
    empty.textContent = lastStatus?.running
      ? 'The running bot has not supplied an idle rotation list.'
      : 'Start the bot to load its live idle rotation.';
    elements.presenceRotationList.append(empty);
    return;
  }

  const fragment = document.createDocumentFragment();
  for (const [index, entry] of rotation.entries()) {
    const item = document.createElement('div');
    item.className = 'presence-rotation-item';

    const sequence = document.createElement('span');
    sequence.className = 'presence-rotation-index';
    sequence.textContent = String(index + 1).padStart(2, '0');

    const details = document.createElement('div');
    const type = document.createElement('strong');
    type.textContent = entry.type.charAt(0).toUpperCase() + entry.type.slice(1);
    const activity = document.createElement('small');
    activity.textContent = entry.text;
    details.append(type, activity);

    const kind = document.createElement('span');
    kind.className = 'presence-rotation-kind';
    kind.textContent = 'IDLE';

    item.append(sequence, details, kind);
    fragment.append(item);
  }
  elements.presenceRotationList.append(fragment);
}

function updatePresenceLoadState() {
  if (!presenceLastUpdatedAt || !presenceLastUpdatedMessage) return;
  elements.presenceLoadState.textContent = presenceLastUpdatedMessage + ' · ' +
    notificationTime.formatRelativeTime(presenceLastUpdatedAt);
}

function setPresenceLoadState(message) {
  presenceLastUpdatedAt = Date.now();
  presenceLastUpdatedMessage = message;
  updatePresenceLoadState();
}

function clearPresenceLoadState(message) {
  presenceLastUpdatedAt = 0;
  presenceLastUpdatedMessage = '';
  elements.presenceLoadState.textContent = message;
}

function renderPresence() {
  const snapshot = presenceStatus || {};
  const effective = snapshot.effective || snapshot.manual || {};
  const manual = snapshot.manual || {};
  const ready = Boolean(snapshot.running);
  const processRunning = Boolean(lastStatus?.running);

  elements.presenceEngineState.textContent = ready
    ? 'LIVE'
    : processRunning ? 'CONNECTING' : 'BOT OFFLINE';
  elements.presenceEngineState.className = 'presence-engine-state ' + (ready ? 'ready' : 'pending');

  const type = String(effective.type || 'playing');
  elements.presenceEffectiveType.textContent = type.charAt(0).toUpperCase() + type.slice(1);
  elements.presenceEffectiveText.textContent = String(effective.text || (snapshot.autoEnabled ? 'Auto activity pending' : '/help'));
  const sourceLabels = {
    manual: 'MANUAL',
    auto: 'IDLE ROTATION',
    runtime: 'RUNTIME OVERRIDE',
    chat: 'CHAT ACTIVITY'
  };
  elements.presenceSourceLabel.textContent = sourceLabels[snapshot.source] || (ready ? 'DISCORD PRESENCE' : 'NOT CONNECTED');
  elements.presenceModeLabel.textContent = snapshot.autoEnabled ? 'Auto' : snapshot.mode === 'manual' ? 'Manual' : '—';

  const runtimeLabels = {
    manual: 'Fixed manual activity',
    idle: 'Idle rotation',
    playing: 'Music playing',
    paused: 'Music paused',
    buffering: 'Music buffering',
    reconnecting: 'Voice reconnecting',
    typing: 'Discord typing',
    message: 'Discord message',
    music_request: 'Music request'
  };
  elements.presenceRuntimeLabel.textContent = runtimeLabels[snapshot.runtimeState] || (processRunning ? 'Waiting for Discord' : 'Bot stopped');
  elements.presenceAutoLabel.textContent = snapshot.autoEnabled ? String(snapshot.intervalSeconds || 45) + 's interval' : 'OFF';
  renderPresenceRotation(snapshot.rotationEntries);

  if (!presenceManualDirty) {
    if (manual.type) elements.presenceManualType.value = manual.type;
    syncPresenceActivityTypeMenu();
    if (typeof manual.text === 'string') {
      elements.presenceManualText.value = manual.text;
      updatePresenceTextCount();
    }
  }
  if (!presenceIntervalDirty && Number.isInteger(snapshot.intervalSeconds)) {
    elements.presenceInterval.value = String(snapshot.intervalSeconds);
  }

  if (!processRunning) {
    clearPresenceLoadState('Start the bot to load and change live Discord Presence.');
  } else if (!ready) {
    clearPresenceLoadState('Waiting for the Discord client to become ready…');
  }
  updatePresenceButtons();
}

function updatePresenceTextCount() {
  const length = Array.from(elements.presenceManualText.value).length;
  elements.presenceManualCount.textContent = length + ' / 128';
  elements.presenceManualCount.classList.toggle('is-over-limit', length > 128);
}

async function refreshPresence(showErrors = false) {
  if (!invoke || presenceInFlight) return;
  if (!lastStatus?.running) {
    presenceStatus = null;
    renderPresence();
    return;
  }

  presenceInFlight = true;
  updatePresenceButtons();
  try {
    const snapshot = await invoke('bot_presence_status');
    presenceStatus = snapshot && typeof snapshot === 'object' ? snapshot : null;
    renderPresence();
    if (presenceStatus?.running) {
      setPresenceLoadState('Live Presence loaded');
    }
  } catch (error) {
    presenceStatus = null;
    renderPresence();
    clearPresenceLoadState('Presence unavailable: ' + String(error).slice(0, 180));
    if (showErrors) toast('Could not read Discord Presence: ' + error);
  } finally {
    presenceInFlight = false;
    updatePresenceButtons();
  }
}

async function runPresenceCommand(command, payload, successMessage) {
  if (!invoke) return toast('Desktop control bridge is unavailable.');
  if (!lastStatus?.running || !presenceStatus?.running) {
    return toast('Start the bot and wait for Discord to connect before changing Presence.');
  }

  presenceBusy = true;
  updatePresenceButtons();
  try {
    const snapshot = await invoke(command, payload);
    presenceStatus = snapshot;
    if (command === 'bot_presence_set') presenceManualDirty = false;
    if (command === 'bot_presence_auto') presenceIntervalDirty = false;
    if (command === 'bot_presence_reset') {
      presenceManualDirty = false;
      presenceIntervalDirty = false;
    }
    renderPresence();
    setPresenceLoadState('Saved and applied');
    toast(successMessage);
  } catch (error) {
    clearPresenceLoadState('Presence update failed: ' + String(error).slice(0, 180));
    toast('Could not update Presence: ' + error);
  } finally {
    presenceBusy = false;
    updatePresenceButtons();
  }
}

for (const button of navButtons) {
  button.addEventListener('click', () => setActiveView(button.dataset.viewTarget));
}


syncPresenceActivityTypeMenu();

elements.presenceTypeTrigger.addEventListener('click', () => {
  const shouldOpen = elements.presenceTypeMenu.hidden;
  setPresenceTypeMenuOpen(shouldOpen, shouldOpen);
});

elements.presenceTypeTrigger.addEventListener('keydown', event => {
  if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key)) {
    event.preventDefault();
    setPresenceTypeMenuOpen(true, true);
  } else if (event.key === 'Escape' && !elements.presenceTypeMenu.hidden) {
    event.preventDefault();
    setPresenceTypeMenuOpen(false, false, true);
  }
});

elements.presenceTypeMenu.addEventListener('click', event => {
  const option = event.target.closest('[role="option"]');
  if (!option || !elements.presenceTypeMenu.contains(option)) return;
  selectPresenceActivityType(option.dataset.value);
});

elements.presenceTypeMenu.addEventListener('keydown', event => {
  const options = getPresenceTypeOptions();
  const activeIndex = options.indexOf(document.activeElement);
  const selectedIndex = options.findIndex(option => option.dataset.value === elements.presenceManualType.value);
  const currentIndex = activeIndex >= 0 ? activeIndex : Math.max(0, selectedIndex);

  switch (event.key) {
    case 'ArrowDown':
      event.preventDefault();
      focusPresenceTypeOption(currentIndex + 1);
      break;
    case 'ArrowUp':
      event.preventDefault();
      focusPresenceTypeOption(currentIndex - 1);
      break;
    case 'Home':
      event.preventDefault();
      focusPresenceTypeOption(0);
      break;
    case 'End':
      event.preventDefault();
      focusPresenceTypeOption(options.length - 1);
      break;
    case 'Enter':
    case ' ':
      event.preventDefault();
      if (activeIndex >= 0) selectPresenceActivityType(options[activeIndex].dataset.value);
      break;
    case 'Escape':
      event.preventDefault();
      setPresenceTypeMenuOpen(false, false, true);
      break;
    case 'Tab':
      setPresenceTypeMenuOpen(false);
      break;
    default:
      break;
  }
});

document.addEventListener('pointerdown', event => {
  if (!elements.presenceTypeDropdown.contains(event.target)) {
    setPresenceTypeMenuOpen(false);
  }
});

elements.presenceManualType.addEventListener('change', () => {
  presenceManualDirty = true;
  syncPresenceActivityTypeMenu();
});
elements.presenceManualText.addEventListener('input', () => {
  presenceManualDirty = true;
  updatePresenceTextCount();
});
elements.presenceInterval.addEventListener('input', () => {
  presenceIntervalDirty = true;
});
elements.presenceManualForm?.addEventListener('submit', event => {
  event.preventDefault();
  const text = elements.presenceManualText.value.trim();
  if (!text) return toast('Activity text cannot be empty.');
  if (Array.from(text).length > 128) return toast('Activity text is limited to 128 characters.');
  runPresenceCommand('bot_presence_set', {
    activityType: elements.presenceManualType.value,
    text
  }, 'Manual Discord activity updated.');
});
elements.presenceEnableAuto.addEventListener('click', () => {
  const intervalSeconds = Number(elements.presenceInterval.value);
  if (!Number.isInteger(intervalSeconds) || intervalSeconds < 30 || intervalSeconds > 3600) {
    return toast('Auto interval must be between 30 and 3600 seconds.');
  }
  runPresenceCommand('bot_presence_auto', { enabled: true, intervalSeconds }, 'Auto Presence enabled.');
});
elements.presenceDisableAuto.addEventListener('click', () => {
  const intervalSeconds = Number(presenceStatus?.intervalSeconds || 45);
  runPresenceCommand('bot_presence_auto', { enabled: false, intervalSeconds }, 'Auto Presence disabled.');
});
elements.presenceReset.addEventListener('click', () => {
  runPresenceCommand('bot_presence_reset', {}, 'Presence reset to Playing /help.');
});
elements.presenceRefresh.addEventListener('click', () => refreshPresence(true));

elements.backupCreateButton.addEventListener('click', async () => {
  if (lastStatus?.running) {
    toast('Stop the Desktop bot before creating a consistent backup.');
    return;
  }
  if (backupBusy || actionBusy) return;

  backupBusy = true;
  updateActionButtons();
  try {
    const result = await invoke('bot_create_backup');
    if (!result) {
      elements.backupCreateNote.textContent = 'Backup export cancelled.';
      return;
    }

    elements.backupHistoryCount.textContent = '1 EXPORT THIS SESSION';
    elements.backupHistoryTitle.textContent = result.name || 'Universal backup saved';
    elements.backupHistoryDetail.textContent =
      Number(result.files || 0) + ' portable stores · ' +
      formatBackupBytes(result.bytes) + ' · ' +
      (result.path || 'Save location unavailable');
    elements.backupCreateNote.textContent = 'Universal .kbu saved to ' + (result.path || result.name);
    toast('Universal backup saved: ' + (result.name || 'Kirin Bots .kbu'));
  } catch (error) {
    const detail = String(error?.message || error).slice(0, 220);
    elements.backupCreateNote.textContent = 'Backup export failed: ' + detail;
    toast('Could not create backup: ' + detail);
  } finally {
    backupBusy = false;
    updateActionButtons();
  }
});

elements.backupRestoreButton.addEventListener('click', async () => {
  if (lastStatus?.running) {
    toast('Stop the Desktop bot before previewing a restore.');
    return;
  }
  if (backupBusy || actionBusy || pendingBackupRestore) return;

  backupBusy = true;
  updateActionButtons();
  try {
    const result = await invoke('bot_inspect_backup');
    if (!result) {
      elements.backupRestoreNote.textContent = 'Backup selection cancelled.';
      return;
    }
    const preview = result.preview || {};
    pendingBackupRestore = {
      backupPath: result.backupPath,
      fingerprint: result.fingerprint
    };
    elements.backupPreviewTitle.textContent = 'Kirin Bots ' + (preview.format || 'KirinBackup') +
      ' v' + String(preview.formatVersion || 1);
    elements.backupPreviewMeta.textContent =
      'Source: ' + String(preview.sourcePlatform || 'unknown') +
      ' · App version: ' + String(preview.appVersion || 'unknown') +
      ' · Created: ' + String(preview.createdAtUtc || 'unknown');
    elements.backupPreviewStores.textContent = 'Stores: ' +
      (Array.isArray(preview.stores) ? preview.stores.map(store => store.storeId).join(', ') : 'none');
    elements.backupPreviewSkipped.textContent = Array.isArray(preview.skippedStores) && preview.skippedStores.length
      ? 'Optional stores skipped: ' + preview.skippedStores.join(', ')
      : 'No optional stores skipped.';
    elements.backupRestorePreview.hidden = false;
    elements.backupRestoreNote.textContent = 'Archive validated. Confirm Restore below to replace portable data.';
  } catch (error) {
    const detail = String(error?.message || error).slice(0, 220);
    elements.backupRestoreNote.textContent = 'Backup preview failed: ' + detail;
    toast('Could not preview backup: ' + detail);
  } finally {
    backupBusy = false;
    updateActionButtons();
  }
});

elements.backupConfirmRestoreButton.addEventListener('click', async () => {
  if (!pendingBackupRestore || backupBusy || actionBusy) return;
  if (lastStatus?.running) {
    toast('Stop the Desktop bot before restoring.');
    updateBackupButtons();
    return;
  }

  backupBusy = true;
  updateActionButtons();
  try {
    const receipt = await invoke('bot_restore_backup', {
      backupPath: pendingBackupRestore.backupPath,
      expectedSha256: pendingBackupRestore.fingerprint
    });
    if (!receipt) {
      elements.backupRestoreNote.textContent = 'Restore cancelled.';
      return;
    }
    elements.backupHistoryCount.textContent = '1 RESTORE THIS SESSION';
    elements.backupHistoryTitle.textContent = 'Universal backup restored';
    elements.backupHistoryDetail.textContent =
      (Array.isArray(receipt.restored) ? receipt.restored.length : 0) + ' stores restored · Safety snapshot: ' +
      String(receipt.safetySnapshot || 'saved before restore');
    elements.backupRestoreNote.textContent = 'Restore completed. Keep the safety snapshot until the bot is verified.';
    elements.backupRestorePreview.hidden = true;
    pendingBackupRestore = null;
    toast('KirinBackup restored successfully.');
    await refreshStatus();
  } catch (error) {
    const detail = String(error?.message || error).slice(0, 220);
    elements.backupRestoreNote.textContent = 'Restore failed: ' + detail;
    toast('Could not restore backup: ' + detail);
  } finally {
    backupBusy = false;
    updateActionButtons();
  }
});

elements.backupCancelRestoreButton.addEventListener('click', () => {
  if (backupBusy || actionBusy) return;
  pendingBackupRestore = null;
  elements.backupRestorePreview.hidden = true;
  elements.backupRestoreNote.textContent = 'Preview cancelled. No data was changed.';
  updateBackupButtons();
});

document.querySelectorAll('[data-route]').forEach(link => {
  link.addEventListener('click', event => {
    event.preventDefault();
    setActiveView(link.dataset.route);
  });
});

document.querySelectorAll('[data-settings-open]').forEach(button=>button.addEventListener('click',()=>openSettingsPage(button.dataset.settingsOpen)));
document.querySelectorAll('[data-settings-back]').forEach(button=>button.addEventListener('click',showSettingsLanding));
document.getElementById('reset-settings-preferences')?.addEventListener('click',()=>{
 if(!settingsPreferenceStore||!window.confirm('Reset the added local preferences to their defaults? Bot credentials, Discord IDs, media paths, Presence, and app-update settings will not be changed.'))return;
 const persisted=settingsPreferenceStore.reset();renderSettingsPreferences();
 updateSettingsPreferenceStatus(persisted?'Added preferences have been reset to their defaults.':'Preferences were reset for this session but could not be saved.');
});
if(settingsPreferences&&settingsPreferenceStore){
 renderSettingsPreferences();
 const systemTheme=window.matchMedia?.('(prefers-color-scheme: dark)');
 systemTheme?.addEventListener?.('change',()=>{if(settingsPreferenceStore.get('theme_mode')==='SYSTEM')applyDesktopTheme();});
}
showSettingsLanding();
document.getElementById('open-settings').addEventListener('click', () => setActiveView('settings'));
document.getElementById('open-console').addEventListener('click', () => setActiveView('console'));
document.getElementById('open-console-bottom').addEventListener('click', () => setActiveView('console'));

elements.tokenInput.addEventListener('input', updateActionButtons);
for (const input of [elements.clientId, elements.guildId, elements.ffmpegPath, elements.ytdlpPath]) {
  input.addEventListener('input', updateActionButtons);
}

elements.toggleToken.addEventListener('click', () => {
  const reveal = elements.tokenInput.type === 'password';
  elements.tokenInput.type = reveal ? 'text' : 'password';
  elements.toggleToken.textContent = reveal ? 'Hide' : 'Show';
  elements.toggleToken.setAttribute('aria-label', reveal ? 'Hide token' : 'Show token');
});

elements.saveToken.addEventListener('click', async () => {
  const token = elements.tokenInput.value.trim();
  if (!token) return toast('Paste your Discord bot token first.');
  setBusy(true);
  try {
    await invoke('bot_save_token', { token });
    elements.tokenInput.value = '';
    updateActionButtons();
    toast('Token saved in Windows Credential Manager.');
  } catch (error) {
    toast('Could not save token: ' + error);
  } finally {
    await refreshStatus();
    setBusy(false);
  }
});

elements.removeToken.addEventListener('click', async () => {
  if (!window.confirm('Remove the saved Discord bot token from this PC?')) return;
  setBusy(true);
  try {
    await invoke('bot_clear_token');
    toast('Saved token removed.');
  } catch (error) {
    toast('Could not remove token: ' + error);
  } finally {
    await refreshStatus();
    setBusy(false);
  }
});

elements.importEnv.addEventListener('click', async () => {
  if (!window.confirm('Import your existing bot .env file into this Windows desktop profile? The selected file stays on this PC. DISCORD_TOKEN, CLIENT_ID and GUILD_ID entries are excluded because Desktop manages them separately.')) return;
  setBusy(true);
  elements.envState.textContent = 'Choose your existing .env file…';
  try {
    const result = await invoke('bot_import_env');
    elements.envState.textContent = result;
    if (result !== 'Import cancelled.') toast(result);
  } catch (error) {
    elements.envState.textContent = 'Could not import the .env file.';
    toast('Could not import .env: ' + error);
  } finally {
    await refreshLogs();
    await refreshStatus();
    setBusy(false);
  }
});

elements.findMediaEngines.addEventListener('click', discoverMediaEngines);
elements.checkMediaEngineUpdates.addEventListener('click', checkMediaEngineUpdates);

elements.saveSettings.addEventListener('click', async () => {
  setBusy(true);
  try {
    const settings = await invoke('bot_save_settings', {
      clientId: elements.clientId.value.trim(),
      guildId: elements.guildId.value.trim(),
      ffmpegPath: elements.ffmpegPath.value.trim(),
      ytdlpPath: elements.ytdlpPath.value.trim()
    });
    elements.clientId.value = settings.client_id || '';
    elements.guildId.value = settings.guild_id || '';
    elements.ffmpegPath.value = settings.ffmpeg_path || '';
    elements.ytdlpPath.value = settings.ytdlp_path || '';
    elements.settingsState.textContent = 'Settings saved on this PC.';
    toast('Desktop settings saved.');
  } catch (error) {
    toast('Could not save desktop settings: ' + error);
  } finally {
    await refreshStatus();
    setBusy(false);
  }
});

elements.deployCommands.addEventListener('click', async () => {
  if (!window.confirm('Register or replace the slash commands for this Discord application?')) return;
  setBusy(true);
  elements.settingsState.textContent = 'Contacting Discord and registering slash commands…';
  try {
    await invoke('bot_save_settings', {
      clientId: elements.clientId.value.trim(),
      guildId: elements.guildId.value.trim(),
      ffmpegPath: elements.ffmpegPath.value.trim(),
      ytdlpPath: elements.ytdlpPath.value.trim()
    });
    const result = await invoke('bot_deploy_commands');
    elements.settingsState.textContent = result;
    toast(result);
    await refreshLogs();
  } catch (error) {
    elements.settingsState.textContent = 'Command deployment failed. Check Runtime Console for details.';
    toast('Could not sync slash commands: ' + error);
    await refreshLogs();
  } finally {
    await refreshStatus();
    setBusy(false);
  }
});

elements.startButton.addEventListener('click', async () => {
  const token = elements.tokenInput.value.trim();
  setBusy(true);
  try {
    if (token) {
      await invoke('bot_save_token', { token });
      elements.tokenInput.value = '';
      updateActionButtons();
    }
    await invoke('bot_start');
    toast('Bot process started. Waiting for Discord connection…');
    await refreshStatus();
    await refreshLogs();
  } catch (error) {
    toast('Could not start bot: ' + error);
  } finally {
    await refreshStatus();
    await refreshLogs();
    setBusy(false);
  }
});

elements.stopButton.addEventListener('click', async () => {
  setBusy(true);
  try {
    await invoke('bot_stop');
    toast('Bot stopped gracefully.');
  } catch (error) {
    toast('Could not stop bot cleanly: ' + error);
  } finally {
    await refreshStatus();
    await refreshLogs();
    setBusy(false);
  }
});

elements.restartButton.addEventListener('click', async () => {
  setBusy(true);
  try {
    await invoke('bot_restart');
    toast('Bot restarted. Waiting for Discord connection…');
  } catch (error) {
    toast('Could not restart bot: ' + error);
  } finally {
    await refreshStatus();
    await refreshLogs();
    setBusy(false);
  }
});

elements.copyLogs.addEventListener('click', copyLogs);
document.getElementById('refresh-logs').addEventListener('click', refreshLogs);

elements.checkAppUpdates.addEventListener('click', () => checkForAppUpdates(true));
elements.autoUpdateChecks.checked = (() => {
  try {
    const saved = localStorage.getItem(APP_UPDATE_AUTO_INSTALL_KEY)
      ?? localStorage.getItem(LEGACY_APP_UPDATE_AUTO_CHECK_KEY);
    return saved !== 'false';
  } catch {
    return true;
  }
})();
elements.autoUpdateChecks.addEventListener('change', () => {
  try {
    localStorage.setItem(APP_UPDATE_AUTO_INSTALL_KEY, elements.autoUpdateChecks.checked ? 'true' : 'false');
  } catch {}
  setAppUpdateStatus(elements.autoUpdateChecks.checked
    ? 'Automatic download and installation are enabled.'
    : 'Automatic updates are disabled. Use Check now to review updates manually.');
  if (elements.autoUpdateChecks.checked) {
    checkForAppUpdates(false);
  }
});
elements.installAppUpdate.addEventListener('click', installAvailableAppUpdate);
elements.closeUpdateDialog.addEventListener('click', () => {
  if (!appUpdateInstallInFlight && elements.updateDialog.open) elements.updateDialog.close();
});

const tauriEvent = window.__TAURI__?.event;
if (tauriEvent?.listen) {
  tauriEvent.listen('app-update-progress', event => {
    const payload = event?.payload || {};
    const percent = Number(payload.percent);
    if (Number.isFinite(percent)) {
      elements.appUpdateProgress.hidden = false;
      elements.appUpdateProgress.value = Math.max(0, Math.min(100, percent));
      elements.updateDialogStatus.textContent = 'Downloading installer… ' + Math.round(percent) + '%';
      elements.installAppUpdate.textContent = 'Downloading…';
    }
  }).catch(error => {
    setAppUpdateStatus('Update progress listener unavailable: ' + String(error).slice(0, 120));
  });
}

if (!invoke) {
  toast('Tauri desktop bridge is unavailable. Launch this UI from the desktop application.');
  elements.startButton.disabled = true;
  elements.stopButton.disabled = true;
  elements.restartButton.disabled = true;
  elements.saveToken.disabled = true;
  elements.removeToken.disabled = true;
  elements.checkAppUpdates.disabled = true;
  elements.autoUpdateChecks.disabled = true;
  elements.findMediaEngines.disabled = true;
  elements.checkMediaEngineUpdates.disabled = true;
  elements.installAppUpdate.disabled = true;
  elements.closeUpdateDialog.disabled = true;
  updatePresenceButtons();
} else {
  updateActionButtons();
  setActiveView('overview');
  refreshStatus();
  refreshLogs();
  refreshDesktopSettings();
  refreshDesktopAppVersion();
  setTimeout(() => { runAutomaticAppUpdateCheck(); }, 3500);
  appUpdateTimer = setInterval(runAutomaticAppUpdateCheck, APP_UPDATE_CHECK_INTERVAL_MS);
  statusTimer = setInterval(refreshStatus, 5000);
  logTimer = setInterval(refreshLogs, 5000);
  notificationsTimer = setInterval(() => {
    if (!document.getElementById('view-notifications').hidden) refreshNotifications();
  }, 15000);
  notificationAgeTimer = setInterval(() => {
    if (!document.getElementById('view-notifications').hidden) updateNotificationLoadState();
    if (!document.getElementById('view-presence').hidden) updatePresenceLoadState();
  }, 1000);
  presenceTimer = setInterval(() => {
    if (!document.getElementById('view-presence').hidden) refreshPresence();
  }, 5000);
}

window.addEventListener('beforeunload', () => {
  clearTimeout(toastTimer);
  clearInterval(statusTimer);
  clearInterval(logTimer);
  clearInterval(notificationsTimer);
  clearInterval(notificationAgeTimer);
  clearInterval(presenceTimer);
  clearInterval(appUpdateTimer);
});