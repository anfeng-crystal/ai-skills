import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFile, spawnSync } from 'node:child_process';
import { createServer } from 'node:http';
import { promisify } from 'node:util';
import { fileURLToPath, pathToFileURL } from 'node:url';
import test from 'node:test';

const script = process.env.DARWIN_SCREENSHOT_TEST_TARGET || fileURLToPath(new URL('./screenshot.mjs', import.meta.url));

function fixture(t) {
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'darwin-shot-')));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const calls = path.join(dir, 'calls.jsonl');
  const module = path.join(dir, 'fake-playwright.cjs');
  fs.writeFileSync(module, `
    const fs = require('node:fs');
    const record = (kind, value) => fs.appendFileSync(process.env.SHOT_CALLS, JSON.stringify({kind, value})+'\\n');
    module.exports = {chromium: {launch: async options => {
      record('launch', options);
      if(process.env.SHOT_MISSING_BROWSER && !options.channel) throw Error("Executable doesn't exist at fixture");
      return {
        newContext: async options => {
          record('context', options);
          return {newPage: async () => ({
            goto: async (url, options) => {record('goto', {url, options}); if(process.env.SHOT_FAIL) throw Error('fixture navigation failure');},
            evaluate: async () => {}, waitForTimeout: async () => {},
            locator: selector => {record('selector', selector); return {
              count: async () => Number(selector === '.card' ? process.env.SHOT_CARDS ?? 1 : process.env.SHOT_CONTAINERS ?? 0),
              screenshot: async options => record('screenshot', options)
            };}
          })};
        },
        close: async () => record('close', true)
      };
    }}};
  `);
  return {dir, calls, module};
}

function run(f, args=[], extraEnv={}) {
  const result = spawnSync(process.execPath, [script, ...args], {cwd:f.dir, encoding:'utf8',
    env: {...process.env, CODEX_SANDBOX:'', DARWIN_PLAYWRIGHT_CANDIDATES:f.module, DARWIN_BROWSER_CHANNEL:'',
      DARWIN_BROWSER_EXECUTABLE:'', SHOT_CALLS:f.calls, SHOT_FAIL:'', ...extraEnv}});
  return {...result, calls:fs.existsSync(f.calls) ? fs.readFileSync(f.calls,'utf8').trim().split('\n').map(JSON.parse) : []};
}

test('default screenshot writes a task artifact without overwriting the skill template', t => {
  const f=fixture(t); const r=run(f);
  assert.equal(r.status,0,r.stderr);
  assert.equal(r.calls.find(x=>x.kind==='screenshot').value.path,path.join(f.dir,'result-card.png'));
  assert.equal(r.calls.filter(x=>x.kind==='close').length,1);
  assert.deepEqual(r.calls.find(x=>x.kind==='context').value,{viewport:{width:920,height:1600},deviceScaleFactor:2});
  assert.equal(r.calls.find(x=>x.kind==='selector').value,'.card');
});

test('relative HTML and reserved path characters use a proper file URL', t => {
  const f=fixture(t);const filename='报告 # 100%.html';fs.writeFileSync(path.join(f.dir,filename),'<div class="card">fixture</div>');
  const r=run(f,[filename,'output.png']);
  assert.equal(r.status,0,r.stderr);
  assert.equal(r.calls.find(x=>x.kind==='goto').value.url,pathToFileURL(path.join(f.dir,filename)).href);
  assert.equal(r.calls.find(x=>x.kind==='screenshot').value.path,path.join(f.dir,'output.png'));
});

