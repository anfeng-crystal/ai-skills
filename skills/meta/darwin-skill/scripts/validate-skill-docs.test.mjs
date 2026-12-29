import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

const validator = fileURLToPath(new URL('./validate-skill-docs.py', import.meta.url));
const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');

function run(root, ...args) {
  const r = spawnSync(python, ['-B', validator, '--source-root', root, '--json', ...args], { encoding: 'utf8' });
  assert.ifError(r.error);
  assert.ok(r.stdout, r.stderr);
  return { status: r.status, ...JSON.parse(r.stdout) };
}

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'docs-contract-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const skill = path.join(root, 'meta/demo');
  fs.mkdirSync(path.join(skill, 'scripts'), { recursive: true });
  const marker = path.join(root, 'executed');
  fs.writeFileSync(path.join(skill, 'scripts/query.py'), [
    'import argparse', 'from pathlib import Path', `Path(${JSON.stringify(marker)}).touch()`,
    'parser = argparse.ArgumentParser()', 'parser.add_argument("--input", "-i")',
    'parser.add_argument("--json", action="store_true")', 'parser.add_argument("--limit", nargs="?")',
    'parser.add_argument("--trace", action=argparse.BooleanOptionalAction)', 'parser.parse_args()',
  ].join('\n'));
  fs.mkdirSync(path.join(skill, 'references'));
  fs.writeFileSync(path.join(skill, 'references/a b.md'), '# A\n');
  return { root, marker, write: lines => fs.writeFileSync(path.join(skill, 'SKILL.md'), lines.join('\n')) };
}

test('packaged paths and options are checked without executing example commands or Python modules', t => {
  const f = fixture(t);
  f.write(['[Guide](references/a%20b.md#part)', '```bash',
    'python <skill-root>/scripts/query.py -i "<input file>" \\',
    '  --json > sample.json', 'python scripts/<tool>.py --unknown',
    'python scripts/query.py --typo # expect: unknown_option --typo',
    'python scripts/query.py --input # expect: missing_value --input',
    '```', '```python', 'node scripts/unrelated.mjs', '```']);
  const r = run(f.root);
  assert.equal(r.status, 0, JSON.stringify(r.errors));
  assert.equal(r.summary.links, 1);
  assert.equal(r.summary.option_checks, 3);
  assert.equal(r.summary.templates, 1);
  assert.equal(r.summary.expected_failures, 2);
  assert.equal(fs.existsSync(f.marker), false);
});

test('standalone script check catches executable dependencies without forbidding cross-skill reading', t => {
  const f = fixture(t);
  const sibling = path.join(f.root, 'meta/other');
  fs.mkdirSync(path.join(sibling, 'scripts'), { recursive: true });
  fs.writeFileSync(path.join(sibling, 'SKILL.md'), '# Other');
  fs.writeFileSync(path.join(sibling, 'scripts/run.py'), 'pass');
  f.write(['[Other](../other/SKILL.md)', '[See](../other/scripts/run.py#section)',
    '`python3 ../other/scripts/run.py`', '`python3 scripts/query.py --input ../other/scripts/run.py`',
    '```sh', 'cd ../other', 'python3 scripts/run.py', '```',
    '`python3 <active-root>/' + path.basename(f.root) + '/meta/other/scripts/run.py`',
    '`../other/scripts/run.py`']);
  assert.equal(run(f.root, '--skill', 'demo').status, 0);
  const result = run(f.root, '--skill', 'demo', '--standalone-scripts');
  assert.equal(result.status, 1);
  assert.deepEqual(result.errors.map(e => [e.code, e.line]), [
    ['external_script', 2], ['external_script', 3], ['external_script', 7], ['external_script', 9], ['external_script', 10],
  ]);
  assert.equal(fs.existsSync(f.marker), false);
});

test('broken links, scripts, flags and stale expected failures identify their document line', t => {
  const f = fixture(t);
  f.write(['[Guide](lost.md)', '`scripts/missing.py`', '```sh',
    'node <skill-root>/scripts/lost.mjs', 'python scripts/query.py --oops "<placeholder>"',
    'python scripts/query.py --input --json', 'python scripts/query.py --json # expect: unknown_option --json',
    'python scripts/query.py --typo --extra # expect: unknown_option --typo', '```']);
  const r = run(f.root);
  assert.equal(r.status, 1);
  assert.deepEqual(r.errors.map(e => [e.line, e.code, e.target]), [
    [1, 'missing_link', 'lost.md'], [2, 'missing_resource', 'scripts/missing.py'],
    [4, 'missing_script', '<skill-root>/scripts/lost.mjs'], [5, 'unknown_option', '--oops'],
    [6, 'missing_value', '--input'], [7, 'expected_failure_missing', '--json'], [8, 'unknown_option', '--extra'],
  ]);
  assert.ok(r.errors.every(e => e.file === 'meta/demo/SKILL.md'));
  assert.equal(fs.existsSync(f.marker), false);
});

