import { readFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const [html, js, bridge, botIndex, botMusic, botPlaylist, botPresence, playlistTest, presenceTest, runtimeScript, backupSource, tauriSource, tauriConfigText, desktopPackageText, cargoSource, style, desktopIconPng, desktopBrandPng, canonicalBrandPng, androidBrandPng, androidLauncherPng, androidMonochromePng, androidLogoXml, androidForegroundXml, androidMonochromeXml, androidNotificationXml, androidScreen, windowsWorkflow, releaseWorkflow] = await Promise.all([
  readFile(resolve(root, 'ui/index.html'), 'utf8'),
  readFile(resolve(root, 'ui/main.js'), 'utf8'),
  readFile(resolve(root, 'runtime-template/desktop-control.cjs'), 'utf8'),
  readFile(resolve(root, '../window-nodejs/src/index.js'), 'utf8'),
  readFile(resolve(root, '../window-nodejs/src/music.js'), 'utf8'),
  readFile(resolve(root, '../window-nodejs/src/music-playlist.js'), 'utf8'),
  readFile(resolve(root, '../window-nodejs/src/presence.js'), 'utf8'),
  readFile(resolve(root, '../window-nodejs/test/music-playlist.test.js'), 'utf8'),
  readFile(resolve(root, '../window-nodejs/test/presence.test.js'), 'utf8'),
  readFile(resolve(root, 'scripts/prepare-runtime.mjs'), 'utf8'),
  readFile(resolve(root, '../window-nodejs/src/kirin-backup.js'), 'utf8'),
  readFile(resolve(root, 'src-tauri/src/main.rs'), 'utf8'),
  readFile(resolve(root, 'src-tauri/tauri.conf.json'), 'utf8'),
  readFile(resolve(root, 'package.json'), 'utf8'),
  readFile(resolve(root, 'src-tauri/Cargo.toml'), 'utf8'),
  readFile(resolve(root, 'ui/style.css'), 'utf8'),
  readFile(resolve(root, 'ui/assets/kirinbots-icon.png')),
  readFile(resolve(root, 'ui/assets/kirinbots-brand.png')),
  readFile(resolve(root, '../branding/kirinbots-brand.png')),
  readFile(resolve(root, '../android/app/src/main/res/drawable-nodpi/kirinbots_brand.png')),
  readFile(resolve(root, '../android/app/src/main/res/drawable-nodpi/kirinbots_launcher.png')),
  readFile(resolve(root, '../android/app/src/main/res/drawable-nodpi/kirinbots_monochrome.png')),
  readFile(resolve(root, '../android/app/src/main/res/drawable/kirinbots_logo.xml'), 'utf8'),
  readFile(resolve(root, '../android/app/src/main/res/drawable/kirinbots_logo_foreground.xml'), 'utf8'),
  readFile(resolve(root, '../android/app/src/main/res/drawable/kirinbots_monochrome.xml'), 'utf8'),
  readFile(resolve(root, '../android/app/src/main/res/drawable/kirinbots_notification.xml'), 'utf8'),
  readFile(resolve(root, '../android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt'), 'utf8'),
  readFile(resolve(root, '../.github/workflows/windows-desktop.yml'), 'utf8'),
  readFile(resolve(root, '../.github/workflows/release.yml'), 'utf8')
]);
const tauriConfig = JSON.parse(tauriConfigText);
const desktopPackage = JSON.parse(desktopPackageText);
const cargoVersion = cargoSource.match(/^version\s*=\s*"([^"]+)"/m)?.[1] || '';
const versionPattern = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const desktopVersionsSynced = versionPattern.test(desktopPackage.version)
  && desktopPackage.version === tauriConfig.version
  && tauriConfig.version === cargoVersion;
const windowsIconConfigured = Array.isArray(tauriConfig.bundle?.icon)
  && tauriConfig.bundle.icon.includes('icons/icon.ico');
const iconGenerationCommand = 'tauri icon ui/assets/kirinbots-icon.png --output src-tauri/icons';
const iconGenerationWired = windowsWorkflow.includes(iconGenerationCommand)
  && releaseWorkflow.includes(iconGenerationCommand);
const isTransparentSquarePng = (buffer) => Buffer.isBuffer(buffer)
  && buffer.length > 64
  && buffer.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))
  && buffer.readUInt32BE(16) === 256
  && buffer.readUInt32BE(20) === 256
  && (buffer.includes(Buffer.from('tRNS')) || buffer[25] === 4 || buffer[25] === 6);
