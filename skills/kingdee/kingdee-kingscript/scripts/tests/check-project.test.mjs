import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const cli = fileURLToPath(new URL('../check-project.mjs', import.meta.url));
const compiler = resolve(process.env.TYPESCRIPT_ROOT || 'node_modules/typescript');
const plugin = 'import { View } from "@cosmic/demo"; export const value: View = { id: 1 };\n';

function project(t, source = plugin, options = {}) {
  const root = mkdtempSync(join(tmpdir(), 'ks project '));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const sdk = join(root, 'sdk');
  const pkg = join(sdk, '@cosmic/demo');
  mkdirSync(pkg, { recursive: true });
  const declaration = 'export interface View { id: number; }';
  writeFileSync(join(pkg, 'index.d.ts'), declaration);
  writeFileSync(join(root, 'shadow.d.ts'), declaration);
  writeFileSync(join(root, 'ignored.ts'), 'const broken: string = 0;');
  writeFileSync(join(root, 'plugin.ts'), source);
  writeFileSync(join(root, 'base.json'), JSON.stringify({
    compilerOptions: { strict: true, types: [], moduleResolution: 'node', baseUrl: './sdk',
                       incremental: true, ...options },
  }));
  writeFileSync(join(root, 'tsconfig.json'), JSON.stringify({
    extends: './base.json', files: ['plugin.ts', 'sdk/@cosmic/demo/index.d.ts'],
  }));
  return (...files) => {
    const before = readdirSync(root, { recursive: true });
    const result = spawnSync(process.execPath, [cli, '--typescript', compiler,
      '--project', 'tsconfig.json', '--sdk', 'sdk', ...files], { cwd: root, encoding: 'utf8' });
    assert.deepEqual(readdirSync(root, { recursive: true }), before);
    assert.equal(result.stderr, '');
    return { code: result.status, data: JSON.parse(result.stdout) };
  };
}

test('checks a real TypeScript program without emitting files or invoking page or plugin code', t => {
  const run = project(t, plugin + 'throw new Error("must never execute");');
  const result = run('plugin.ts', 'sdk/@cosmic/demo/index.d.ts');
  assert.equal(result.code, 0);
  assert.equal(result.data.status, 'pass');
  assert.equal(result.data.files[0].imports[0].declaration, '@cosmic/demo/index.d.ts');
});

test('a second excluded source or excluded declaration cannot be substituted by another input', t => {
  const result = project(t)('plugin.ts', 'ignored.ts', 'shadow.d.ts');
  assert.equal(result.code, 1);
  assert.deepEqual(result.data.issues.map(i => i.code), ['NOT_INCLUDED', 'NOT_INCLUDED']);
});

test('paths falling back outside the selected SDK fail even when types match', t => {
  const result = project(t, plugin, { paths: { '@cosmic/demo': ['../shadow.d.ts'] } })('plugin.ts');
  assert.equal(result.code, 1);
  assert.equal(result.data.issues[0].code, 'SDK_MISMATCH');
});

test('noCheck cannot skip the real semantic diagnostic, even in an inherited config', t => {
  const result = project(t, plugin + 'const x: number = "private-literal";', { noCheck: true })('plugin.ts');
  assert.equal(result.code, 1);
  assert.ok(result.data.diagnostics.some(d => d.code === 2322 && d.line === 2));
  assert.ok(!JSON.stringify(result.data).includes('private-literal'));
});

test('file-level suppression is explicit, ordinary strings are not directives', t => {
  assert.equal(project(t, '// @ts-nocheck\n' + plugin)('plugin.ts').data.issues[0].code, 'NO_CHECK');
  assert.equal(project(t, plugin + 'const text = "// @ts-nocheck";')('plugin.ts').code, 0);
});

test('invalid input and a declaration-only run are not a passing check', t => {
  const run = project(t);
  for (const file of ['not-there.ts', 'shadow.d.ts', 'base.json']) {
    assert.equal(run(file).code, 2);
  }
});

test('an indirect source is checked even when absent from the config root list', t => {
  const result = project(t, 'import "./ignored";')('plugin.ts', 'ignored.ts');
  assert.equal(result.code, 1);
  assert.equal(result.data.files[1].included, true);
  assert.ok(result.data.diagnostics.some(d => d.file === 'ignored.ts' && d.code === 2322));
  assert.deepEqual(result.data.issues, []);
});

test('nested import types and literal dynamic imports must resolve to the selected SDK', t => {
  const source = [
    'type Item = { view: import("@cosmic/demo").View };',
    'type Module = typeof import("@cosmic/demo");',
    'function lazy() { return import("@cosmic/demo"); }',
    'const text = "import(\'@cosmic/unrelated\')";',
  ].join('\n');
  const options = { target: 'es2020', module: 'commonjs' };
  const good = project(t, source, options)('plugin.ts');
  assert.equal(good.code, 0);
  assert.deepEqual(good.data.files[0].imports, [1, 2, 3].map(line => ({
    line, declaration: '@cosmic/demo/index.d.ts',
  })));
  const shadow = project(t, source, {
    ...options, paths: { '@cosmic/demo': ['../shadow.d.ts'] },
  })('plugin.ts');
  assert.equal(shadow.code, 1);
  assert.deepEqual(shadow.data.diagnostics, []);
  assert.deepEqual(shadow.data.issues, [1, 2, 3].map(line => ({
    file: 'plugin.ts', line, code: 'SDK_MISMATCH',
  })));
});
