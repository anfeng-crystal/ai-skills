import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { browserLaunchOptions, runVisualChecks } from './visual-checks.mjs';
import { smokeTestInteraction } from './interaction-checks.mjs';

async function playwrightOrSkip(t) {
  try { return (await import('playwright')).chromium; }
  catch { t.skip('Playwright is unavailable'); return null; }
}

async function browserOrSkip(t) {
  const chromium = await playwrightOrSkip(t);
  if (!chromium) return null;
  try {
    const browser = await chromium.launch(browserLaunchOptions());
    t.after(() => browser.close());
    return browser;
  } catch { t.skip('Configured browser is unavailable; browser behavior remains unverified'); return null; }
}

test('browser selection is explicit, supports existing host path, and isolates CLI choice', () => {
  assert.deepEqual(browserLaunchOptions({}, {}), { headless: true });
  assert.deepEqual(browserLaunchOptions({}, { WEB_ACCESS_BROWSER_PATH: '/browser path/chrome' }), { headless: true, executablePath: '/browser path/chrome' });
  assert.deepEqual(browserLaunchOptions({}, { HTML_QUALITY_BROWSER_CHANNEL: 'chrome' }), { headless: true, channel: 'chrome' });
  assert.deepEqual(browserLaunchOptions({ browserChannel: 'msedge' }, { WEB_ACCESS_BROWSER_PATH: '/host/chrome' }), { headless: true, channel: 'msedge' });
  assert.deepEqual(browserLaunchOptions({ browserPath: '/chosen/chrome' }, { HTML_QUALITY_BROWSER_CHANNEL: 'chrome' }), { headless: true, executablePath: '/chosen/chrome' });
  assert.throws(() => browserLaunchOptions({ browserPath: '/chrome', browserChannel: 'chrome' }, {}), /不能同时/);
  assert.throws(() => browserLaunchOptions({}, { HTML_QUALITY_BROWSER_PATH: '/chrome', HTML_QUALITY_BROWSER_CHANNEL: 'chrome' }), /不能同时/);
});