const sharedMascotBranding = isTransparentSquarePng(desktopIconPng)
  && isTransparentSquarePng(desktopBrandPng)
  && isTransparentSquarePng(canonicalBrandPng)
  && isTransparentSquarePng(androidBrandPng)
  && isTransparentSquarePng(androidLauncherPng)
  && isTransparentSquarePng(androidMonochromePng)
  && desktopIconPng.equals(canonicalBrandPng)
  && desktopBrandPng.equals(canonicalBrandPng)
  && androidBrandPng.equals(canonicalBrandPng)
  && html.includes('<link rel="icon" type="image/png" href="assets/kirinbots-icon.png">')
  && html.includes('<img src="assets/kirinbots-icon.png" alt="">')
  && html.includes('<img class="hero-mark" src="assets/kirinbots-brand.png" alt="" aria-hidden="true">')
  && style.includes('.brand-mark img')
  && style.includes('object-fit: contain;')
  && style.includes('.hero-mark')
  && androidLogoXml.includes('@drawable/kirinbots_brand')
  && androidForegroundXml.includes('@drawable/kirinbots_launcher')
  && androidMonochromeXml.includes('@drawable/kirinbots_monochrome')
  && androidNotificationXml.includes('@drawable/kirinbots_monochrome')
  && androidScreen.includes('R.drawable.kirinbots_brand');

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
  'presence-type-dropdown',
  'presence-type-trigger',
  'presence-type-value',
  'presence-type-menu',
  'presence-type-playing',
  'presence-type-listening',
  'presence-type-watching',
  'presence-type-competing',
  'presence-manual-type-label',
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
const mediaEngineIds = [
  'ffmpeg-engine-status',
  'ffmpeg-engine-installed',
  'ffmpeg-engine-latest',
  'ffmpeg-engine-path',
  'ytdlp-engine-status',
  'ytdlp-engine-installed',
  'ytdlp-engine-latest',
  'ytdlp-engine-path',
  'find-media-engines',
  'check-media-engine-updates',
  'engine-update-note'
];
const missingMediaEngineIds = mediaEngineIds.filter(id => !seen.has(id));
const mediaEngineWired = js.includes("invoke('bot_discover_media_engines')")
  && js.includes("invoke('bot_check_media_engine_updates'")
  && tauriSource.includes('fn bot_discover_media_engines')
  && tauriSource.includes('fn bot_check_media_engine_updates')
  && tauriSource.includes('latest_ytdlp_stable_version')
  && tauriSource.includes('latest_ffmpeg_stable_version')
  && html.includes('Find on D:');

