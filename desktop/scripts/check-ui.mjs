import { readFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const [html, js, bridge, botIndex, backupSource, tauriSource, tauriConfigText] = await Promise.all([
  readFile(resolve(root, 'ui/index.html'), 'utf8'),
  readFile(resolve(root, 'ui/main.js'), 'utf8'),
  readFile(resolve(root, 'runtime-template/desktop-control.cjs'), 'utf8'),
  readFile(resolve(root, '../windows/src/index.js'), 'utf8'),
  readFile(resolve(root, '../windows/src/full-backup.js'), 'utf8'),
  readFile(resolve(root, 'src-tauri/src/main.rs'), 'utf8'),
  readFile(resolve(root, 'src-tauri/tauri.conf.json'), 'utf8')
]);
const tauriConfig = JSON.parse(tauriConfigText);

const ids = [...html.matchAll(/\bid=["']([^"']+)["']/g)].map(match => match[1]);
const seen = new Set();
const duplicates = [];
for (const id of ids) {
  if (seen.has(id)) duplicates.push(id);
  seen.add(id);
}

const references = [...js.matchAll(/document\.getElementById\(['"]([^'"]+)['"]\)/g)]
  .map(match => match[1]);
const missing = [...new Set(references.filter(id => !seen.has(id)))];

const presenceIds = [
  'view-presence',
  'presence-engine-state',
  'presence-effective-type',
  'presence-effective-text',
  'presence-source-label',
  'presence-mode-label',
  'presence-runtime-label',
  'presence-auto-label',
  'presence-rotation-badge',
  'presence-rotation-list',
  'presence-manual-form',
  'presence-manual-type',
  'presence-manual-text',
  'presence-manual-count',
  'presence-save-manual',
  'presence-interval',
  'presence-enable-auto',
  'presence-disable-auto',
  'presence-reset',
  'presence-load-state',
  'presence-refresh'
];
const missingPresenceIds = presenceIds.filter(id => !seen.has(id));
const missingCommands = [
  'bot_presence_status',
  'bot_presence_set',
  'bot_presence_auto',
  'bot_presence_reset'
].filter(command => !js.includes(command));
const missingNavigation = !/data-view-target=["']presence["']/.test(html)
  || !/data-view=["']presence["']/.test(html);
const backupIds = [
  'view-backup',
  'backup-engine-status',
  'backup-create-button',
  'backup-create-note',
  'backup-restore-button',
  'backup-history-empty',
  'backup-history-count',
  'backup-history-title',
  'backup-history-detail'
];
const missingBackupIds = backupIds.filter(id => !seen.has(id));
const missingBackupNavigation = !/data-view-target=["']backup["']/.test(html)
  || !/data-view=["']backup["']/.test(html)
  || !/backup:\s*\{[\s\S]*?title:\s*'Backup & Restore'/.test(js);
const backupCreateButton = html.match(/<button\b[^>]*\bid=["']backup-create-button["'][^>]*>/);
const backupRestoreButton = html.match(/<button\b[^>]*\bid=["']backup-restore-button["'][^>]*>/);
const backupCreateWired = Boolean(backupCreateButton && /\bdisabled\b/.test(backupCreateButton[0]))
  && js.includes("elements.backupCreateButton.addEventListener('click'")
  && js.includes("invoke('bot_create_backup')")
  && js.includes('elements.backupCreateButton.disabled = !enabled')
  && js.includes('updateBackupButtons();');
const backupRestoreLocked = Boolean(backupRestoreButton && /\bdisabled\b/.test(backupRestoreButton[0]))
  && js.includes('elements.backupRestoreButton.disabled = true');
const backupBridgeWired = bridge.includes("request.action === 'backup:create'")
  && bridge.includes('BACKUP_API_KEY')
  && botIndex.includes('__KIRIN_DESKTOP_BACKUP_CONTROL__')
  && backupSource.includes('writeFullBackup')
  && backupSource.includes('createFullBackup(options)')
  && tauriSource.includes('fn bot_create_backup')
  && tauriSource.includes('bot_create_backup,');
const missingHandlers = !js.includes("presenceManualForm?.addEventListener('submit'")
  || !js.includes("presenceTimer = setInterval")
  || !js.includes("clearInterval(presenceTimer)");
const versionLabelsWired = html.includes('id="desktop-sidebar-version"')
  && html.includes('id="desktop-header-version"')
  && !html.includes('<span>0.1.6</span>')
  && !html.includes('<strong>0.1.6</strong>')
  && js.includes("invoke('get_desktop_app_version')")
  && js.includes('elements.desktopSidebarVersion.textContent = version')
  && js.includes('elements.desktopHeaderVersion.textContent = version')
  && tauriSource.includes('fn get_desktop_app_version')
  && tauriSource.includes('get_desktop_app_version,');

const updaterWired = html.includes('Automatic app updates')
  && js.includes("invoke('check_app_update')")
  && js.includes("invoke('install_app_update'")
  && js.includes('const automatic = elements.autoUpdateChecks.checked')
  && js.includes('await installAvailableAppUpdate();')
  && tauriSource.includes('latest_published_windows_release')
  && tauriSource.includes('release.prerelease')
  && tauriSource.includes('SHA-256 verification failed')
  && tauriSource.includes('goto restart_existing')
  && tauriConfig.bundle?.windows?.nsis?.installMode === 'currentUser';

const failures = [];
if (duplicates.length) failures.push('Duplicate HTML IDs: ' + [...new Set(duplicates)].join(', '));
if (missing.length) failures.push('JavaScript references missing HTML IDs: ' + missing.join(', '));
if (missingPresenceIds.length) failures.push('Missing Presence UI IDs: ' + missingPresenceIds.join(', '));
if (missingCommands.length) failures.push('Missing Tauri Presence command bindings: ' + missingCommands.join(', '));
if (missingNavigation) failures.push('Presence navigation or full-page view is missing.');
if (missingBackupIds.length) failures.push('Missing Backup UI IDs: ' + missingBackupIds.join(', '));
if (missingBackupNavigation) failures.push('Backup navigation or page metadata is missing.');
if (!backupCreateWired) failures.push('Backup Create must call the live Windows CMD ZIP export and remain disabled until the bot is running.');
if (!backupRestoreLocked) failures.push('Backup Restore must remain disabled until restore validation and rollback exist.');
if (!backupBridgeWired) failures.push('Desktop backup bridge is not connected to the existing Windows full-backup module.');
if (missingHandlers) failures.push('Presence form or polling lifecycle handlers are missing.');
if (!versionLabelsWired) failures.push('Sidebar and header version labels must read the installed Tauri application version instead of a hard-coded number.');
if (!updaterWired) failures.push('Windows app updater must detect published releases, automatically install when enabled, verify the installer and preserve the current-user installation.');

if (failures.length) {
  for (const failure of failures) console.error(failure);
  process.exitCode = 1;
} else {
  console.log(
    'Desktop UI check passed (' + ids.length + ' unique IDs, ' +
    references.length + ' DOM references, Presence, backup export and Windows self-update wiring).'
  );
}
