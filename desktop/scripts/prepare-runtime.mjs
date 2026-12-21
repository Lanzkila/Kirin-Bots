import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { createWriteStream, existsSync } from 'node:fs';
import { cp, mkdir, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';
import { pipeline } from 'node:stream/promises';

const NODE_VERSION = '24.17.0';
const desktopDir = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const nodejsDir = resolve(desktopDir, '..', 'window-nodejs');
const runtimeDir = join(desktopDir, 'runtime');
const botRuntimeDir = join(runtimeDir, 'bot');
const nodeRuntimeDir = join(runtimeDir, 'node');
const botNodeModules = join(nodejsDir, 'node_modules');

async function download(url, destination) {
  const response = await fetch(url, { redirect: 'follow' });
  if (!response.ok) throw new Error(`Download failed (${response.status}): ${url}`);
  await mkdir(dirname(destination), { recursive: true });
  await pipeline(response.body, createWriteStream(destination));
}

async function sha256(file) {
  const data = await readFile(file);
  return createHash('sha256').update(data).digest('hex');
}

async function ensureNodeRuntime() {
  const nodeExe = join(nodeRuntimeDir, 'node.exe');
  if (existsSync(nodeExe)) {
    try {
      const installedVersion = execFileSync(nodeExe, ['--version'], { encoding: 'utf8' }).trim();
      if (installedVersion === `v${NODE_VERSION}`) return nodeExe;
    } catch {
      // Replace an invalid or incompatible cached runtime below.
    }
    await rm(nodeRuntimeDir, { recursive: true, force: true });
  }
  if (process.platform !== 'win32') {
    throw new Error('Node runtime packaging is Windows-only. Run this script from Windows x64.');
  }

  const archiveName = `node-v${NODE_VERSION}-win-x64.zip`;
  const archiveUrl = `https://nodejs.org/dist/v${NODE_VERSION}/${archiveName}`;
  const checksumsUrl = `https://nodejs.org/dist/v${NODE_VERSION}/SHASUMS256.txt`;
  const temporaryDir = join(tmpdir(), `kirin-node-${NODE_VERSION}`);
  const archivePath = join(temporaryDir, archiveName);
  const extractDir = join(temporaryDir, 'extract');

  await mkdir(temporaryDir, { recursive: true });
  await download(archiveUrl, archivePath);
  const checksumResponse = await fetch(checksumsUrl);
  if (!checksumResponse.ok) throw new Error('Tidak dapat mengambil SHA256 rasmi Node.js.');
  const checksumText = await checksumResponse.text();
  const checksumLine = checksumText.split(/\r?\n/).find(line => line.trim().endsWith(archiveName));
  if (!checksumLine) throw new Error('SHA256 archive Node.js tidak dijumpai dalam SHASUMS256.txt.');
  const expected = checksumLine.trim().split(/\s+/)[0].toLowerCase();
  const actual = await sha256(archivePath);
  if (actual !== expected) throw new Error('SHA256 Node.js tidak sepadan. Arkib ditolak.');

  await rm(extractDir, { recursive: true, force: true });
  await mkdir(extractDir, { recursive: true });
  const escapedArchive = archivePath.replaceAll("'", "''");
  const escapedDestination = extractDir.replaceAll("'", "''");
  execFileSync('powershell.exe', [
    '-NoProfile', '-NonInteractive', '-Command',
    `$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.IO.Compression.FileSystem; [System.IO.Compression.ZipFile]::ExtractToDirectory('${escapedArchive}', '${escapedDestination}')`
  ], { stdio: 'inherit' });

  const extractedNode = join(extractDir, `node-v${NODE_VERSION}-win-x64`, 'node.exe');
  if (!existsSync(extractedNode)) throw new Error('node.exe tidak ditemui selepas extract arkib.');
  await mkdir(nodeRuntimeDir, { recursive: true });
  await cp(extractedNode, nodeExe);
  await rm(temporaryDir, { recursive: true, force: true });
  return nodeExe;
}

async function fingerprintDirectory(root, hash) {
  const entries = [];
  async function walk(current, relative = '') {
    const { readdir } = await import('node:fs/promises');
    for (const name of (await readdir(current)).sort()) {
      const absolute = join(current, name);
      const rel = relative ? `${relative}/${name}` : name;
      const info = await stat(absolute);
      if (info.isDirectory()) await walk(absolute, rel);
      else {
        entries.push([rel, absolute]);
      }
    }
  }
  await walk(root);
  for (const [relative, absolute] of entries) {
    hash.update(relative);
    hash.update(await readFile(absolute));
  }
}

async function prepareBotRuntime() {
  if (!existsSync(botNodeModules)) {
    throw new Error('window-nodejs/node_modules tidak dijumpai. Jalankan npm ci --omit=dev dalam folder window-nodejs dahulu.');
  }
  if (!existsSync(join(botNodeModules, 'discord.js'))) {
    throw new Error('discord.js tidak dijumpai. Pasang production dependencies bot dengan npm ci --omit=dev.');
  }

  await rm(botRuntimeDir, { recursive: true, force: true });
  await mkdir(botRuntimeDir, { recursive: true });
  await cp(join(nodejsDir, 'src'), join(botRuntimeDir, 'src'), { recursive: true });
  await cp(join(desktopDir, '..', 'backup'), join(botRuntimeDir, 'backup'), { recursive: true });
  await cp(botNodeModules, join(botRuntimeDir, 'node_modules'), { recursive: true });
  await cp(join(nodejsDir, 'package.json'), join(botRuntimeDir, 'package.json'));
  await cp(join(desktopDir, 'runtime-template', 'desktop-control.cjs'), join(botRuntimeDir, 'desktop-control.cjs'));
  await mkdir(join(botRuntimeDir, 'data'), { recursive: true });
  await writeFile(join(botRuntimeDir, 'data', '.gitkeep'), '');

  const hash = createHash('sha256');
  await fingerprintDirectory(join(botRuntimeDir, 'src'), hash);
  await fingerprintDirectory(join(botRuntimeDir, 'backup'), hash);
  hash.update(await readFile(join(botRuntimeDir, 'package.json')));
  hash.update(await readFile(join(botRuntimeDir, 'desktop-control.cjs')));
  hash.update(NODE_VERSION);
  const lockFile = join(nodejsDir, 'package-lock.json');
  if (existsSync(lockFile)) hash.update(await readFile(lockFile));
  const fingerprint = hash.digest('hex');
  const desktopPackage = JSON.parse(await readFile(join(desktopDir, 'package.json'), 'utf8'));
  const manifest = {
    desktopVersion: desktopPackage.version,
    botVersion: JSON.parse(await readFile(join(botRuntimeDir, 'package.json'), 'utf8')).version,
    nodeVersion: NODE_VERSION,
    fingerprint
  };
  await writeFile(join(botRuntimeDir, 'runtime-manifest.json'), JSON.stringify(manifest, null, 2));
}

await mkdir(runtimeDir, { recursive: true });
await ensureNodeRuntime();
await prepareBotRuntime();
console.log(`Kirin Bots Desktop runtime prepared (Node.js ${NODE_VERSION}, bot ${JSON.parse(await readFile(join(botRuntimeDir, 'package.json'), 'utf8')).version}).`);
