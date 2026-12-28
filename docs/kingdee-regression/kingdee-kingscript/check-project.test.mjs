import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const cli = fileURLToPath(new URL('../../../skills/kingdee/kingdee-kingscript/scripts/check-project.mjs', import.meta.url));
const compiler = resolve(process.env.TYPESCRIPT_ROOT || 'node_modules/typescript');
const plugin = 'import { View } from "@cosmic/demo"; export const value: View = { id: 1 };\n';

function project(t, source = plugin, options = {}, declaration = 'export interface View { id: number; }') {
  const root = mkdtempSync(join(tmpdir(), 'ks project '));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const sdk = join(root, 'sdk');
  const pkg = join(sdk, '@cosmic/demo');
  mkdirSync(pkg, { recursive: true });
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

test('native review distinguishes known bridge risks from typed or unrelated calls', t => {
  const sdk = `
    export interface CommitListener {
      preCommit?(): void; onCommitted?(): void; preRollback?(): void;
      onRollbacked?(): void; onEnded?(rollback: boolean): void;
    }
    declare interface TX_S { addCommitListener(listener: CommitListener): void; }
    export const TX: TX_S;
    export class QFilter { toArray(): QFilter[]; }
    declare interface QueryServiceHelper_S {
      exists(entityName: string, qFilters: QFilter[]): boolean;
      exists(entityName: string, pkId: any): boolean;
    }
    export const QueryServiceHelper: QueryServiceHelper_S;
  `;
  const source = [
    'import { TX, QueryServiceHelper as Query, QFilter } from "@cosmic/demo";',
    'class Partial { onEnded(_rollback: boolean) {} register() { TX.addCommitListener(this); } }',
    'class Complete extends Partial { preCommit() {} onCommitted() {} preRollback() {} onRollbacked() {} }',
    'TX.addCommitListener(new Complete());',
    'declare const day: string;',
    'new Date(day + "T00:00:00Z");',
    'new Date(`${day}T00:00:00+08:00`);',
    'new Date("2000-01-01"); new Date(0);',
    'function local(Date: new (value: string) => unknown) { new Date(day + "T00:00:00Z"); }',
    'const key = new QFilter();',
    'Query.exists("example", [key]);',
    'const filters = [key]; Query.exists("example", filters);',
    'Query.exists("example", key.toArray()); Query.exists("example", 1);',
    'const domain = { exists(_entity: string, _value: QFilter[]) {}, addCommitListener(_value: unknown) {} };',
    'domain.exists("example", [key]); domain.addCommitListener({ onEnded() {} });',
  ].join('\n');
  const result = project(t, source, {}, sdk)('--review-native', 'plugin.ts');
  assert.equal(result.code, 0);
  assert.equal(result.data.status, 'pass');
  const bridge = result.data.nativeReview.filter(item => item.code !== 'TRANSACTION_LISTENER');
  assert.deepEqual(bridge.map(item => [item.code, item.line]), [
    ['TRANSACTION_LISTENER_CALLBACKS', 2], ['HOST_DATE_ISO_TEXT', 6], ['HOST_DATE_ISO_TEXT', 7],
    ['QFILTER_ARRAY_OVERLOAD', 11], ['QFILTER_ARRAY_OVERLOAD', 12],
  ]);
  assert.deepEqual(bridge[0].missingCallbacks, ['preCommit', 'onCommitted', 'preRollback', 'onRollbacked']);
  assert.ok(!JSON.stringify(bridge).includes('T00:00:00'));
});

test('native review warns about JavaScript date members on SDK entity values only', t => {
  const sdk = `
    interface DynamicObject$ { getDate(field: string): Date; }
    export type DynamicObject = DynamicObject$;
  `;
  const source = [
    'import { DynamicObject } from "@cosmic/demo";',
    'declare const entity: DynamicObject;',
    'const candidate = entity.getDate("private-field");',
    'candidate.getFullYear();',
    'entity.getDate("private-field").getUTCMonth();',
    'candidate.getTime();',
    'new Date(candidate.getTime()).getFullYear();',
    'declare const local: { getDate(field: string): Date };',
    'local.getDate("private-field").getFullYear();',
  ].join('\n');
  const result = project(t, source, {}, sdk)('--review-native', 'plugin.ts');
  assert.equal(result.code, 0);
  assert.equal(result.data.status, 'pass');
  assert.deepEqual(result.data.nativeReview.map(item => [item.code, item.line, item.method]), [
    ['HOST_DATE_JS_MEMBER', 4, 'getFullYear'], ['HOST_DATE_JS_MEMBER', 5, 'getUTCMonth'],
  ]);
  assert.ok(!JSON.stringify(result.data).includes('private-field'));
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

test('delivery mode flags host risks, keeps unrelated JS and valid date conversion', t => {
  const sdk = 'export interface DynamicObject$ { getDate(field: string): Date; }';
  const prefix = 'import { DynamicObject$ } from "@cosmic/demo"; declare const record: DynamicObject$; ';
  const before = project(t, prefix + 'record.getDate("businessDate").getFullYear();', {}, sdk);
  const after = project(t, prefix + 'new Date(record.getDate("businessDate").getTime()).getFullYear();', {}, sdk);
  const review = before('--review-native', 'plugin.ts');
  assert.equal(review.code, 0);
  const delivery = before('--fail-on-bridge-risk', 'plugin.ts');
  assert.equal(delivery.code, 1);
  assert.equal(delivery.data.status, 'fail');
  assert.equal(delivery.data.issues[0].code, 'HOST_DATE_JS_MEMBER');
  assert.deepEqual(delivery.data.nativeReview, review.data.nativeReview);
  assert.equal(after('--fail-on-bridge-risk', 'plugin.ts').code, 0);
});

test('a script transaction listener needs callback lifecycle evidence even with all methods', t => {
  const sdk = 'export interface TX_S { addCommitListener(listener: object): void; } export const TX: TX_S;';
  const src = 'import { TX } from "@cosmic/demo"; class Handler { preCommit() {} onCommitted() {} preRollback() {} onRollbacked() {} onEnded() {} } ';
  const run = project(t, src + 'TX.addCommitListener(new Handler());', {}, sdk);
  const {data, code} = run('--fail-on-bridge-risk', 'plugin.ts');
  assert.equal(code, 0);
  assert.equal(data.nativeReview[0].code, 'TRANSACTION_LISTENER');
  assert.equal(data.nativeReview[0].requiresCallbackTest, true);
  const partial = project(t, src + 'TX.addCommitListener({ onEnded() {} });', {}, sdk);
  assert.equal(partial('--fail-on-bridge-risk', 'plugin.ts').code, 1);
});