const backupIds = [
  'view-backup',
  'backup-engine-status',
  'backup-create-button',
  'backup-create-note',
  'backup-restore-button',
  'backup-restore-preview',
  'backup-preview-title',
  'backup-preview-meta',
  'backup-preview-stores',
  'backup-preview-skipped',
  'backup-confirm-restore-button',
  'backup-cancel-restore-button',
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
  && js.includes('elements.backupCreateButton.disabled = !canCreate')
  && js.includes('updateBackupButtons();');
const backupRestoreWired = Boolean(backupRestoreButton && /\bdisabled\b/.test(backupRestoreButton[0]))
  && js.includes("elements.backupRestoreButton.addEventListener('click'")
  && js.includes("invoke('bot_inspect_backup')")
  && js.includes("elements.backupConfirmRestoreButton.addEventListener('click'")
  && js.includes("invoke('bot_restore_backup'")
  && js.includes('expectedSha256: pendingBackupRestore.fingerprint')
  && js.includes('elements.backupRestoreButton.disabled = !canRestore')
  && js.includes('elements.backupConfirmRestoreButton.disabled = running || busy || !pendingBackupRestore');
const backupBridgeWired = bridge.includes("request.action === 'backup:create'")
  && bridge.includes('BACKUP_API_KEY')
  && bridge.includes('KirinBackup module is not connected')
  && botIndex.includes('__KIRIN_DESKTOP_BACKUP_CONTROL__')
  && botIndex.includes('kirinBackup.writeBackup(targetPath)')
  && backupSource.includes('createKirinBackup')
  && backupSource.includes('writeBackup')
  && tauriSource.includes('fn bot_create_backup')
  && tauriSource.includes('bot_create_backup,')
  && tauriSource.includes('fn bot_inspect_backup')
  && tauriSource.includes('fn bot_restore_backup')
  && tauriSource.includes('bot_inspect_backup,')
  && tauriSource.includes('bot_restore_backup,')
  && tauriSource.includes('replace_directory(&source.join("backup"), &destination.join("backup"))');
const missingHandlers = !js.includes("presenceManualForm?.addEventListener('submit'")
  || !js.includes("presenceTimer = setInterval")
  || !js.includes("clearInterval(presenceTimer)");
const sharedBotRuntime = runtimeScript.includes("await cp(join(nodejsDir, 'src'), join(botRuntimeDir, 'src'), { recursive: true });")
  && runtimeScript.includes("await cp(join(nodejsDir, 'package.json'), join(botRuntimeDir, 'package.json'));");
const playlistRuntimeWired = sharedBotRuntime
  && botMusic.includes("require('./music-playlist')")
  && botMusic.includes('--flat-playlist')
  && botMusic.includes('--yes-playlist')
  && botPlaylist.includes('function isPlaylistUrl')
  && botPlaylist.includes('function playlistTracksFromMetadata')
  && playlistTest.includes('preserves playlist order and intentional duplicate entries')
  && windowsWorkflow.includes('run: npm test');
const chatPresenceRuntimeWired = sharedBotRuntime
  && botIndex.includes('GatewayIntentBits.GuildMessageTyping')
  && botIndex.includes('client.on(Events.TypingStart')
  && botIndex.includes('client.on(Events.MessageCreate')
  && botIndex.includes("notifyChatActivity('music_request'")
  && botPresence.includes('function notifyChatActivity')
  && botPresence.includes('CHAT_ACTIVITY_DURATION_MS')
  && presenceTest.includes('Auto Presence reflects Discord typing, chat messages and song requests');
const desktopChatPresenceUiWired = js.includes("chat: 'CHAT ACTIVITY'")
  && js.includes("typing: 'Discord typing'")
  && js.includes("message: 'Discord message'")
  && js.includes("music_request: 'Music request'")
  && html.includes('/p, /play and Music Player requests');
const notificationsHeaderWired = !html.includes('SOCIAL INBOX')
  && !js.includes('KIRIN BOTS / SOCIAL INBOX')
  && /notifications:\s*\{\s*eyebrow:\s*'',\s*title:\s*'Notifications',\s*subtitle:\s*'One timeline for YouTube, Twitch, GitHub and Telegram\.'\s*\}/.test(js)
  && /notification-page-heading[\s\S]*?<h2>Notifications<\/h2>[\s\S]*?One timeline for YouTube, Twitch, GitHub and Telegram updates received by this bot\./.test(html);
const notificationRefreshPositioned = (() => {
  const sectionStart = html.indexOf('<section class="view" id="view-notifications"');
  const toolbarStart = html.indexOf('<div class="notification-toolbar">', sectionStart);
  const listStart = html.indexOf('<div class="notification-list"', toolbarStart);
  if (sectionStart < 0 || toolbarStart < 0 || listStart < 0) return false;

  const pageHeading = html.slice(sectionStart, toolbarStart);
  const toolbar = html.slice(toolbarStart, listStart);
  return !pageHeading.includes('id="refresh-notifications"')
    && /<div class="notification-toolbar-status">[\s\S]*?id="notification-load-state"[\s\S]*?id="refresh-notifications"/.test(toolbar);
})();
const notificationRelativeTimeWired = html.includes('<script src="notification-time.js"></script>')
  && js.includes('notificationTime.formatRelativeTime(notificationLastRefreshedAt)')
  && js.includes('Dikemas Kini : ')
  && js.includes('notificationAgeTimer = setInterval')
  && js.includes('clearInterval(notificationAgeTimer)');
const presenceRelativeTimeWired = html.includes('<script src="notification-time.js"></script>')
  && js.includes('function updatePresenceLoadState()')
  && js.includes('notificationTime.formatRelativeTime(presenceLastUpdatedAt)')
  && js.includes("setPresenceLoadState('Live Presence loaded')")
  && js.includes("setPresenceLoadState('Saved and applied')")
  && js.includes("if (!document.getElementById('view-presence').hidden) updatePresenceLoadState();")
  && !js.includes("new Date().toLocaleTimeString()")
  && desktopPackage.scripts.check.includes('test/notification-time.test.cjs');
const presenceHeaderRefreshWired = (() => {
  const topbarStart = html.indexOf('<div class="topbar-status-actions">');
  const presenceStart = html.indexOf('<section class="view" id="view-presence"');
  const refreshPositions = [...html.matchAll(/id="presence-refresh"/g)].map(match => match.index);
  return !html.includes('DISCORD PROFILE')
    && !js.includes('KIRIN BOTS / DISCORD PROFILE')
    && /presence:\s*\{\s*eyebrow:\s*'',\s*title:\s*'Presence'/.test(js)
    && refreshPositions.length === 1
    && topbarStart >= 0
    && refreshPositions[0] > topbarStart
    && refreshPositions[0] < html.indexOf('</div>', topbarStart)
    && /<span class="bot-status-chip" id="bot-status-chip">[\s\S]*?<button class="button quiet-button topbar-presence-refresh" id="presence-refresh" type="button" hidden>/.test(html)
    && !html.slice(presenceStart, html.indexOf('</section>', presenceStart)).includes('id="presence-refresh"')
    && js.includes("elements.presenceRefresh.hidden = viewName !== 'presence'")
    && js.includes("elements.presenceRefresh.addEventListener('click', () => refreshPresence(true))");
})();
const runtimeConsoleHeaderWired = /console:\s*\{\s*eyebrow:\s*'DIAGNOSTICS',\s*title:\s*'Runtime console',\s*subtitle:\s*'Live output from the existing Kirin Bots process\.'\s*\}/.test(js);
const consoleControlsPositioned = (() => {
  const sectionStart = html.indexOf('<section class="view" id="view-console"');
  const consoleHeadingStart = html.indexOf('<div class="console-heading">', sectionStart);
  const consoleOutputStart = html.indexOf('<pre id="console-output"', consoleHeadingStart);
  if (sectionStart < 0 || consoleHeadingStart < 0 || consoleOutputStart < 0) return false;

  const pageHeader = html.slice(sectionStart, consoleHeadingStart);
  const outputHeading = html.slice(consoleHeadingStart, consoleOutputStart);
  return !pageHeader.includes('id="copy-logs"')
    && !pageHeader.includes('id="refresh-logs"')
    && /<div class="console-heading-main">[\s\S]*?<h3>Process output<\/h3>[\s\S]*?<div class="console-actions">[\s\S]*?id="copy-logs"[\s\S]*?id="refresh-logs"/.test(outputHeading);
})();
const versionLabelsWired = !html.includes('id="desktop-sidebar-version"')
  && !html.includes('DESKTOP EDITION')
  && html.includes('id="desktop-header-version"')
  && !js.includes('desktopSidebarVersion')
  && js.includes("invoke('get_desktop_app_version')")
  && js.includes('elements.desktopHeaderVersion.textContent = version')
  && js.includes("elements.desktopHeaderVersion.textContent = 'Unknown'")
  && tauriSource.includes('fn get_desktop_app_version')
  && tauriSource.includes('get_desktop_app_version,');
const presenceActivityTypeDropdownWired = (() => {
  const nativeSelectStart = html.indexOf('<select id="presence-manual-type"');
  const nativeSelectEnd = html.indexOf('</select>', nativeSelectStart);
  const nativeSelect = nativeSelectStart >= 0 && nativeSelectEnd >= 0
    ? html.slice(nativeSelectStart, nativeSelectEnd + '</select>'.length)
    : '';
  const triggerStart = html.indexOf('<button class="presence-select-trigger" id="presence-type-trigger"');
  const triggerEnd = html.indexOf('</button>', triggerStart);
  const trigger = triggerStart >= 0 && triggerEnd >= 0
    ? html.slice(triggerStart, triggerEnd + '</button>'.length)
    : '';
  const menuStart = html.indexOf('<div class="presence-select-menu" id="presence-type-menu"');
  const menuHasListbox = menuStart >= 0
    && html.slice(menuStart, menuStart + 180).includes('role="listbox"');
  const optionValues = [...html.matchAll(/role="option" data-value="([^"]+)"/g)].map(match => match[1]);
  return /name="activityType"/.test(nativeSelect)
    && /aria-hidden="true"/.test(nativeSelect)
    && /aria-haspopup="listbox"/.test(trigger)
    && /aria-controls="presence-type-menu"/.test(trigger)
    && menuHasListbox
    && ['playing', 'listening', 'watching', 'competing'].every(value => optionValues.includes(value))
    && js.includes('function syncPresenceActivityTypeMenu()')
    && js.includes('function setPresenceTypeMenuOpen(')
    && js.includes('function focusPresenceTypeOption(')
    && js.includes('function selectPresenceActivityType(')
    && js.includes("elements.presenceTypeMenu.addEventListener('keydown'")
    && js.includes("elements.presenceTypeTrigger.addEventListener('keydown'")
    && js.includes("document.addEventListener('pointerdown'")
    && js.includes("elements.presenceManualType.dispatchEvent(new Event('change', { bubbles: true }))")
    && js.includes('elements.presenceTypeTrigger.disabled = disabled')
    && cssArrowHasSpacing(style);
})();
function cssArrowHasSpacing(value) {
  return /\.presence-select-trigger\s*\{[^}]*padding:\s*0 15px 0 12px;/.test(value)
    && /\.presence-select-chevron\s*\{[^}]*width:\s*16px;[^}]*flex:\s*0 0 16px;/.test(value)
    && /\.presence-select-menu\s*\{[^}]*top:\s*calc\(100% \+ 8px\);/.test(value)
    && /\.presence-select-option\s*\{[^}]*min-height:\s*51px;/.test(value);
}

const presenceIntervalSpinnerHidden = html.includes('id="presence-interval" type="number"')
  && html.includes('<span>seconds</span>')
  && /\.presence-interval-input input\[type="number"\]\s*\{[^}]*-moz-appearance:\s*textfield;[^}]*appearance:\s*textfield;/.test(style)
  && /\.presence-interval-input input\[type="number"\]::-webkit-inner-spin-button,[\s\S]*?::-webkit-outer-spin-button\s*\{[^}]*-webkit-appearance:\s*none;[^}]*margin:\s*0;/.test(style);