test('an unknown selected skill fails explicitly', t => {
  const f = fixture(t);
  f.write(['# Demo']);
  const r = run(f.root, '--skill', 'absent');
  assert.equal(r.status, 1);
  assert.equal(r.errors[0].code, 'unknown_skill');
});

test('literal subparser names and flags follow the documented working directory and command', t => {
  const f = fixture(t);
  const script = path.join(f.root, 'meta/demo/scripts/sub.py');
  fs.writeFileSync(script, [
    'import argparse', 'parser = argparse.ArgumentParser()', 'parser.add_argument("--config")',
    'sub = parser.add_subparsers(dest="command")', 'show = sub.add_parser("show", aliases=["s"])',
    'show.add_argument("--brief", action="store_true")', 'edit = sub.add_parser("edit")',
    'edit.add_argument("--input")', 'parser.parse_args()',
  ].join('\n'));
  f.write(['```sh', 'cd <skill-root>/scripts && python sub.py --config "<config>" s --brief',
    'python sub.py retired # expect: unknown_command retired',
    'python sub.py show --input file.json', 'python sub.py edit --input "<input; file>"', '```']);
  const r = run(f.root);
  assert.equal(r.status, 1);
  assert.equal(r.summary.expected_failures, 1);
  assert.equal(r.summary.subcommand_checks, 4);
  assert.deepEqual(r.errors.map(e => [e.line, e.code, e.target]), [[4, 'unknown_option', '--input']]);
});

test('Node switch declarations retain value checks without loading the reviewed script', t => {
  const f = fixture(t);
  fs.writeFileSync(path.join(f.root, 'meta/demo/scripts/review.mjs'), [
    "throw Error('target was executed');", "function parseArgs(argv) {",
    '  for (let index=0; index<argv.length; index++) {', '    switch (argv[index]) {',
    '      case "--path": return argv[++index];', '      case "--strict": return true;',
    '      // case "--from-comment":', '      default: throw Error("Unknown argument");', '    }', '  }', '}',
  ].join('\n'));
  f.write(['```powershell', 'node .\\scripts\\review.mjs --path "<input>" --strict',
    'node .\\scripts\\review.mjs --path --strict # expect: missing_value --path',
    'node .\\scripts\\review.mjs --from-comment # expect: unknown_option --from-comment',
    'node .\\scripts\\review.mjs --path=x # expect: unsupported_assignment --path',
    'node scripts/<tool>.mjs --bad # expect: unknown_option --bad',
    'node scripts/review.mjs --strict # expect: incorrect --strict', '```']);
  const r = run(f.root);
  assert.equal(r.status, 1);
  assert.equal(r.summary.expected_failures, 3);
  assert.deepEqual(r.errors.map(e => [e.line, e.code]), [[6, 'unverifiable_expectation'], [7, 'invalid_expectation']]);
});

test('Node tests and syntax checks check explicit paths without loading them or sharing inline cwd', t => {
  const f = fixture(t);
  fs.writeFileSync(path.join(f.root, 'meta/demo/scripts/present.test.mjs'), "throw Error('never execute me');");
  f.write(['`cd scripts && node --test lost.test.mjs present.test.mjs next.test.mjs`',
    '`node --check scripts/present.test.mjs`', '```sh', 'node -c scripts/absent.js',
    'node --test scripts/*.test.mjs', 'node --test', 'node -e "console.log(1)"', '```']);
  const r = run(f.root);
  assert.equal(r.status, 1);
  assert.equal(r.summary.commands, 3);
  assert.equal(r.summary.path_only, 3);
  assert.equal(r.summary.templates, 1);
  assert.deepEqual(r.errors.map(e => [e.line, e.code, e.target]), [
    [1, 'missing_script', 'lost.test.mjs'], [1, 'missing_script', 'next.test.mjs'],
    [4, 'missing_script', 'scripts/absent.js'],
  ]);
});

test('interpreter switches preserve script diagnostics, argparse arity and exact negative examples', t => {
  const f = fixture(t);
  f.write(['```powershell', 'py -3 scripts\\query.py --input --json',
    'python3 -B -u scripts/query.py --wrong # expect: unknown_option --wrong',
    'python3 -B scripts/query.py --json=false # expect: unsupported_assignment --json',
    'python3 -B scripts/query.py --no-trace=true', 'python3 -B scripts/query.py --json # expect: unknown_option --json',
    'python3 -B scripts/query.py --limit=3 --input="a;b" --json', 'python -m pip check', 'python -c "print(1)"', '```']);
  const r = run(f.root);
  assert.equal(r.status, 1);
  assert.equal(r.summary.option_checks, 6);
  assert.equal(r.summary.expected_failures, 2);
  assert.deepEqual(r.errors.map(e => [e.line, e.code, e.target]), [
    [2, 'missing_value', '--input'], [5, 'unsupported_assignment', '--no-trace'],
    [6, 'expected_failure_missing', '--json'],
  ]);
  assert.equal(fs.existsSync(f.marker), false);
});