test('rendered templates capture one whole report and reject ambiguous roots', t => {
  const f = fixture(t);
  for (const cards of ['4', '0']) {
    const r = run(f, ['report.html'], { SHOT_CARDS: cards, SHOT_CONTAINERS: '1' });
    assert.equal(r.status, 0, r.stderr);
    assert.equal(r.calls.filter(x => x.kind === 'screenshot').length, 1);
    const selectors = r.calls.filter(x => x.kind === 'selector').map(x => x.value);
    assert.match(selectors.at(-1), cards === '4' ? /\.container/ : /main\[data-source/);
    fs.unlinkSync(f.calls);
  }
  const ambiguous = run(f, ['report.html'], { SHOT_CARDS: '2', SHOT_CONTAINERS: '2' });
  assert.equal(ambiguous.status, 1);
  assert.match(ambiguous.stderr, /无法唯一定位成果卡/);
  assert.ok(!ambiguous.calls.some(x => x.kind === 'screenshot'));
  assert.equal(ambiguous.calls.filter(x => x.kind === 'close').length, 1);
});

test('existing browser channel or executable can be explicitly selected', t => {
  const f=fixture(t);let r=run(f,[],{DARWIN_BROWSER_CHANNEL:'chrome'});
  assert.equal(r.status,0,r.stderr);
  assert.deepEqual(r.calls.find(x=>x.kind==='launch').value,{channel:'chrome'});
  fs.unlinkSync(f.calls);
  r=run(f,[],{DARWIN_BROWSER_CHANNEL:'chrome',DARWIN_BROWSER_EXECUTABLE:'/fixture/browser'});
  assert.equal(r.status,0,r.stderr);
  assert.deepEqual(r.calls.find(x=>x.kind==='launch').value,{executablePath:'/fixture/browser'});
});

test('failed navigation closes the browser and returns failure', t => {
  const f=fixture(t);const r=run(f,[],{SHOT_FAIL:'1'});
  assert.equal(r.status,1);
  assert.match(r.stderr,/fixture navigation failure/);
  assert.equal(r.calls.filter(x=>x.kind==='close').length,1);
  assert.ok(!r.calls.some(x=>x.kind==='screenshot'));
});

test('only a missing default browser selects the installed Chrome channel', t => {
  const f = fixture(t);
  const r = run(f, ['local.html', 'custom.png'], { SHOT_MISSING_BROWSER: '1' });
  assert.equal(r.status, 0, r.stderr);
  assert.deepEqual(r.calls.filter(x => x.kind === 'launch').map(x => x.value), [{}, {channel: 'chrome'}]);
  assert.equal(r.calls.filter(x => x.kind === 'screenshot').length, 1);
  assert.equal(r.calls.find(x => x.kind === 'screenshot').value.path, path.join(f.dir, 'custom.png'));
  fs.unlinkSync(f.calls);
  const explicit = run(f, [], { SHOT_MISSING_BROWSER: '1', DARWIN_BROWSER_EXECUTABLE: 'unavailable' });
  assert.equal(explicit.status, 1);
  assert.equal(explicit.calls.filter(x => x.kind === 'launch').length, 1);
});

test('macOS sandbox keeps headless checks and never falls back to a desktop app', {skip:process.platform !== 'darwin'}, t => {
  const f = fixture(t);
  for (const choice of [{DARWIN_BROWSER_CHANNEL:'chrome'}, {DARWIN_BROWSER_EXECUTABLE:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'}]) {
    const blocked = run(f, [], {CODEX_SANDBOX:'seatbelt', ...choice});
    assert.equal(blocked.status, 1);
    assert.match(blocked.stderr, /macOS sandbox/);
    assert.deepEqual(blocked.calls, []);
  }
  const missing = run(f, [], {CODEX_SANDBOX:'seatbelt', SHOT_MISSING_BROWSER:'1'});
  assert.equal(missing.status, 1);
  assert.deepEqual(missing.calls.map(x => x.value), [{}]);
  const shell = run(f, [], {CODEX_SANDBOX:'seatbelt', DARWIN_BROWSER_EXECUTABLE:'/tools/chrome-headless-shell'});
  assert.equal(shell.status, 0, shell.stderr);
});

test('help and excess positional arguments do not launch a browser', t => {
  const f=fixture(t);let r=run(f,['--help']);
  assert.equal(r.status,0,r.stderr);
  assert.match(r.stdout,/Usage:/);
  assert.deepEqual(r.calls,[]);
  if(fs.existsSync(f.calls))fs.unlinkSync(f.calls);
  r=run(f,['a','b','c']);
  assert.equal(r.status,1);
  assert.deepEqual(r.calls,[]);
});

test('a standalone copy respects offline mode, restores from cache and can fetch a missing locked package', async t => {
  const f = fixture(t);
  const runtime = path.join(f.dir, 'standalone');
  const pkg = path.join(f.dir, 'module');
  const installed = path.join(f.dir, 'runtime-cache');
  const env = { ...process.env, XDG_CACHE_HOME: installed, npm_config_offline: 'true',
    npm_config_cache: path.join(f.dir, 'npm-cache'), npm_config_update_notifier: 'false',
    DARWIN_PLAYWRIGHT_CANDIDATES: '', DARWIN_BROWSER_CHANNEL: '', DARWIN_BROWSER_EXECUTABLE: '',
    SHOT_CALLS: f.calls, SHOT_FAIL: '', SHOT_MISSING_BROWSER: '' };
  fs.mkdirSync(path.join(runtime, 'scripts'), { recursive: true });
  fs.copyFileSync(script, path.join(runtime, 'scripts/screenshot.mjs'));
  fs.mkdirSync(pkg);
  fs.copyFileSync(f.module, path.join(pkg, 'index.js'));
  fs.writeFileSync(path.join(pkg, 'package.json'), JSON.stringify({name: 'playwright-core', version: '1.0.0'}));
  function npm(args) {
    const windows = process.platform === 'win32';
    const result = spawnSync(windows ? 'cmd.exe' : 'npm', windows ? ['/d', '/c', 'npm.cmd', ...args] : args,
      { cwd: pkg, env, encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    return result.stdout;
  }
  const [packed] = JSON.parse(npm(['pack', '--ignore-scripts', '--json']));
  const manifest = {name: 'card-test', dependencies: {'playwright-core': '1.0.0'}};
  fs.writeFileSync(path.join(runtime, 'package.json'), JSON.stringify(manifest));
  fs.writeFileSync(path.join(runtime, 'package-lock.json'), JSON.stringify({lockfileVersion: 3,
    packages: {'': manifest, 'node_modules/playwright-core': {version: '1.0.0', integrity: packed.integrity,
      resolved: 'https://registry.npmjs.org/playwright-core/-/playwright-core-1.0.0.tgz'}}}));
  // Existing host-wide packages must not satisfy the missing-dependency test.
  const hook = path.join(f.dir, 'missing.cjs');
  fs.writeFileSync(hook, `const M=require('node:module'), load=M._load;
    M._load=function(id,...args) {
      if (/playwright(?:-core)?$/.test(id) && !id.startsWith(${JSON.stringify(installed)})) throw Error('missing');
      return load.call(this,id,...args);
    };`);
  const takeShot = () => spawnSync(process.execPath,
    ['--require', hook, path.join(runtime, 'scripts/screenshot.mjs'), 'local.html', 'requested.png'],
    { cwd: f.dir, env, encoding: 'utf8' });
  const packageCache = env.npm_config_cache;
  env.npm_config_cache = path.join(f.dir, 'cold-cache');
  let result = takeShot();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /playwright-core@1\.0\.0/);
  assert.match(result.stderr, /ENOTCACHED/);
  assert.equal(fs.existsSync(f.calls), false);
  env.npm_config_cache = packageCache;
  npm(['cache', 'add', './' + packed.filename]);
  fs.mkdirSync(path.join(installed, 'darwin-skill', 'playwright-core-1.0.0'), { recursive: true });
  env.ACTIVE_SKILLS_NPM_CACHE = packageCache;
  delete env.npm_config_cache;
  result = takeShot();
  assert.equal(result.status, 0, result.stderr);
  delete env.ACTIVE_SKILLS_NPM_CACHE;
  env.npm_config_cache = path.join(f.dir, 'empty-cache');
  result = takeShot();
  assert.equal(result.status, 0, result.stderr);
  const shots = fs.readFileSync(f.calls, 'utf8').trim().split('\n').map(JSON.parse).filter(e => e.kind === 'screenshot');
  assert.deepEqual(shots.map(e => e.value.path), Array(2).fill(path.join(f.dir, 'requested.png')));

  // Serve a real tarball over loopback. No public registry or host package cache is needed.
  const requests = [];
  const server = createServer((req, res) => {
    requests.push(req.url);
    res.end(fs.readFileSync(path.join(pkg, packed.filename)));
  });
  await new Promise((resolve, reject) => server.once('error', reject).listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const lockPath = path.join(runtime, 'package-lock.json');
  const lock = JSON.parse(fs.readFileSync(lockPath, 'utf8'));
  lock.packages['node_modules/playwright-core'].resolved = `http://127.0.0.1:${server.address().port}/${packed.filename}`;
  fs.writeFileSync(lockPath, JSON.stringify(lock));
  const online = { ...env, XDG_CACHE_HOME: path.join(installed, 'fresh'), npm_config_offline: 'false',
    npm_config_fetch_retries: '0', npm_config_noproxy: '127.0.0.1' };
  await promisify(execFile)(process.execPath,
    ['--require', hook, path.join(runtime, 'scripts/screenshot.mjs'), 'local.html', 'online.png'],
    { cwd: f.dir, env: online, timeout: 30000 });
  assert.deepEqual(requests, ['/' + packed.filename]);
  const lastShot = fs.readFileSync(f.calls, 'utf8').trim().split('\n').map(JSON.parse).findLast(e => e.kind === 'screenshot');
  assert.equal(lastShot.value.path, path.join(f.dir, 'online.png'));
});
