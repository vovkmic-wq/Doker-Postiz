const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const startup = require('./production-startup.cjs');

function fixture(fn) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'postiz-startup-contract-'));
  try {
    for (const [name, scripts] of Object.entries(startup.APP_SCRIPTS)) {
      const directory = path.join(root, 'apps', name);
      fs.mkdirSync(directory, { recursive: true });
      fs.writeFileSync(path.join(directory, 'package.json'), JSON.stringify({ name, scripts }));
    }
    return fn(root);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
}

test('the explicit shell command pins its own and the reviewed PM2 config bytes', () => fixture(root => {
  assert.deepEqual(startup.SAFE_ENTRYPOINT, []);
  assert.deepEqual(startup.SAFE_CMD, ['/bin/sh', '/adapter/start-production.sh']);
  const script = fs.readFileSync(path.join(__dirname, 'start-production.sh'));
  assert.equal(crypto.createHash('sha256').update(script).digest('hex'), startup.SCRIPT_SHA256);
  assert.equal(script.includes(13), false);
  const config = fs.readFileSync(path.join(__dirname, startup.PROCESS_CONFIG));
  assert.equal(crypto.createHash('sha256').update(config).digest('hex'), startup.PROCESS_CONFIG_SHA256);
  assert.deepEqual(startup.main(['--check', root]), {
    startup_contract: 'postiz-direct-entrypoints-no-implicit-schema-v1', entrypoint: [],
    command: ['/bin/sh', '/adapter/start-production.sh'], startup_script_sha256: startup.SCRIPT_SHA256,
    process_config_sha256: startup.PROCESS_CONFIG_SHA256, application_count: 3,
    implicit_schema_changes: false, applications_started: false,
  });
}));

test('boot uses nginx and exact Postiz process entrypoints, never pnpm or schema aliases', () => {
  const script = fs.readFileSync(path.join(__dirname, 'start-production.sh'), 'utf8');
  assert.ok(script.startsWith('#!/bin/sh\n'));
  assert.match(script, /^set -eu$/m);
  assert.match(script, /^cd \/app$/m);
  assert.match(script, /^nginx$/m);
  assert.match(script, /^pm2-runtime \/adapter\/production-processes\.config\.cjs &$/m);
  assert.match(script, /^manager_pid=\$!$/m);
  assert.match(script, /if wait "\$manager_pid"; then[\s\S]*?manager_pid=\nexit "\$manager_status"/);
  assert.doesNotMatch(script, /prisma|db[- ]push|migrat(?:e|ion)|force-reset|pnpm|pm2 logs/);
});

test('PM2 runs all three direct pinned entrypoints and preserves dotenv initialization', () => {
  const config = fs.readFileSync(path.join(__dirname, startup.PROCESS_CONFIG), 'utf8');
  assert.match(config, /require\("\/app\/node_modules\/dotenv"\)\.config\(\{ path: "\/app\/\.env" \}\)/);
  assert.deepEqual([...config.matchAll(/name: "(backend|orchestrator|frontend)"/g)].map(item => item[1]),
    ['backend', 'orchestrator', 'frontend']);
  assert.match(config, /script: "\.\/dist\/apps\/backend\/src\/main\.js"/);
  assert.match(config, /script: "\.\/dist\/apps\/orchestrator\/src\/main\.js"/);
  assert.match(config, /script: "\/app\/node_modules\/next\/dist\/bin\/next"/);
  assert.equal((config.match(/node_args: "--experimental-require-module"/g) || []).length, 2);
  assert.match(config, /args: "start -p 4200"/);
  assert.equal((config.match(/autorestart: true/g) || []).length, 3);
  assert.doesNotMatch(config, /(?:script|args):[^\n]*(?:pnpm|prisma|db[- ]push)/);
});