test('fixed parser loops share only their own options and retain value checks and aliases', t => {
  const f = fixture(t);
  fs.writeFileSync(path.join(f.root, 'meta/demo/scripts/shared.py'), [
    'import argparse', 'def inspect(query):', '    consume(query)',
    'def main():', '    parser = argparse.ArgumentParser()', '    sub = parser.add_subparsers()',
    '    auth = sub.add_parser("auth")', '    query = sub.add_parser("query", aliases=["q"])',
    '    info = sub.add_parser("info")', '    for command in (auth, query):',
    '        command.add_argument("--config", required=True)',
    '        command.add_argument("--insecure", action="store_true")',
    '    for command in [query, info]:', '        command.add_argument("--verbose", action="store_true")',
    '    query.add_argument("--field", action="append")', '    parser.parse_args()',
  ].join('\n'));
  f.write(['```sh', 'python scripts/shared.py auth --config file --insecure',
    'python scripts/shared.py q --config file --field code --verbose', 'python scripts/shared.py info --verbose',
    'python scripts/shared.py info --config bad', 'python scripts/shared.py auth --verbose',
    'python scripts/shared.py query --config --insecure', 'python scripts/shared.py query --insecure=true',
    'python scripts/shared.py auth --field value', 'python scripts/shared.py query --typo', '```']);
  const r = run(f.root);
  assert.equal(r.status, 1);
  assert.equal(r.summary.option_checks, 9);
  assert.deepEqual(r.errors.map(e => [e.line, e.code, e.target]), [
    [5, 'unknown_option', '--config'], [6, 'unknown_option', '--verbose'],
    [7, 'missing_value', '--config'], [8, 'unsupported_assignment', '--insecure'],
    [9, 'unknown_option', '--field'], [10, 'unknown_option', '--typo'],
  ]);
});

test('loop declarations in other scopes and conditional or computed targets never grant sibling flags', t => {
  const f = fixture(t);
  fs.writeFileSync(path.join(f.root, 'meta/demo/scripts/bounded.py'), [
    'import argparse', 'def other(a, b):', '    for child in (a, b):',
    '        child.add_argument("--foreign")', 'def main():', '    parser = argparse.ArgumentParser()',
    '    sub = parser.add_subparsers()', '    a = sub.add_parser("a")', '    b = sub.add_parser("b")',
    '    for child in (a, b):', '        child.add_argument("--local", action="store_true")',
    '    for child in [a, b]:', '        if child is a:', '            child.add_argument("--conditional")',
    '    for child in (a, choose()):', '        child.add_argument("--computed")',
    '    for child in (a, b):', '        child = a', '        child.add_argument("--reassigned")',
    '    parser.parse_args()',
  ].join('\n'));
  f.write(['```sh', 'python scripts/bounded.py b --local',
    'python scripts/bounded.py b --foreign --conditional --computed --reassigned', '```']);
  const r = run(f.root);
  assert.equal(r.status, 1);
  assert.equal(r.summary.option_checks, 2);
  assert.deepEqual(r.errors.map(e => [e.line, e.code, e.target]), [
    [3, 'unknown_option', '--foreign'], [3, 'unknown_option', '--conditional'],
    [3, 'unknown_option', '--computed'], [3, 'unknown_option', '--reassigned'],
  ]);
});

test('embedded guide resolves its own script and still rejects external commands', t => {
  const f = fixture(t);
  f.write(['# Demo']);
  const dir = path.join(f.root, 'meta/demo/runtime/helper');
  fs.mkdirSync(path.join(dir, 'scripts'), { recursive: true });
  fs.writeFileSync(path.join(dir, 'scripts/local.py'), '# fixture');
  fs.writeFileSync(path.join(f.root, 'external.py'), '# fixture');
  fs.writeFileSync(path.join(dir, 'guide.md'), [
    '```sh', 'python scripts/local.py', 'python scripts/query.py', 'python ../../../../external.py', '```',
  ].join('\n'));
  const result = run(f.root, '--skill', 'demo', '--standalone-scripts');
  assert.deepEqual(result.errors.map(e => e.code), ['missing_script', 'external_script']);
  assert.equal(fs.existsSync(f.marker), false);
});
