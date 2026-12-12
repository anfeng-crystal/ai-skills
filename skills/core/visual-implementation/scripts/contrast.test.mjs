import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import test from 'node:test';
import { contrast } from './contrast.mjs';

const cli = fileURLToPath(new URL('./contrast.mjs', import.meta.url));
const white = '#FFFFFF';
function run(entry, args, exit) {
  const result = spawnSync(process.execPath, [entry, ...args], { encoding: 'utf8', timeout: 10000 });
  assert.ifError(result.error);
  assert.equal(result.status, exit, result.stderr);
  if (exit === 1) {
    assert.equal(result.stdout, '');
    assert.match(result.stderr, /color|minimum|argument/i);
  } else {
    assert.equal(result.stderr, '');
    assert.notEqual(result.stdout.trim(), '');
  }
  return result.stdout;
}

test('contrast uses unrounded sRGB values and the existing three fields', () => {
  for (const [value, ratio, meets4_5, meets3] of [
    ['#000000', 21, true, true],
    ['#ffffff', 1, false, false],
    ['#81737a', 4.499922485663914, false, true],
    ['#71796F', 4.500034965168871, true, true],
    ['#a39098', 2.9999960214168067, false, false],
    ['#88998F', 3.0000106311470064, false, true],
  ]) {
    const result = contrast(value, white);
    assert.ok(Math.abs(result.ratio - ratio) < 1e-12);
    assert.deepEqual(result, { ratio: result.ratio, meets4_5, meets3 });
    assert.deepEqual(result, contrast(white, value));
  }
});

test('ordinary two-color CLI computes even below both thresholds; module import is silent', () => {
  assert.deepEqual(JSON.parse(run(cli, [white, white], 0)), { ratio: 1, meets4_5: false, meets3: false });
  const imported = spawnSync(process.execPath, ['--input-type=module', '-e', 'import ' + JSON.stringify(pathToFileURL(cli).href)], { encoding: 'utf8' });
  assert.equal(imported.status, 0);
  assert.equal(imported.stdout + imported.stderr, '');
});

for (const [color, threshold, code] of [['#81737A', '4.5', 2], ['#71796F', '4.5', 0], ['#a39098', '3', 2], ['#88998f', '3', 0]]) {
  test(`--minimum ${threshold} reports unrounded result for ${color} with exit ${code}`, () => {
    for (const args of [[color, white, '--minimum', threshold], ['--minimum', threshold, color, white]]) {
      const data = JSON.parse(run(cli, args, code));
      assert.equal(data[threshold === '3' ? 'meets3' : 'meets4_5'], code === 0);
      assert.equal(data.ratio >= Number(threshold), code === 0);
    }
  });
}

test('linked skill paths execute CLI and reject bad colors without an empty success', (t) => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'contrast-'));
  t.after(() => fs.rmSync(tmp, { recursive: true, force: true }));
  const dir = path.join(tmp, 'installed skill');
  fs.symlinkSync(path.resolve(path.dirname(cli), '..'), dir, process.platform === 'win32' ? 'junction' : 'dir');
  const link = path.join(dir, 'scripts', 'contrast.mjs');
  assert.equal(JSON.parse(run(link, ['#000000', white], 0)).ratio, 21);
  assert.equal(JSON.parse(run(link, ['#777777', white, '--minimum', '4.5'], 2)).meets4_5, false);
  run(link, ['#fff', white], 1);
  assert.match(run(link, ['--help'], 0), /--minimum/);
});

test('invalid, ambiguous and transparent inputs are errors, distinct from a valid low ratio', () => {
  for (const args of [[], [white], ['#fff', white], ['#11223344', white], ['#11gg33', white], [white, white, '3'],
    [white, white, '--minimum'], [white, white, '--minimum', '4.5junk'], [white, white, '--minimum', '7'],
    [white, white, '--minimum', '3', '--minimum', '4.5'], [white, white, '--help']]) {
    run(cli, args, 1);
  }
  assert.match(run(cli, ['-h'], 0), /--minimum/);
});