const presencePanelsEqualSizing = (() => {
  const grid = style.match(/\.presence-layout\s*\{([^}]*)\}/)?.[1] || '';
  const preview = style.match(/\.presence-preview-panel\s*\{([^}]*)\}/)?.[1] || '';
  const previewCard = style.match(/\.presence-preview-card\s*\{([^}]*)\}/)?.[1] || '';
  const responsive = style.match(/@media\s*\(max-width:\s*980px\)\s*\{([\s\S]*?)\n\}/)?.[1] || '';
  return /grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(grid)
    && /align-items:\s*stretch/.test(grid)
    && /display:\s*flex/.test(preview)
    && /flex-direction:\s*column/.test(preview)
    && /flex:\s*1 0 300px/.test(previewCard)
    && style.includes('min-height: 300px;')
    && /grid-template-columns:\s*minmax\(0,\s*1fr\)/.test(responsive)
    && /flex:\s*0 0 auto;\s*min-height:\s*300px/.test(responsive);
})();

const presencePreviewTrackLayoutWired = (() => {
  const cardStart = html.indexOf('<div class="presence-preview-card" id="presence-preview-card">');
  const detailsStart = html.indexOf('<div class="presence-live-details">', cardStart);
  if (cardStart < 0 || detailsStart < 0) return false;
  const card = html.slice(cardStart, detailsStart);
  const requiredIds = [
    'presence-preview-artwork',
    'presence-effective-type',
    'presence-effective-text',
    'presence-source-label',
    'presence-preview-track-meta',
    'presence-track-artist-row',
    'presence-track-artist',
    'presence-track-album-row',
    'presence-track-album',
    'presence-preview-playback',
    'presence-track-progress',
    'presence-track-source',
    'presence-track-time'
  ];
  return requiredIds.every(id => card.includes('id="' + id + '"'))
    && /presence-preview-artwork[^>]*hidden/.test(card)
    && /presence-preview-track-meta[^>]*hidden/.test(card)
    && /presence-preview-playback[^>]*hidden/.test(card)
    && card.indexOf('presence-preview-topline') < card.indexOf('presence-preview-main')
    && card.indexOf('presence-preview-main') < card.indexOf('presence-preview-bottom')
    && /\.presence-preview-artwork\s*\{[^}]*position:\s*absolute;[^}]*inset:\s*0;[^}]*object-fit:\s*cover;[^}]*opacity:\s*\.68;/.test(style)
    && /\.presence-preview-overlay\s*\{[^}]*position:\s*absolute;[^}]*inset:\s*0;[^}]*rgba\(10,15,29,\.54\)/.test(style)
    && !/\.presence-preview-overlay\s*\{[^}]*rgba\(10,15,29,\.9[0-9]?\)/.test(style)
    && /\.presence-preview-content\s*\{[^}]*position:\s*relative;[^}]*z-index:\s*1;[^}]*min-width:\s*0;/.test(style)
    && /\.presence-preview-main\s*\{[^}]*grid-template-columns:\s*48px minmax\(0, 1fr\);/.test(style)
    && /\.presence-effective-text\s*\{[\s\S]*?-webkit-line-clamp:\s*2;/.test(style)
    && /\.presence-preview-track-meta\s*\{[^}]*grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\);/.test(style)
    && /\.presence-preview-progress\s*\{[^}]*overflow:\s*hidden;/.test(style)
    && style.includes('.presence-preview-card [hidden] { display: none !important; }');
})();

