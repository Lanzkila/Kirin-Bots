'use strict';

const invoke = window.__TAURI__?.core?.invoke;
const elements = {
  pageEyebrow: document.getElementById('page-eyebrow'),
  pageTitle: document.getElementById('page-title'),
  pageSubtitle: document.getElementById('page-subtitle'),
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
  toast: document.getElementById('toast'),
  clientId: document.getElementById('client-id'),
  guildId: document.getElementById('guild-id'),
  ffmpegPath: document.getElementById('ffmpeg-path'),
  ytdlpPath: document.getElementById('ytdlp-path'),
  saveSettings: document.getElementById('save-settings'),
  deployCommands: document.getElementById('deploy-commands'),
  settingsState: document.getElementById('settings-state'),
  importEnv: document.getElementById('import-env'),
  envState: document.getElementById('env-state')
};

const views = Array.from(document.querySelectorAll('[data-view]'));
const navButtons = Array.from(document.querySelectorAll('[data-view-target]'));
const pageDetails = {
  overview: {
    eyebrow: 'KIRIN BOTS / WORKSPACE',
    title: 'Overview',
    subtitle: 'Your bot, its runtime and activity in one place.'
  },
  console: {
    eyebrow: 'KIRIN BOTS / DIAGNOSTICS',
    title: 'Runtime Console',
    subtitle: 'Inspect output from the existing Kirin Bots process.'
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
let statusErrorVisible = false;
let lastStatus = null;

function toast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => elements.toast.classList.remove('visible'), 3400);
}

function setActiveView(viewName) {
  const details = pageDetails[viewName];
  if (!details) return;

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
  elements.pageTitle.textContent = details.title;
  elements.pageSubtitle.textContent = details.subtitle;
}

function setComponentState(element, available, availableText = 'Ready', unavailableText = 'Missing') {
  if (!element) return;
  element.textContent = available ? availableText : unavailableText;
  element.className = available ? 'state-badge' : 'state-badge pending';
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
}

function setBusy(busy) {
  actionBusy = busy;
  updateActionButtons();
}

async function refreshLogs() {
  if (!invoke || logInFlight) return;
  logInFlight = true;
  try {
    const content = await invoke('bot_read_logs');
    const safeContent = content || 'No bot output yet. Start the bot to see logs.';
    elements.consoleOutput.textContent = safeContent;
    elements.logState.textContent = content ? 'Latest output' : 'Waiting for bot output';

    const lines = safeContent.split(/\r?\n/);
    elements.overviewLogPreview.textContent = lines.slice(-4).join('\n');
    elements.consoleOutput.scrollTop = elements.consoleOutput.scrollHeight;
  } catch (error) {
    elements.logState.textContent = String(error);
    elements.overviewLogPreview.textContent = 'Unable to read the latest runtime output.';
  } finally {
    logInFlight = false;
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
  } catch (error) {
    if (!statusErrorVisible) toast('Unable to read desktop status: ' + error);
    statusErrorVisible = true;
  } finally {
    statusInFlight = false;
    updateActionButtons();
  }
}

for (const button of navButtons) {
  button.addEventListener('click', () => setActiveView(button.dataset.viewTarget));
}

document.querySelectorAll('[data-route]').forEach(link => {
  link.addEventListener('click', event => {
    event.preventDefault();
    setActiveView(link.dataset.route);
  });
});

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

document.getElementById('refresh-logs').addEventListener('click', refreshLogs);

if (!invoke) {
  toast('Tauri desktop bridge is unavailable. Launch this UI from the desktop application.');
  elements.startButton.disabled = true;
  elements.stopButton.disabled = true;
  elements.restartButton.disabled = true;
  elements.saveToken.disabled = true;
  elements.removeToken.disabled = true;
} else {
  updateActionButtons();
  setActiveView('overview');
  refreshStatus();
  refreshLogs();
  refreshDesktopSettings();
  statusTimer = setInterval(refreshStatus, 5000);
  logTimer = setInterval(refreshLogs, 5000);
}

window.addEventListener('beforeunload', () => {
  clearTimeout(toastTimer);
  clearInterval(statusTimer);
  clearInterval(logTimer);
});