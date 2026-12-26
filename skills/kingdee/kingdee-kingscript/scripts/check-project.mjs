#!/usr/bin/env node
/** Check the selected TypeScript program without changing its roots or emitting files. */
import { realpathSync, statSync } from 'node:fs';
import { createRequire } from 'node:module';
import { basename, join, relative, resolve, sep } from 'node:path';
import { parseArgs } from 'node:util';

const usage = 'node scripts/check-project.mjs --typescript <typescript-dir> --project <tsconfig.json> --sdk <sdk-root> <script.ts> [more.ts] [required.d.ts]';
const sdkModule = /^@(cosmic|constellation)\//;

function input(path, directory = false) {
  if (!path || !path.trim()) throw new Error();
  const file = realpathSync(resolve(path));
  if (directory ? !statSync(file).isDirectory() : !statSync(file).isFile()) throw new Error();
  return file;
}

// Diagnostics can contain source literals or absolute paths. Keep locations and codes only.
function diagnostic(d) {
  const item = { code: d.code };
  if (d.file) {
    item.file = basename(d.file.fileName);
    if (d.start != null) {
      const pos = d.file.getLineAndCharacterOfPosition(d.start);
      item.line = pos.line + 1;
      item.column = pos.character + 1;
    }
  }
  return item;
}

function check(ts, project, sdk, targets) {
  const errors = [];
  const config = ts.getParsedCommandLineOfConfigFile(project, { noEmit: true, noCheck: false }, {
    ...ts.sys, onUnRecoverableConfigFileDiagnostic: d => errors.push(d),
  });
  errors.push(...(config?.errors || []));
  if (!config || errors.length) return { status: 'error', diagnostics: errors.map(diagnostic) };

  // Do not add requested files to rootNames. That would mask an incorrect include/exclude.
  const program = ts.createProgram({
    rootNames: config.fileNames, options: config.options, projectReferences: config.projectReferences,
  });
  const checker = program.getTypeChecker();
  const diagnostics = ts.getPreEmitDiagnostics(program).map(diagnostic);
  const sources = new Map();
  const declarations = new Map();
  for (const source of program.getSourceFiles()) {
    const path = realpathSync(source.fileName);
    sources.set(path, source);
    const local = relative(sdk, path).split(sep).join('/');
    if (source.isDeclarationFile && sdkModule.test(local)) declarations.set(source, local);
  }

  const files = [];
  const issues = [];
  if (!declarations.size) issues.push({ code: 'NO_SDK' });
  for (const path of targets) {
    const source = sources.get(path);
    const local = relative(sdk, path).split(sep).join('/');
    const file = sdkModule.test(local) ? local : basename(path);
    const imports = [];
    files.push({ file, included: Boolean(source), imports });
    if (!source) {
      issues.push({ file, code: 'NOT_INCLUDED' });
      continue;
    }
    if (source.isDeclarationFile) {
      if (!declarations.has(source)) issues.push({ file, code: 'SDK_MISMATCH' });
      continue;
    }
    if (source.checkJsDirective?.enabled === false) issues.push({ file, code: 'NO_CHECK' });
    // Type queries and lazy imports may occur inside another declaration or function.
    function visit(node) {
      let spec;
      if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
        spec = node.moduleSpecifier;
      } else if (ts.isImportEqualsDeclaration(node) && ts.isExternalModuleReference(node.moduleReference)) {
        spec = node.moduleReference.expression;
      } else if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument)) {
        spec = node.argument.literal;
      } else if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword) {
        spec = node.arguments[0];
      }
      if (spec && ts.isStringLiteralLike(spec) && sdkModule.test(spec.text)) checkImport(spec);
      ts.forEachChild(node, visit);
    }
    function checkImport(spec) {
      const locations = checker.getSymbolAtLocation(spec)?.declarations || [];
      const line = source.getLineAndCharacterOfPosition(spec.getStart(source)).line + 1;
      const resolved = new Set(locations.map(d => declarations.get(d.getSourceFile())));
      if (!resolved.size || resolved.has(undefined)) {
        issues.push({ file, line, code: 'SDK_MISMATCH' });
      } else {
        for (const declaration of resolved) imports.push({ line, declaration });
      }
    }
    visit(source);
  }
  return { status: diagnostics.length || issues.length ? 'fail' : 'pass',
           typescript: ts.version, files, issues, diagnostics };
}

function main() {
  const { values, positionals } = parseArgs({
    options: { project: { type: 'string' }, sdk: { type: 'string' },
               typescript: { type: 'string' }, help: { type: 'boolean', short: 'h' } },
    allowPositionals: true,
  });
  if (values.help) return console.log(usage);
  const project = input(values.project);
  const sdk = input(values.sdk, true);
  const targets = positionals.map(p => input(p));
  if (!targets.every(p => p.endsWith('.ts')) || !targets.some(p => !p.endsWith('.d.ts'))) throw new Error();
  // Load only the compiler explicitly selected by the caller, never project scripts or plugins.
  const compiler = input(join(input(values.typescript, true), 'lib', 'typescript.js'));
  const ts = createRequire(import.meta.url)(compiler);
  const probe = ts.createSourceFile('probe.ts', '// @ts-nocheck\n', ts.ScriptTarget.Latest);
  if (probe.checkJsDirective?.enabled !== false) throw new Error();
  const result = check(ts, project, sdk, targets);
  console.log(JSON.stringify(result, null, 2));
  process.exitCode = { pass: 0, fail: 1, error: 2 }[result.status];
}

try {
  main();
} catch {
  console.log(JSON.stringify({ status: 'error', error: '检查输入文件、SDK 目录及 TypeScript 编译器兼容性', usage }));
  process.exitCode = 2;
}