test('shutdown is signal-aware, bounded, and limited to this PM2 process and nginx', () => {
  const script = fs.readFileSync(path.join(__dirname, 'start-production.sh'), 'utf8');
  assert.match(script, /trap 'exit 130' INT/);
  assert.match(script, /trap 'exit 143' TERM/);
  assert.match(script, /trap cleanup EXIT/);
  assert.match(script, /trap - EXIT INT TERM/);
  assert.match(script, /kill -TERM "\$pid"/);
  assert.match(script, /for _ in \$\(seq 1 50\)/);
  assert.match(script, /sleep 0\.1/);
  assert.match(script, /kill -KILL "\$pid"/);
  assert.match(script, /spawn\("nginx", \["-s", "quit"\]/);
  assert.match(script, /setTimeout\(\(\) => \{ child\.kill\("SIGKILL"\); process\.exit\(1\); \}, 5000\)/);
  assert.doesNotMatch(script, /killall|pkill|systemctl|docker|\beval\b|\bpnpm\b/);
});

for (const application of Object.keys(startup.APP_SCRIPTS)) {
  test(`changed ${application} start command is rejected without executing project files`, () => fixture(root => {
    const file = path.join(root, 'apps', application, 'package.json');
    const value = JSON.parse(fs.readFileSync(file));
    value.scripts.start += ' && pnpm run prisma-db-push';
    fs.writeFileSync(file, JSON.stringify(value));
    const before = fs.readFileSync(file);
    assert.throws(() => startup.validateStartup(root), /PRODUCTION_STARTUP_APP_SCRIPTS_MISMATCH/);
    assert.deepEqual(fs.readFileSync(file), before);
  }));
}

test('untrusted root aliases and unrelated package fields are never loaded or executed', () => fixture(root => {
  fs.writeFileSync(path.join(root, 'package.json'), JSON.stringify({
    scripts: { pm2: 'pnpm run prisma-db-push', postinstall: 'throw fixture secret' },
  }));
  fs.writeFileSync(path.join(root, 'index.js'), "throw new Error('PROJECT_JS_MUST_NOT_BE_LOADED');\n");
  assert.equal(startup.validateStartup(root).application_count, 3);
  const checker = fs.readFileSync(path.join(__dirname, 'production-startup.cjs'), 'utf8');
  assert.doesNotMatch(checker, /child_process|\bspawn(?:Sync)?\s*\(|\bexec(?:Sync|File)?\s*\(|writeFile|appendFile/);
}));

test('changed startup/config bytes and alternate script names fail closed', () => fixture(root => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'postiz-startup-adapter-'));
  try {
    const script = path.join(directory, 'start-production.sh');
    const config = path.join(directory, startup.PROCESS_CONFIG);
    fs.copyFileSync(path.join(__dirname, 'start-production.sh'), script);
    fs.copyFileSync(path.join(__dirname, startup.PROCESS_CONFIG), config);
    assert.equal(startup.validateStartup(root, script).applications_started, false);
    fs.appendFileSync(config, '\n// unauthorized change\n');
    assert.throws(() => startup.validateStartup(root, script), /PRODUCTION_STARTUP_PROCESS_CONFIG_MISMATCH/);
    fs.copyFileSync(path.join(__dirname, startup.PROCESS_CONFIG), config);
    fs.appendFileSync(script, '\npnpm run pm2\n');
    assert.throws(() => startup.validateStartup(root, script), /PRODUCTION_STARTUP_SCRIPT_MISMATCH/);
    assert.throws(() => startup.validateStartup(root, path.join(directory, 'other.sh')),
      /PRODUCTION_STARTUP_SCRIPT_INVALID/);
  } finally { fs.rmSync(directory, { recursive: true, force: true }); }
}));

test('missing, malformed and oversized source contracts fail closed', () => fixture(root => {
  const file = path.join(root, 'apps/backend/package.json');
  for (const value of ['{', 'null', JSON.stringify({ scripts: [] }), ' '.repeat(256 * 1024 + 1)]) {
    fs.writeFileSync(file, value);
    assert.throws(() => startup.validateStartup(root), /PRODUCTION_STARTUP_(?:SOURCE_INVALID|APP_SCRIPTS_MISMATCH)/);
  }
  fs.rmSync(file);
  assert.throws(() => startup.validateStartup(root), /PRODUCTION_STARTUP_SOURCE_INVALID/);
  assert.throws(() => startup.main(['--check']), /PRODUCTION_STARTUP_ARGUMENTS_INVALID/);
  assert.throws(() => startup.main(['--start', root]), /PRODUCTION_STARTUP_ARGUMENTS_INVALID/);
}));

test('a linked application directory cannot replace a reviewed source contract', () => fixture(root => {
  const original = path.join(root, 'apps/backend');
  const renamed = path.join(root, 'apps/backend-original');
  fs.renameSync(original, renamed);
  fs.symlinkSync(renamed, original, process.platform === 'win32' ? 'junction' : 'dir');
  assert.throws(() => startup.validateStartup(root), /PRODUCTION_STARTUP_SOURCE_INVALID/);
  assert.equal(JSON.parse(fs.readFileSync(path.join(renamed, 'package.json'))).scripts.start,
    startup.APP_SCRIPTS.backend.start);
}));
