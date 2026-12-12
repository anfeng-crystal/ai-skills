import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const source = fileURLToPath(new URL('./playwright_cli.mjs', import.meta.url));

for (const [document, expectedWaits] of [
  ['cli.md', [['timeout', 1000], ['locator', '[data-testid=results]', 'visible', 10000]]],
  ['workflows.md', [['locator', '[data-testid=results]', 'visible', 10000]]],
]) {
  test(`documented waits in ${document} execute with the installed CLI backend`, async () => {
    const require = createRequire(import.meta.url);
    const repo = JSON.parse(fs.readFileSync(new URL('../../../../package.json', import.meta.url), 'utf8'));
    assert.equal(require('@playwright/cli/package.json').version, repo.dependencies['@playwright/cli']);
    const cliRequire = createRequire(require.resolve('@playwright/cli/package.json'));
    const { tools } = cliRequire('playwright-core/lib/coreBundle');
    const runCode = tools.browserTools.find(tool => tool.schema.name === 'browser_run_code_unsafe');
    const markdown = fs.readFileSync(new URL(`../references/${document}`, import.meta.url), 'utf8');
    const waits = [];
    const page = {
      waitForTimeout(ms) { waits.push(['timeout', ms]); },
      locator(selector) {
        return { waitFor({ state, timeout }) { waits.push(['locator', selector, state, timeout]); } };
      },
    };
    const tab = {
      page,
      modalStates: () => [],
      context: { onUnhandledRejection: () => () => {} },
      waitForCompletion: action => action(),
    };
    for (const [, argument] of markdown.matchAll(/^pwcli run-code\s+(.+)$/gm)) {
      const quoted = argument.match(/^(["'])(.*)\1$/);
      assert.ok(quoted, `expected one quoted run-code argument: ${argument}`);
      await runCode.handle({ ensureTab: () => tab }, { code: quoted[2] }, { addCode() {} });
    }
    assert.deepEqual(waits, expectedWaits);
  });
}

for (const exitCode of [0, 7]) {
  test(`installed CLI runs once and preserves exit ${exitCode}`, () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'playwright local '));
    try {
      const wrapper = path.join(root, 'skills/automation/playwright/scripts/playwright_cli.mjs');
      const cli = path.join(root, 'node_modules/@playwright/cli/playwright-cli.js');
      const calls = path.join(root, 'calls.jsonl');
      fs.mkdirSync(path.dirname(wrapper), { recursive: true });
      fs.mkdirSync(path.dirname(cli), { recursive: true });
      fs.copyFileSync(source, wrapper);
      fs.writeFileSync(cli, `require('fs').appendFileSync(process.env.TEST_CALLS, JSON.stringify(process.argv.slice(2))+'\\n'); console.error('network: target response'); process.exit(${exitCode});`);
      const run = spawnSync(process.execPath, [wrapper, 'snapshot'], {
        env: { ...process.env, PATH: path.join(root, 'no-executables'), PLAYWRIGHT_CLI_SESSION: 'test-session', TEST_CALLS: calls },
        encoding: 'utf8', timeout: 5000,
      });
      assert.equal(run.status, exitCode, run.stderr);
      const rows = fs.readFileSync(calls, 'utf8').trim().split('\n');
      assert.equal(rows.length, 1);
      assert.deepEqual(JSON.parse(rows[0]), ['--session', 'test-session', 'snapshot']);
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  });
}

test('explicit short session flag overrides the default session', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'playwright session '));
  try {
    const wrapper = path.join(root, 'skills/automation/playwright/scripts/playwright_cli.mjs');
    const cli = path.join(root, 'node_modules/@playwright/cli/playwright-cli.js');
    fs.mkdirSync(path.dirname(wrapper), { recursive: true });
    fs.mkdirSync(path.dirname(cli), { recursive: true });
    fs.copyFileSync(source, wrapper);
    fs.writeFileSync(cli, 'console.log(JSON.stringify({args:process.argv.slice(2),notifier:process.env.NO_UPDATE_NOTIFIER}));');
    const run = spawnSync(process.execPath, [wrapper, '-s=explicit', 'snapshot'], {
      env: { ...process.env, PLAYWRIGHT_CLI_SESSION: 'default', NO_UPDATE_NOTIFIER: '' },
      encoding: 'utf8', timeout: 5000,
    });
    assert.equal(run.status, 0, run.stderr);
    assert.deepEqual(JSON.parse(run.stdout), { args: ['-s=explicit', 'snapshot'], notifier: '1' });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('missing installed CLI uses package launcher once', { skip: process.platform === 'win32' }, () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'playwright npx '));
  try {
    const wrapper = path.join(root, 'skills/automation/playwright/scripts/playwright_cli.mjs');
    const bin = path.join(root, 'bin');
    fs.mkdirSync(path.dirname(wrapper), { recursive: true });
    fs.mkdirSync(bin);
    fs.copyFileSync(source, wrapper);
    fs.writeFileSync(path.join(bin, 'npx'), '#!/bin/sh\nprintf "%s\\n" "$@"\n', { mode: 0o755 });
    const run = spawnSync(process.execPath, [wrapper, '--help'], {
      env: { ...process.env, PATH: bin, PLAYWRIGHT_CLI_SESSION: '' }, encoding: 'utf8', timeout: 5000,
    });
    assert.equal(run.status, 0, run.stderr);
    assert.deepEqual(run.stdout.trim().split('\n'), ['--yes', '--package', '@playwright/cli@0.1.17', 'playwright-cli', '--help']);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('target network failure is not misreported as a package installation failure', { skip: process.platform === 'win32' }, () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'playwright target '));
  try {
    const wrapper = path.join(root, 'skills/automation/playwright/scripts/playwright_cli.mjs');
    const bin = path.join(root, 'bin');
    fs.mkdirSync(path.dirname(wrapper), { recursive: true });
    fs.mkdirSync(bin);
    fs.copyFileSync(source, wrapper);
    fs.writeFileSync(path.join(bin, 'npx'), '#!/bin/sh\nprintf "network ETIMEDOUT: target request\\n" >&2\nexit 9\n', { mode: 0o755 });
    const run = spawnSync(process.execPath, [wrapper, 'snapshot'], {
      env: { ...process.env, PATH: bin }, encoding: 'utf8', timeout: 5000,
    });
    assert.equal(run.status, 9);
    assert.match(run.stderr, /target request/);
    assert.doesNotMatch(run.stderr, /npm-deps|CLI unavailable/);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('browser installation works with a default session and the real CLI', () => {
  const run = spawnSync(process.execPath, [source, 'install-browser', 'chromium', '--only-shell', '--dry-run'], {
    env: { ...process.env, PLAYWRIGHT_CLI_SESSION: 'isolated', NO_UPDATE_NOTIFIER: '1' },
    encoding: 'utf8', timeout: 10_000,
  });
  assert.equal(run.status, 0, run.stderr);
  assert.match(run.stdout, /chromium[-_]headless[-_]shell/i);
});

test('the installed CLI recognizes documented commands, flags and default configuration', () => {
  const require = createRequire(import.meta.url);
  const cliRequire = createRequire(require.resolve('@playwright/cli/package.json'));
  const core = path.dirname(cliRequire.resolve('playwright-core/package.json'));
  const { commands } = JSON.parse(fs.readFileSync(path.join(core, 'lib/tools/cli-client/help.json'), 'utf8'));
  const problems = [];
  const seen = new Set();
  for (const name of ['cli.md', 'workflows.md']) {
    const markdown = fs.readFileSync(new URL(`../references/${name}`, import.meta.url), 'utf8');
    for (const [, line] of markdown.matchAll(/^pwcli[ \t]+(.+)$/gm)) {
      const example = line.replace(/\s+#.*$/, '').replace(/^--check\s+/, '').replace(/^--session(?:=|\s+)\S+\s+/, '');
      const [command] = example.split(/\s+/);
      seen.add(command);
      if (!Object.hasOwn(commands, command)) {
        problems.push(`${name}: unknown command ${command}`);
        continue;
      }
      for (const [, flag] of example.matchAll(/\s--([\w-]+)(?=[\s=]|$)/g)) {
        if (!['json', 'raw', 'help'].includes(flag) && !Object.hasOwn(commands[command].flags || {}, flag))
          problems.push(`${name}: ${command} --${flag}`);
      }
    }
    if (name === 'workflows.md') {
      const defaultPath = commands.open.help.match(/defaults to (\S+\.json)/)?.[1];
      assert.ok(defaultPath, 'installed CLI must identify the default config');
      if (!markdown.includes(`\`${defaultPath}\``)) problems.push(`${name}: missing ${defaultPath}`);
    }
  }
  assert.deepEqual(problems, []);
  for (const command of ['open', 'snapshot', 'fill', 'requests', 'screenshot', 'run-code', 'tab-select'])
    assert.ok(seen.has(command), `missing working example: ${command}`);
});

test('checked commands validate one CLI JSON response without replay or changing normal mode', (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'playwright response '));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const wrapper = path.join(root, 'skills/automation/playwright/scripts/playwright_cli.mjs');
  const cli = path.join(root, 'node_modules/@playwright/cli/playwright-cli.js');
  const calls = path.join(root, 'calls.jsonl');
  fs.mkdirSync(path.dirname(wrapper), { recursive: true });
  fs.mkdirSync(path.dirname(cli), { recursive: true });
  fs.copyFileSync(source, wrapper);
  fs.writeFileSync(cli, `
    require('node:fs').appendFileSync(process.env.TEST_CALLS, JSON.stringify(process.argv.slice(2))+'\\n');
    console.log(process.env.TEST_REPLY);
    process.exitCode = Number(process.env.TEST_CODE);
  `);
  for (const [args, reply, code, expected] of [
    [['--check', 'click', 'e999'], '{"isError":true,"error":"stale"}', 0, 1],
    [['--check', 'open', 'about:blank'], '{"session":"task","result":{"isError":true}}', 0, 1],
    [['--check', 'snapshot', '--json'], '{"snapshot":"ok"}', 0, 0],
    [['--check', 'eval', 'document.title'], '{"result":"isError: true"}', 0, 0],
    [['--check', 'click', 'e5'], 'unparseable', 0, 1],
    [['--check', 'click', 'e6'], '{"isError":true}', 7, 7],
    [['click', 'e7', '--json'], '{"isError":true}', 0, 0],
    [['fill', 'e8', 'install-browser'], '{}', 0, 0],
  ]) {
    fs.writeFileSync(calls, '');
    const run = spawnSync(process.execPath, [wrapper, ...args], {
      env: { ...process.env, PLAYWRIGHT_CLI_SESSION: 'task', TEST_CALLS: calls, TEST_REPLY: reply, TEST_CODE: String(code) },
      encoding: 'utf8', timeout: 5000,
    });
    assert.equal(run.status, expected, args.join(' '));
    assert.equal(run.stdout, reply + '\n');
    const forwarded = args.filter(arg => arg !== '--check');
    if (args[0] === '--check' && !args.includes('--json')) forwarded.push('--json');
    assert.deepEqual(fs.readFileSync(calls, 'utf8').trim().split('\n').map(JSON.parse),
      [['--session', 'task', ...forwarded]]);
  }
  fs.writeFileSync(calls, '');
  const conflict = spawnSync(process.execPath, [wrapper, '--check', 'click', 'e7', '--raw'], {
    env: { ...process.env, TEST_CALLS: calls }, encoding: 'utf8', timeout: 5000,
  });
  assert.notEqual(conflict.status, 0);
  assert.equal(fs.readFileSync(calls, 'utf8'), '', 'bad output options must fail before any click');
});