const desktopSettingsParityWired = [
'data-settings-open="general"','data-settings-open="language"','data-settings-open="theme"','data-settings-open="notifications"','data-settings-open="media"','data-settings-open="storage"','data-settings-open="network"','data-settings-open="performance"','data-settings-open="tokens"','data-settings-open="privacy"','data-settings-open="advanced"','data-settings-open="about"',
'data-settings-page="general"','data-settings-page="language"','data-settings-page="theme"','data-settings-page="notifications"','data-settings-page="media"','data-settings-page="storage"','data-settings-page="network"','data-settings-page="performance"','data-settings-page="tokens"','data-settings-page="privacy"','data-settings-page="advanced"','data-settings-page="about"',
'data-preference-group="general"','data-preference-group="language"','data-preference-group="theme"','data-preference-group="notifications"','data-preference-group="network"','data-preference-group="performance"','data-preference-group="privacy"','data-preference-group="advanced"'
].every(marker=>html.includes(marker))
&&html.includes('<script src="settings-preferences.js"></script>')
&&html.includes('id="reset-settings-preferences"')&&html.includes('id="save-settings"')&&html.includes('id="deploy-commands"')
&&js.includes('function openSettingsPage(pageKey)')&&js.includes('function showSettingsLanding()')&&js.includes('settingsPreferences.renderGroup')&&js.includes('settingsPreferenceStore.reset()')
&&js.includes("systemTheme?.addEventListener?.('change'")&&js.includes("elements.deployCommands.hidden=pageKey!=='general'")
&&desktopPackage.scripts.check.includes('test/settings-preferences.test.cjs')
&&style.includes('.settings-category-grid')&&style.includes('.settings-pref-row')&&style.includes(':root[data-theme="light"]')&&style.includes('.settings-theme-options')
&&!html.slice(html.indexOf('<section class="view" id="view-settings"'),html.indexOf('<footer class="app-footer"')).includes('data-settings-open="backup"');
const settingsCardsStretch = /\.settings-grid\s*\{[^}]*align-items:\s*stretch;/.test(style)
  && /\.credential-panel, \.data-panel\s*\{[^}]*min-height:\s*270px;/.test(style);