test('macOS sandbox reports unavailable desktop checks without launching the app', {skip:process.platform !== 'darwin'}, async t => {
  const old = process.env.CODEX_SANDBOX;
  t.after(() => {
    if (old === undefined) delete process.env.CODEX_SANDBOX;
    else process.env.CODEX_SANDBOX = old;
  });
  process.env.CODEX_SANDBOX = 'seatbelt';
  for (const args of [{browserChannel:'chrome'}, {browserPath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'}]) {
    const findings = [];
    assert.deepEqual(await runVisualChecks(args, findings), {});
    assert.equal(findings[0].code, 'desktop_browser_restricted');
  }
});

test('smoke rejects no-op focus, empty search, existing active and aria-sort states', async (t) => {
  const browser = await browserOrSkip(t);
  if (!browser) return;
  const page = await browser.newPage();
  t.after(() => page.close());
  for (const html of [
    '<button>Does nothing</button>',
    '<input type="search">',
    '<button data-filter-level="all">All</button><button class="active" data-filter-level="high">High</button>',
    '<button>Focus target</button><table><thead><tr><th data-sort="name" aria-sort="ascending">Name</th></tr></thead><tbody><tr><td>Alpha</td></tr></tbody></table>',
  ]) {
    await page.setContent(html);
    assert.equal((await smokeTestInteraction(page)).ok, false, html);
  }
});

test('smoke recognizes CSS filtering, debounce, native details, tab visibility and sorting', async (t) => {
  const browser = await browserOrSkip(t);
  if (!browser) return;
  const page = await browser.newPage();
  t.after(() => page.close());
  const rows = '<table><tbody><tr><td>Alpha</td></tr><tr><td>Beta</td></tr></tbody></table>';
  for (const [html, action] of [
    [`<input type="search" oninput="document.querySelectorAll('tr').forEach(r=>r.style.display='none')">${rows}`, 'search'],
    [`<input type="search" oninput="setTimeout(()=>document.querySelectorAll('tr').forEach(r=>r.style.visibility='hidden'),150)">${rows}`, 'search'],
    ['<details><summary>More</summary><p>Expanded details</p></details>', 'details'],
    ['<button onclick="document.querySelector(\'output\').textContent=\'Done\'">Run</button><output>Ready</output>', 'button'],
    ['<button data-tab="a">A</button><button data-tab="b" onclick="document.querySelectorAll(\'[data-panel]\').forEach(n=>n.style.visibility=n.dataset.panel===\'b\'?\'visible\':\'hidden\')">B</button><div data-panel="a">A panel</div><div data-panel="b" style="visibility:hidden">B panel</div>', 'tab'],
    ['<table><thead><tr><th data-sort="name" onclick="this.setAttribute(\'aria-sort\',\'descending\');document.querySelector(\'tbody\').appendChild(document.querySelector(\'tbody tr\'))">Sort</th></tr></thead><tbody><tr><td>Alpha</td></tr><tr><td>Beta</td></tr></tbody></table>', 'sort'],
  ]) {
    await page.setContent(html);
    assert.deepEqual(await smokeTestInteraction(page), { ok: true, action });
  }
});

test('hidden or disabled search does not prevent a supported visible details action', async (t) => {
  const browser = await browserOrSkip(t);
  if (!browser) return;
  const page = await browser.newPage();
  t.after(() => page.close());
  await page.setContent('<input type="search" hidden><input type="search" disabled><details><summary>More</summary><p>Visible content</p></details>');
  assert.deepEqual(await smokeTestInteraction(page), { ok: true, action: 'details' });
});

async function fakeVisualCase(t, { failViewport, failInteraction, failClose } = {}) {
  const chromium = await playwrightOrSkip(t);
  if (!chromium) return null;
  const out = await fs.mkdtemp(path.join(os.tmpdir(), 'html-partial-'));
  t.after(() => fs.rm(out, { recursive: true, force: true }));
  let contexts = 0;
  let closed = 0;
  let browserClosed = false;
  t.mock.method(chromium, 'launch', async () => ({
    newContext: async (options) => {
      assert.deepEqual(options, { offline: true, serviceWorkers: 'block' });
      const index = contexts++;
      if (index === failViewport) throw new Error('synthetic context failure: private-value');
      let evaluations = 0;
      return {
        route: async () => {}, routeWebSocket: async () => {},
        newPage: async () => ({
          on: (event) => assert.equal(event, 'pageerror'),
          setViewportSize: async () => {}, goto: async () => {},
          evaluate: async () => {
            if (evaluations++ && failInteraction) throw new Error('synthetic interaction error: private-value');
            return { bodyTextLength: 200, mainVisible: true, scrollWidth: 390, clientWidth: 390, interactiveCount: failInteraction ? 1 : 0 };
          },
          locator: () => { throw new Error('synthetic interaction error: private-value'); },
          screenshot: async ({ path: output }) => fs.writeFile(output, Buffer.alloc(2048)),
        }),
        close: async () => { closed += 1; if (failClose) throw new Error('private-value'); },
      };
    },
    close: async () => { browserClosed = true; if (failClose) throw new Error('private-value'); },
  }));
  const findings = [];
  const screenshots = await runVisualChecks({ html: path.join(out, 'synthetic.html'), out }, findings);
  assert.equal(browserClosed, true);
  assert.equal(closed, contexts - (failViewport === undefined ? 0 : 1));
  assert.equal(JSON.stringify(findings).includes('private-value'), false);
  for (const file of Object.values(screenshots)) assert.equal((await fs.stat(file)).size, 2048);
  return { screenshots, findings };
}

test('a failed viewport preserves successful screenshot paths and the other viewport runs', async (t) => {
  for (const failViewport of [0, 1]) {
    await t.test(`viewport ${failViewport}`, async (child) => {
      const result = await fakeVisualCase(child, { failViewport });
      if (!result) return;
      assert.deepEqual(Object.keys(result.screenshots), [failViewport === 0 ? 'mobile' : 'desktop']);
      assert.ok(result.findings.some((entry) => entry.code === `${failViewport === 0 ? 'desktop' : 'mobile'}_visual_check_failed`));
    });
  }
});

test('interaction and cleanup failures retain both initial screenshots and report safe diagnostics', async (t) => {
  const result = await fakeVisualCase(t, { failInteraction: true, failClose: true });
  if (!result) return;
  assert.deepEqual(Object.keys(result.screenshots), ['desktop', 'mobile']);
  assert.equal(result.findings.filter((entry) => entry.code.endsWith('interaction_smoke_failed')).length, 2);
  assert.equal(result.findings.filter((entry) => entry.code.endsWith('close_failed')).length, 3);
});

test('aria-sort changing without a visible effect is insufficient', async (t) => {
  const browser = await browserOrSkip(t);
  if (!browser) return;
  const page = await browser.newPage();
  t.after(() => page.close());
  await page.setContent(`<table><thead><tr><th data-sort onclick="this.setAttribute('aria-sort','ascending')">Sort</th></tr></thead>
    <tbody><tr><td>Beta</td></tr><tr><td>Alpha</td></tr></tbody></table>`);
  assert.equal((await smokeTestInteraction(page)).ok, false);
  assert.equal(await page.locator('th').getAttribute('aria-sort'), 'ascending');
});

test('mobile templates wrap long sources and the dashboard sorts real rows from the keyboard', async (t) => {
  const browser = await browserOrSkip(t);
  if (!browser) return;
  const page = await browser.newPage({ viewport: { width: 390, height: 900 }, offline: true });
  t.after(() => page.close());
  for (const name of ['report', 'result-card', 'dashboard']) {
    const template = await fs.readFile(new URL(`../templates/${name}.html`, import.meta.url), 'utf8');
    const html = template.replaceAll('{{sourceLabel}}', 'long_name_'.repeat(10) + '.csv')
      .replace('{{tableHtml}}', '<table><thead><tr><th data-sort>编号</th></tr></thead><tbody><tr><td>20</td></tr><tr><td>3</td></tr></tbody></table>')
      .replace(/{{\w+}}/g, '示例');
    await page.goto('about:blank');
    await page.setContent(html);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name);
  }
  const header = page.locator('th[data-sort]');
  await header.focus();
  for (const [key, order, rows] of [['Enter', 'ascending', ['3', '20']], ['Space', 'descending', ['20', '3']]]) {
    await page.keyboard.press(key);
    assert.equal(await header.getAttribute('aria-sort'), order);
    assert.deepEqual(await page.locator('tbody td').allInnerTexts(), rows);
  }
});
