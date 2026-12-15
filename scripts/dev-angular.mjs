import {spawn, spawnSync} from 'node:child_process';
import fs from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const angularDir = path.join(rootDir, 'apps', 'angular-shell');

function resolveNgBin() {
  const candidates = [
    path.join(angularDir, 'node_modules', '@angular', 'cli', 'bin', 'ng.js'),
    path.join(rootDir, 'node_modules', '@angular', 'cli', 'bin', 'ng.js'),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  const req = createRequire(path.join(angularDir, 'package.json'));
  return req.resolve('@angular/cli/bin/ng.js');
}

// Ensure workspace libraries are built if starting from a clean container
const sharedEntry = path.join(rootDir, 'packages', 'shared-core', 'dist', 'index.js');
const gisEntry = path.join(rootDir, 'packages', 'react-gis-studio', 'dist', 'react-gis-studio.es.js');
if (!fs.existsSync(sharedEntry) || !fs.existsSync(gisEntry)) {
  const prep = spawnSync('npm', ['run', 'build:shared'], {
    cwd: rootDir,
    stdio: 'inherit',
  });
  if (prep.status !== 0) {
    process.exit(prep.status ?? 1);
  }
  const prepGis = spawnSync('npm', ['run', 'build:gis'], {
    cwd: rootDir,
    stdio: 'inherit',
  });
  if (prepGis.status !== 0) {
    process.exit(prepGis.status ?? 1);
  }
}

const ngBin = resolveNgBin();
const env = {
  ...process.env,
  PORT: '3000',
  NG_CLI_ANALYTICS: 'false',
};

const child = spawn(
  process.execPath,
  [ngBin, 'serve', '--port', '3000', '--host', '0.0.0.0'],
  {
    cwd: angularDir,
    env,
    stdio: 'inherit',
  }
);

const forwardSignal = (signal) => {
  if (!child.killed) {
    child.kill(signal);
  }
};

process.on('SIGINT', () => forwardSignal('SIGINT'));
process.on('SIGTERM', () => forwardSignal('SIGTERM'));

child.on('exit', (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
    return;
  }
  process.exit(code ?? 0);
});