const backupEngineBadgeSpacing = /\.backup-engine-status\s*\{[^}]*min-height:\s*24px;[^}]*padding:\s*0 10px;/.test(style)
  && html.includes('id="backup-engine-status"')
  && js.includes("'KIRINBACKUP ENGINE READY'");

const yearAwareFooterWired = html.includes('<footer class="app-footer" aria-label="Application copyright">')
  && html.includes('© Lanzkila')
  && html.includes('<time id="footer-year"></time>')
  && !/<time id="footer-year">\\s*20\\d{2}/.test(html)
  && js.includes("footerYear: document.getElementById('footer-year')")
  && js.includes('const currentYear = new Date().getFullYear()')
  && js.includes('elements.footerYear.textContent = String(currentYear)')
  && js.includes('elements.footerYear.dateTime = String(currentYear)')
  && style.includes('min-height: 100vh;')
  && style.includes('flex: 1; display: flex; flex-direction: column;')
  && style.includes('margin-top: auto;')
  && style.includes('justify-content: center;')
  && style.includes('text-align: center;');

const updaterWired = html.includes('Automatic app updates')
  && js.includes("invoke('check_app_update')")
  && js.includes("invoke('install_app_update'")
  && html.includes('<script src="app-update-policy.js"></script>')
  && js.includes('appUpdatePolicy.shouldInstallAutomatically(manual, elements.autoUpdateChecks.checked)')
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
if (missingMediaEngineIds.length) failures.push('Missing media engine UI IDs: ' + missingMediaEngineIds.join(', '));
if (!mediaEngineWired) failures.push('Desktop media-engine discovery and Stable update comparison are not fully wired.');
if (missingBackupIds.length) failures.push('Missing Backup UI IDs: ' + missingBackupIds.join(', '));
if (missingBackupNavigation) failures.push('Backup navigation or page metadata is missing.');
if (!backupCreateWired) failures.push('Backup Create must call the shared KBU CLI and remain disabled while the bot is running.');
if (!backupRestoreWired) failures.push('Backup Restore must preview and validate the selected .kbu before requiring explicit confirmation; only a stopped bot may restore.');
if (!backupBridgeWired) failures.push('Desktop KBU export bridge and shared NodeJS adapter are not connected.');
if (missingHandlers) failures.push('Presence form or polling lifecycle handlers are missing.');
if (!sharedBotRuntime) failures.push('Desktop must package the shared Windows bot source and package metadata without creating a second bot runtime.');
if (!playlistRuntimeWired) failures.push('YouTube / YouTube Music playlist support or its regression test is missing from the Desktop-bundled bot runtime.');
if (!chatPresenceRuntimeWired) failures.push('Discord chat and music-request Presence events or their regression tests are missing from the Desktop-bundled bot runtime.');
if (!desktopChatPresenceUiWired) failures.push('Desktop Presence preview must label typing, chat messages and music-request activity.');
if (!notificationsHeaderWired) failures.push('Notifications must remove SOCIAL INBOX while retaining its title and description.');
if (!notificationRefreshPositioned) failures.push('Notifications Refresh must sit beside the recent-event count and last-updated status.');
if (!notificationRelativeTimeWired) failures.push('Notifications must use the live seconds-to-years relative-time formatter.');
if (!presenceRelativeTimeWired) failures.push('Presence load and save states must use the shared live relative-time formatter and its regression tests.');
if (!presenceHeaderRefreshWired) failures.push('Presence must remove DISCORD PROFILE and show its working Refresh control beside the global bot status chip only while the Presence tab is active.');
if (!runtimeConsoleHeaderWired) failures.push('Runtime Console must use the DIAGNOSTICS / Runtime console header and live output subtitle.');
if (!consoleControlsPositioned) failures.push('Copy logs and Refresh logs must be beside Process output inside the console panel, not in the page header.');
if (!versionLabelsWired) failures.push('Only the header Desktop version chip must read the installed Tauri application version; the Local runtime sidebar must not show an edition/version footer.');
if (!yearAwareFooterWired) failures.push('Desktop must show a centered Lanzkila copyright footer with the current year and keep it at the bottom of the workspace.');
if (!presenceActivityTypeDropdownWired) failures.push('Presence Activity type must use the accessible themed custom listbox, preserve the native form value, support keyboard/outside close, and keep the chevron spaced from the edge.');
if (!presenceIntervalSpinnerHidden) failures.push('Automatic rotation interval input must hide native number spinners while preserving the seconds label.');
if (!presencePanelsEqualSizing) failures.push('Presence LIVE PREVIEW and MANUAL MODE panels must use equal 50/50 columns and stretch to the same height, with a single-column responsive layout.');
if (!presencePreviewTrackLayoutWired) failures.push('Presence preview must reserve separate, non-overlapping slots for artwork, activity text, artist/album metadata and playback progress; optional media fields must stay hidden until real metadata is available.');
if (!settingsCardsStretch) failures.push('Settings Bot token and Desktop data panels must stretch to the same row height.');
if (!desktopSettingsParityWired) failures.push('Desktop Settings must expose the Android-aligned category pages, locally persisted preferences, theme controls and tested navigation without adding Backup & Restore to the settings landing page.');
if (!backupEngineBadgeSpacing) failures.push('KirinBackup engine status badge must keep its Ready label and have the requested spacing.');
if (!updaterWired) failures.push('Windows app updater must detect published releases, automatically install when enabled, verify the installer and preserve the current-user installation.');
if (!desktopVersionsSynced) failures.push('Desktop package.json, Tauri and Cargo versions must be valid and identical.');
if (!windowsIconConfigured) failures.push('Tauri must bundle icons/icon.ico for Windows executables and shortcuts.');
if (!iconGenerationWired) failures.push('Windows CI and release workflow must generate icons from the shared Android logo before building.');
if (!sharedMascotBranding) failures.push('Desktop and Android must use the same transparent Kirin Bots mascot PNG, with valid Android launcher and monochrome variants.');

