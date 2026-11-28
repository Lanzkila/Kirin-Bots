'use strict';

const invoke = window.__TAURI__?.core?.invoke;
const elements = {
  statusTitle: document.getElementById('status-title'),
  statusDescription: document.getElementById('status-description'),
  pidLabel: document.getElementById('pid-label'),
  runtimeLabel: document.getElementById('runtime-label'),
  runtimeChip: document.getElementById('runtime-chip'),
  startButton: document.getElementById('start-button'),
  stopButton: document.getElementById('stop-button'),
  restartButton: document.getElementById('restart-button'),
  tokenInput: document.getElementById('token-input'),
  tokenState: document.getElementById('token-state'),
  saveToken: document.getElementById('save-token'),
  removeToken: document.getElementById('remove-token'),
  toggleToken: document.getElementById('toggle-token'),
  nodeState: document.getElementById('node-state'),
  consoleOutput: document.getElementById('console-output'),
  logState: document.getElementById('log-state'),
  refreshLogs: document.getElementById('refresh-logs'),
  toast: document.getElementById('toast')
};

let toastTimer;

function toast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => elements.toast.classList.remove('visible'), 3400);
}

function setBusy(busy) {
  elements.startButton.disabled = busy || elements.stopButton.dataset.running === 'true';
  elements.stopButton.disabled = busy || elements.stopButton.dataset.running !== 'true';
  elements.restartButton.disabled = busy || elements.stopButton.dataset.running !== 'true';
  elements.saveToken.disabled = busy;
  elements.removeToken.disabled = busy || elements.removeToken.dataset.saved !== 'true';
}

async function refreshLogs() {
  if (!invoke) return;
  try {
    const content = await invoke('bot_read_logs');
    elements.consoleOutput.textContent = content || 'No bot output yet. Start the bot to see logs.';
    elements.logState.textContent = content ? 'Latest output' : 'Waiting for bot output';
    elements.consoleOutput.scrollTop = elements.consoleOutput.scrollHeight;
  } catch (error) {
    elements.logState.textContent = String(error);
  }
}

async function refreshStatus() {
  if (!invoke) return;
  try {
    const status = await invoke('bot_status');
    const running = Boolean(status.running);
    elements.statusTitle.textContent = running ? 'Bot is running' : 'Not running';
    elements.statusDescription.textContent = running
      ? 'Kirin-Bots is running in the background. You can minimize this window.'
      : status.token_saved
        ? 'Token saved. Start the bot when you are ready.'
        : 'Save your Discord bot token, then start Kirin-Bots.';
    elements.pidLabel.textContent = status.pid ? `Process: ${status.pid}` : 'Process: —';
    elements.runtimeLabel.textContent = status.runtime_ready ? 'Runtime: ready' : 'Runtime: not prepared';
    elements.runtimeChip.textContent = status.runtime_ready ? 'Runtime ready' : 'Runtime missing';
    elements.runtimeChip.className = status.runtime_ready ? 'chip success' : 'chip muted';
    elements.nodeState.textContent = status.runtime_ready ? 'Ready' : 'Missing';
    elements.nodeState.className = status.runtime_ready ? 'state-badge' : 'state-badge pending';
    elements.tokenState.textContent = status.token_saved
      ? 'Token saved securely in Windows Credential Manager.'
      : 'No token saved yet.';
    elements.removeToken.dataset.saved = status.token_saved ? 'true' : 'false';
    elements.removeToken.disabled = !status.token_saved;
    elements.stopButton.dataset.running = running ? 'true' : 'false';
    elements.startButton.disabled = running;
    elements.stopButton.disabled = !running;
    elements.restartButton.disabled = !running;
  } catch (error) {
    toast(String(error));
  }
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
    toast('Token saved in Windows Credential Manager.');
    await refreshStatus();
  } catch (error) {
    toast(`Could not save token: ${error}`);
  } finally {
    setBusy(false);
    await refreshStatus();
  }
});

elements.removeToken.addEventListener('click', async () => {
  setBusy(true);
  try {
    await invoke('bot_clear_token');
    toast('Saved token removed.');
    await refreshStatus();
  } catch (error) {
    toast(`Could not remove token: ${error}`);
  } finally {
    setBusy(false);
    await refreshStatus();
  }
});

elements.startButton.addEventListener('click', async () => {
  const token = elements.tokenInput.value.trim();
  setBusy(true);
  try {
    if (token) {
      await invoke('bot_save_token', { token });
      elements.tokenInput.value = '';
    }
    await invoke('bot_start');
    toast('Bot process started. Waiting for Discord connection…');
    await refreshStatus();
    await refreshLogs();
  } catch (error) {
    toast(`Could not start bot: ${error}`);
  } finally {
    setBusy(false);
    await refreshStatus();
  }
});

elements.stopButton.addEventListener('click', async () => {
  setBusy(true);
  try {
    await invoke('bot_stop');
    toast('Bot stopped gracefully.');
  } catch (error) {
    toast(`Could not stop bot cleanly: ${error}`);
  } finally {
    setBusy(false);
    await refreshStatus();
    await refreshLogs();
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
    setBusy(false);
    await refreshStatus();
    await refreshLogs();
  }
});

elements.refreshLogs.addEventListener('click', refreshLogs);

if (!invoke) {
  toast('Tauri desktop bridge is unavailable. Launch this UI from the desktop application.');
} else {
  refreshStatus();
  refreshLogs();
  setInterval(refreshStatus, 1800);
  setInterval(refreshLogs, 2200);
}
