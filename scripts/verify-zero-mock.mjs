import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');

const IGNORE_DIRS = new Set([
  'node_modules',
  'dist',
  '.angular',
  '.git',
  '.aistudio',
  '.playwright-cli',
  'out-tsc',
]);

const CHECK_EXTENSIONS = new Set(['.ts', '.tsx', '.js', '.mjs', '.py', '.html', '.css', '.json']);

const FORBIDDEN_PATTERNS = [
  {name: 'kanniyakumariMock reference', regex: /kanniyakumariMock/},
  {name: 'VITE_USE_MOCK reference', regex: /VITE_USE_MOCK/},
  {name: 'useMock identifier', regex: /\buseMock\b/},
  {name: 'Hardcoded Kanniyakumari lat/lon literal', regex: /\b(77\.\d{2,}|8\.\d{2,})\b/},
  {name: 'Hardcoded block constant', regex: /KANNIYAKUMARI_BLOCKS|KANNIYAKUMARI_OFFLINE_CONTEXT/},
];

const violations = [];

function walk(dir) {
  for (const entry of fs.readdirSync(dir, {withFileTypes: true})) {
    if (IGNORE_DIRS.has(entry.name) || entry.name === '.venv' || entry.name === '__pycache__' || entry.name === 'data' || entry.name === 'artifacts') continue;
    const fullPath = path.join(dir, entry.name);
    const relPath = path.relative(rootDir, fullPath).split(path.sep).join('/');

    if (entry.isDirectory()) {
      walk(fullPath);
      continue;
    }

    if (
      relPath === 'scripts/verify-zero-mock.mjs' ||
      relPath === 'package-lock.json' ||
      relPath === 'README.md' ||
      relPath.startsWith('backend/config/tenants/') ||
      relPath.startsWith('backend/config/eval/') ||
      entry.name.endsWith('.test.ts') ||
      entry.name.endsWith('.spec.ts') ||
      entry.name.startsWith('test_')
    ) {
      continue;
    }

    const ext = path.extname(entry.name);
    if (!CHECK_EXTENSIONS.has(ext)) continue;

    const content = fs.readFileSync(fullPath, 'utf8');
    const lines = content.split(/\r?\n/);

    for (const rule of FORBIDDEN_PATTERNS) {
      lines.forEach((line, idx) => {
        if (rule.regex.test(line)) {
          violations.push(`${relPath}:${idx + 1} [${rule.name}] -> ${line.trim().slice(0, 120)}`);
        }
      });
    }
  }
}

walk(rootDir);

if (violations.length > 0) {
  console.error('ZERO-MOCK VERIFICATION GATE FAILED:\n' + violations.join('\n'));
  process.exit(1);
}

console.log('ZERO-MOCK VERIFICATION GATE PASSED: 0 forbidden mock or coordinate literals found.');