if (failures.length) {
  for (const failure of failures) console.error(failure);
  process.exitCode = 1;
} else {
  console.log(
    'Desktop UI check passed (' + ids.length + ' unique IDs, ' +
    references.length + ' DOM references, playlist runtime packaging, chat-aware Presence, universal backup preview/restore, version sync, shared transparent mascot branding, year-aware copyright footer and Windows self-update wiring).' 
  );
}
/\.settings-grid\s*\{[^}]*align-items:\s*stretch;/.test(style)
  && /\.credential-panel, \.data-panel\s*\{[^}]*min-height:\s*270px;/.test(style);
const backupEngineBadgeSpacing = /\.backup-engine-status\s*\{[^}]*min-height:\s*24px;[^}]*padding:\s*0 10px;/.test(style)
  && html.includes('id="backup-engine-status"')
  && js.includes("'KIRINBACKUP ENGINE READY'");

const yearAwareFooterWired = html.includes('<footer class="app-footer" aria-label="Application copyright">')
  && html.includes('© Lanzkila')
  && html.includes('<time id="footer-year"></time>')
  && !/<time id="footer-year">\\s*20\\d{2}/.test(html)
  && js.includes("footerYear: document.getElementById('footer-year')")
  && js.includes('const currentYear = new Date().getFullYear()')
  && js.includes('elements.footerYear.textContent = String(currentYear)')
  && js.includes('elements.footerYear.dateTime = String(currentYear)')
  && style.includes('min-height: 100vh;')
  && style.includes('flex: 1; display: flex; flex-direction: column;')
  && style.includes('margin-top: auto;')
  && style.includes('justify-content: center;')
  && style.includes('text-align: center;');

