#!/usr/bin/env node
/**
 * Darwin Skill - 高清截图脚本
 *
 * 用法: node scripts/screenshot.mjs [html文件路径] [输出png路径]
 */

import { createRequire } from 'module';
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';
import os from 'os';
import path from 'path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const require = createRequire(import.meta.url);

function envCandidates() {
  return (process.env.DARWIN_PLAYWRIGHT_CANDIDATES || '')
    .split(path.delimiter)
    .map((entry) => entry.trim())
    .filter(Boolean);
}

function loadPlaywright() {
  const candidates = [
    ...envCandidates(),
    'playwright-core',
    'playwright',
    path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright-core'),
    path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'),
    path.join(os.homedir(), '.hermes/hermes-agent/node_modules/playwright-core'),
    path.join(os.homedir(), '.hermes/hermes-agent/node_modules/playwright'),
  ];

  for (const candidate of candidates) {
    try {
      return require(candidate);
    } catch {
      continue;
    }
  }

  return restorePlaywright();
}

function restorePlaywright() {
  const lock = require('../package-lock.json').packages['node_modules/playwright-core'];
  const parent = path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), '.cache'), 'darwin-skill');
  const base = path.join(parent, 'playwright-core-' + lock.version);
  const ready = cachedModule(base);
  if (ready) return ready;

  fs.mkdirSync(parent, { recursive: true });
  const stage = fs.mkdtempSync(path.join(parent, '.install-'));
  try {
    for (const name of ['package.json', 'package-lock.json']) {
      fs.copyFileSync(new URL('../' + name, import.meta.url), path.join(stage, name));
    }
    const windows = process.platform === 'win32';
    const projectCache = process.env.ACTIVE_SKILLS_NPM_CACHE || fileURLToPath(new URL('../../../../.npm-cache', import.meta.url));
    const npmCache = process.env.npm_config_cache || process.env.NPM_CONFIG_CACHE;
    const defaultCache = npmCache ? path.resolve(npmCache) : null;
    const caches = new Set();
    if (fs.existsSync(projectCache)) caches.add(path.resolve(projectCache));
    caches.add(defaultCache);
    let code;
    for (const cache of caches) {
      // Probe the repository cache locally. npm's own offline setting still governs the final attempt.
      const policy = cache === defaultCache ? '--prefer-offline' : '--offline';
      const args = ['ci', policy, '--ignore-scripts', '--no-audit', '--no-fund'];
      const result = spawnSync(windows ? 'cmd.exe' : 'npm', windows ? ['/d', '/c', 'npm.cmd', ...args] : args, {
        cwd: stage, stdio: ['ignore', 'ignore', 'pipe'], encoding: 'utf8', timeout: 180000,
        env: cache ? { ...process.env, npm_config_cache: path.resolve(cache) } : process.env,
      });
      if (result.status === 0) return cachedModule(base, stage);
      code = result.error?.code || result.stderr?.match(/\b(?:ENOTCACHED|EINTEGRITY|EACCES|ENOENT)\b/)?.[0] || result.status;
      if (code !== 'ENOTCACHED') break;
    }
    throw new Error(`npm 无法安装 playwright-core@${lock.version} (${code})。`);
  } finally {
    fs.rmSync(stage, { recursive: true, force: true });
  }
}

function cachedModule(base, stage) {
  // Skip incomplete older installs; publish only a fully prepared directory.
  for (let index = 0; ; index += 1) {
    const target = index ? base + '-' + index : base;
    if (!fs.existsSync(target)) {
      if (!stage) return null;
      try {
        fs.renameSync(stage, target);
      } catch (error) {
        if (!fs.existsSync(target)) throw error;
      }
    }
    try {
      return require(path.join(target, 'node_modules', 'playwright-core'));
    } catch (error) {
      if (error.code !== 'MODULE_NOT_FOUND' || (stage && !fs.existsSync(stage))) throw error;
    }
  }
}

async function launchBrowser(chromium, options) {
  const restricted = process.platform === 'darwin' && process.env.CODEX_SANDBOX === 'seatbelt';
  if (restricted && (options.channel || /^(?:Google Chrome(?: .*)?|Chromium|chrome)$/i.test(path.basename(options.executablePath || '')))) {
    throw new Error('Desktop browser unavailable in the macOS sandbox. Use a supported headless shell or host preview.');
  }
  try {
    return await chromium.launch(options);
  } catch (error) {
    if (options.executablePath || options.channel || !/executable doesn't exist/i.test(error.message)) throw error;
    // A desktop channel can abort during macOS application registration.
    if (restricted) throw error;
    const executablePath = chromium.executablePath?.();
    if (executablePath && fs.existsSync(executablePath)) return chromium.launch({ executablePath });
    // Playwright resolves installed channels per OS. An explicit selection is binding.
    for (const channel of ['chrome', 'msedge']) {
      try {
        return await chromium.launch({ channel });
      } catch (channelError) {
        if (!/not found|doesn't exist/i.test(channelError.message)) throw channelError;
      }
    }
    throw error;
  }
}

async function screenshot() {
  const args = process.argv.slice(2);
  if (args.length === 1 && ['--help', '-h'].includes(args[0])) {
    console.log('Usage: node screenshot.mjs [html-path] [output-png]\n'
      + 'Default output: ./result-card.png (in the current task directory).\n'
      + 'Set DARWIN_BROWSER_CHANNEL or DARWIN_BROWSER_EXECUTABLE to use an installed browser.\n'
      + 'DARWIN_BROWSER_EXECUTABLE takes precedence when both are set.');
    return;
  }
  if (args.length > 2 || args.some(arg => arg.startsWith('--'))) {
    throw new Error('Expected at most an HTML path and an output PNG path; use --help.');
  }
  const htmlPath = args[0] ? path.resolve(args[0])
    : fileURLToPath(new URL('../templates/result-card.html', import.meta.url));
  // Template assets are read-only inputs; the default artifact belongs to the task.
  const outputPath = path.resolve(args[1] || 'result-card.png');
  const launchOptions = process.env.DARWIN_BROWSER_EXECUTABLE
    ? { executablePath: process.env.DARWIN_BROWSER_EXECUTABLE }
    : process.env.DARWIN_BROWSER_CHANNEL ? { channel: process.env.DARWIN_BROWSER_CHANNEL } : {};
  const pw = loadPlaywright();
  const browser = await launchBrowser(pw.chromium, launchOptions);
  try {
    const context = await browser.newContext({ viewport: { width: 920, height: 1600 }, deviceScaleFactor: 2 });
    const page = await context.newPage();
    await page.goto(pathToFileURL(htmlPath).href, { waitUntil: 'networkidle' });
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(2000);
    let card = page.locator('.card');
    if (await card.count() !== 1) {
      // The tech/business templates split one report into sections. The gated template uses a single main.
      card = page.locator('body > .container:has(> section.card), body > main[data-source="card-data.json"]');
      if (await card.count() !== 1) throw new Error('无法唯一定位成果卡，请检查 .card 或模板容器。');
    }
    await card.screenshot({ path: outputPath, type: 'png' });
    console.log(`截图完成: ${outputPath}`);
  } finally {
    await browser.close();
  }
}

screenshot().catch(err => {
  console.error('截图失败:', err.message);
  process.exit(1);
});
