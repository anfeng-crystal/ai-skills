import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { appendFileSync, copyFileSync, cpSync, mkdirSync, mkdtempSync, rmSync, unlinkSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

const repo = path.resolve(import.meta.dirname, '..');

function fixture(t) {
  const root = mkdtempSync(path.join(os.tmpdir(), 'check-upstream-originals-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  for (const file of ['config/skills-manifest.json', 'scripts/validate-cross-platform.mjs', 'scripts/upstream-originals.mjs']) {
    mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    copyFileSync(path.join(repo, file), path.join(root, file));
  }
  for (const name of ['in-your-own-words', 'sharpen']) {
    const relative = path.join('skills', 'core', name);
    cpSync(path.join(repo, relative), path.join(root, relative), { recursive: true });
  }
  return root;
}

function runValidator(root) {
  return spawnSync(process.execPath, [path.join(root, 'scripts/validate-cross-platform.mjs')], { encoding: 'utf8' });
}

test('accepts both pinned pstack originals with their licences', t => {
  const result = runValidator(fixture(t));
  assert.equal(result.status, 0, result.stdout + result.stderr);
  assert.match(result.stdout, /PASS  in-your-own-words \[upstream original\]/);
  assert.match(result.stdout, /PASS  sharpen \[upstream original\]/);
});

test('accepts manual invocation with comments, multiline UI text and either key order', t => {
  const root = fixture(t);
  const ui = [
    'interface:', '  default_prompt: >-', '    Example only:', '    policy:',
    '      allow_implicit_invocation: true',
  ];
  const policy = ['policy: # manual', '', '  # Keep explicit', '  allow_implicit_invocation: false # boolean'];
  writeFileSync(path.join(root, 'skills/core/sharpen/agents/openai.yaml'), [...ui, ...policy].join('\r\n'));
  writeFileSync(path.join(root, 'skills/core/in-your-own-words/agents/openai.yaml'), [...policy, ...ui].join('\n'));
  const result = runValidator(root);
  assert.equal(result.status, 0, result.stdout + result.stderr);
});

test('reads a direct boolean alongside other keys and keeps quoted UI text opaque', t => {
  const root = fixture(t);
  writeFileSync(path.join(root, 'skills/core/sharpen/agents/openai.yaml'), [
    '---', 'interface:', '  default_prompt: "Example #1:', '    allow_implicit_invocation: true"',
    '"policy":', '  other: false', '  "allow_implicit_invocation":', '    false', '...',
  ].join('\n'));
  writeFileSync(path.join(root, 'skills/core/in-your-own-words/agents/openai.yaml'),
    'interface: { display_name: "Manual" }\npolicy: { allow_implicit_invocation: false }\n');
  const result = runValidator(root);
  assert.equal(result.status, 0, result.stdout + result.stderr);
});

test('a lost policy only fails the affected pinned skill', t => {
  const root = fixture(t);
  const dir = path.join(root, 'skills/core/local');
  mkdirSync(path.join(dir, 'agents'), { recursive: true });
  writeFileSync(path.join(dir, 'SKILL.md'), [
    '---', 'name: local', 'description: Local skill.', '---', '# Local', '> Cross-platform Agent Skill',
  ].join('\n'));
  writeFileSync(path.join(dir, 'agents/openai.yaml'), 'policy:\n  allow_implicit_invocation: true\n');
  unlinkSync(path.join(root, 'skills/core/sharpen/agents/openai.yaml'));
  const result = runValidator(root);
  assert.equal(result.status, 1, result.stdout + result.stderr);
  assert.match(result.stdout, /PASS  local \[multi-platform\]/);
  assert.match(result.stdout, /PASS  in-your-own-words \[upstream original\]/);
  assert.match(result.stdout, /FAIL  sharpen \[upstream original\]/);
  assert.match(result.stdout, /Total: 3  Passed: 2  Failed: 1/);
});

const manual = 'policy:\n  allow_implicit_invocation: false\n';
for (const [label, yaml] of [
  ['missing file', null],
  ['missing policy', 'interface:\n  display_name: "Manual"'],
  ['enabled', 'policy:\n  allow_implicit_invocation: true'],
  ['string instead of boolean', 'policy:\n  allow_implicit_invocation: "false"'],
  ['example inside prompt', 'interface:\n  default_prompt: |\n    policy:\n      allow_implicit_invocation: false'],
  ['wrong parent', 'policy:\n  other: false\ninterface:\n  allow_implicit_invocation: false'],
  ['nested flag', 'policy:\n  other:\n    allow_implicit_invocation: false'],
  ['commented flag', 'policy:\n  # allow_implicit_invocation: false'],
  ['duplicate flag', 'policy:\n  allow_implicit_invocation: false\n  allow_implicit_invocation: true'],
  ['duplicate policy', 'policy:\n  allow_implicit_invocation: true\npolicy:\n  allow_implicit_invocation: false'],
  ['duplicate interface', 'interface:\n  display_name: "A"\ninterface:\n  display_name: "B"\n' + manual],
  ['wrong interface type', 'interface: broken\n' + manual],
  ['unterminated UI text', 'interface:\n  default_prompt: "Open quote\n' + manual],
  ['second document', manual + '---\ninterface:\n  display_name: "Other"'],
]) {
  test(`rejects unsafe manual invocation configuration for both originals: ${label}`, t => {
    const root = fixture(t);
    for (const name of ['sharpen', 'in-your-own-words']) {
      const file = path.join(root, 'skills/core', name, 'agents/openai.yaml');
      if (yaml === null) unlinkSync(file);
      else writeFileSync(file, yaml);
    }
    const result = runValidator(root);
    assert.equal(result.status, 1, result.stdout + result.stderr);
    assert.match(result.stdout, /core\/sharpen\/agents\/openai\.yaml.*policy\.allow_implicit_invocation/);
    assert.match(result.stdout, /core\/in-your-own-words\/agents\/openai\.yaml.*policy\.allow_implicit_invocation/);
    assert.match(result.stdout, /Total: 2  Passed: 0  Failed: 2/);
  });
}

test('reports original and licence changes without rewriting either file', t => {
  const root = fixture(t);
  appendFileSync(path.join(root, 'skills/core/sharpen/SKILL.md'), '\n');
  appendFileSync(path.join(root, 'skills/core/in-your-own-words/LICENSE'), '\n');
  const result = runValidator(root);
  assert.equal(result.status, 1, result.stdout + result.stderr);
  assert.match(result.stdout, /SHA-256 mismatch for core\/sharpen\/SKILL\.md/);
  assert.match(result.stdout, /SHA-256 mismatch for core\/in-your-own-words\/LICENSE/);
});

test('a missing pinned skill still fails when discovery skips its directory', t => {
  const root = fixture(t);
  unlinkSync(path.join(root, 'skills/core/sharpen/SKILL.md'));
  const result = runValidator(root);
  assert.equal(result.status, 1, result.stdout + result.stderr);
  assert.match(result.stdout, /Missing upstream original core\/sharpen\/SKILL\.md/);
});

test('the exception applies only to the registered path', t => {
  const root = fixture(t);
  const dir = path.join(root, 'skills/core/example');
  mkdirSync(path.join(dir, 'agents'), { recursive: true });
  writeFileSync(path.join(dir, 'SKILL.md'), [
    '---', 'name: example', 'description: Example skill.', 'disable-model-invocation: true', '---', '', 'Body.',
  ].join('\n'));
  const result = runValidator(root);
  assert.equal(result.status, 1, result.stdout + result.stderr);
  assert.match(result.stdout, /FAIL  example \[multi-platform\]/);
  assert.match(result.stdout, /Host-specific top-level field "disable-model-invocation"/);
  assert.match(result.stdout, /Missing cross-platform header blockquote/);
  assert.match(result.stdout, /Missing H1 heading/);
});