const updaterWired = html.includes('Automatic app updates')
  && js.includes("invoke('check_app_update')")
  && js.includes("invoke('install_app_update'")
  && html.includes('<script src="app-update-policy.js"></script>')
  && js.includes('appUpdatePolicy.shouldInstallAutomatically(manual, elements.autoUpdateChecks.checked)')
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
if (missingMediaEngineIds.length) failures.push('Missing media engine UI IDs: ' + missingMediaEngineIds.join(', '));
if (!mediaEngineWired) failures.push('Desktop media-engine discovery and Stable update comparison are not fully wired.');
if (missingBackupIds.length) failures.push('Missing Backup UI IDs: ' + missingBackupIds.join(', '));
if (missingBackupNavigation) failures.push('Backup navigation or page metadata is missing.');
if (!backupCreateWired) failures.push('Backup Create must call the shared KBU CLI and remain disabled while the bot is running.');
if (!backupRestoreWired) failures.push('Backup Restore must preview and validate the selected .kbu before requiring explicit confirmation; only a stopped bot may restore.');
if (!backupBridgeWired) failures.push('Desktop KBU export bridge and shared NodeJS adapter are not connected.');
if (missingHandlers) failures.push('Presence form or polling lifecycle handlers are missing.');
if (!sharedBotRuntime) failures.push('Desktop must package the shared Windows bot source and package metadata without creating a second bot runtime.');
if (!playlistRuntimeWired) failures.push('YouTube / YouTube Music playlist support or its regression test is missing from the Desktop-bundled bot runtime.');
if (!chatPresenceRuntimeWired) failures.push('Discord chat and music-request Presence events or their regression tests are missing from the Desktop-bundled bot runtime.');
if (!desktopChatPresenceUiWired) failures.push('Desktop Presence preview must label typing, chat messages and music-request activity.');
if (!notificationsHeaderWired) failures.push('Notifications must remove SOCIAL INBOX while retaining its title and description.');
if (!notificationRefreshPositioned) failures.push('Notifications Refresh must sit beside the recent-event count and last-updated status.');
if (!notificationRelativeTimeWired) failures.push('Notifications must use the live seconds-to-years relative-time formatter.');
if (!presenceRelativeTimeWired) failures.push('Presence load and save states must use the shared live relative-time formatter and its regression tests.');
if (!presenceHeaderRefreshWired) failures.push('Presence must remove DISCORD PROFILE and show its working Refresh control beside the global bot status chip only while the Presence tab is active.');
if (!runtimeConsoleHeaderWired) failures.push('Runtime Console must use the DIAGNOSTICS / Runtime console header and live output subtitle.');
if (!consoleControlsPositioned) failures.push('Copy logs and Refresh logs must be beside Process output inside the console panel, not in the page header.');
if (!versionLabelsWired) failures.push('Only the header Desktop version chip must read the installed Tauri application version; the Local runtime sidebar must not show an edition/version footer.');
if (!yearAwareFooterWired) failures.push('Desktop must show a centered Lanzkila copyright footer with the current year and keep it at the bottom of the workspace.');
if (!presenceActivityTypeDropdownWired) failures.push('Presence Activity type must use the accessible themed custom listbox, preserve the native form value, support keyboard/outside close, and keep the chevron spaced from the edge.');
if (!presenceIntervalSpinnerHidden) failures.push('Automatic rotation interval input must hide native number spinners while preserving the seconds label.');
if (!presencePanelsEqualSizing) failures.push('Presence LIVE PREVIEW and MANUAL MODE panels must use equal 50/50 columns and stretch to the same height, with a single-column responsive layout.');
if (!presencePreviewTrackLayoutWired) failures.push('Presence preview must reserve separate, non-overlapping slots for artwork, activity text, artist/album metadata and playback progress; optional media fields must stay hidden until real metadata is available.');
if (!settingsCardsStretch) failures.push('Settings Bot token and Desktop data panels must stretch to the same row height.');
if (!backupEngineBadgeSpacing) failures.push('KirinBackup engine status badge must keep its Ready label and have the requested spacing.');
if (!updaterWired) failures.push('Windows app updater must detect published releases, automatically install when enabled, verify the installer and preserve the current-user installation.');
if (!desktopVersionsSynced) failures.push('Desktop package.json, Tauri and Cargo versions must be valid and identical.');
if (!windowsIconConfigured) failures.push('Tauri must bundle icons/icon.ico for Windows executables and shortcuts.');
if (!iconGenerationWired) failures.push('Windows CI and release workflow must generate icons from the shared Android logo before building.');
if (!sharedMascotBranding) failures.push('Desktop and Android must use the same transparent Kirin Bots mascot PNG, with valid Android launcher and monochrome variants.');

if (failures.length) {
  for (const failure of failures) console.error(failure);
  process.exitCode = 1;
} else {
  console.log(
    'Desktop UI check passed (' + ids.length + ' unique IDs, ' +
    references.length + ' DOM references, playlist runtime packaging, chat-aware Presence, universal backup preview/restore, version sync, shared transparent mascot branding, year-aware copyright footer and Windows self-update wiring).' 
  );
}
