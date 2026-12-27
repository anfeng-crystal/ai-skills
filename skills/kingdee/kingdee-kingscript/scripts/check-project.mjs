#!/usr/bin/env node
/** Check the selected TypeScript program without changing its roots or emitting files. */
import { realpathSync, statSync } from 'node:fs';
import { createRequire } from 'node:module';
import { basename, join, relative, resolve, sep } from 'node:path';
import { parseArgs } from 'node:util';
import { hostLongRisks } from './check-host-long.mjs';
import { hostDateMemberRisk, hostDateRisk, missingCommitCallbacks, usesScriptQFilters } from './check-native-bridges.mjs';

const usage = 'node scripts/check-project.mjs --typescript <typescript-dir> --project <tsconfig.json> --sdk <sdk-root> [--check-host-long] [--review-native] [--fail-on-bridge-risk] <script.ts> [more.ts] [required.d.ts]';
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

function check(ts, project, sdk, targets, checkHostLong, reviewNative) {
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
  const hostLongReview = [];
  const nativeReview = [];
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
    function addNativeReview(node, code, method, event, details = {}) {
      const pos = source.getLineAndCharacterOfPosition(node.getStart(source));
      nativeReview.push({ code, file, line: pos.line + 1, column: pos.character + 1, method, event, ...details });
    }
    // Type queries and lazy imports may occur inside another declaration or function.
    function visit(node, event) {
      if (reviewNative) {
        if (ts.isFunctionLike(node)) event = ts.isMethodDeclaration(node) ? node.name.getText() : undefined;
        if (hostDateRisk(ts, program, checker, node)) addNativeReview(node, 'HOST_DATE_ISO_TEXT', 'Date', event);
        if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
          const method = node.expression.name.text;
          if (hostDateMemberRisk(ts, checker, declarations, node.expression.expression, method)) {
            addNativeReview(node, 'HOST_DATE_JS_MEMBER', method, event);
          }
          let code;
          if (method === 'checkPermission' && node.arguments.length === 4) code = 'PERMISSION_DIMENSION';
          if (event === 'afterCreateNewData' && method === 'setValue') code = 'DEFAULT_VALUE';
          if (['beforeBindData', 'afterBindData'].includes(event) &&
              ['setEnable', 'setMustInput', 'setValue'].includes(method)) code = 'BINDING_RULE';
          if (event === 'beforeF7Select' && method === 'addCustomQFilter') code = 'REFERENCE_FILTER';
          // A declared host method does not guarantee a value at every script callback.
          if (method === 'getOperationContext') {
            let expr = node;
            while (ts.isNonNullExpression(expr.parent) || ts.isParenthesizedExpression(expr.parent) ||
                   ts.isAsExpression(expr.parent)) expr = expr.parent;
            const direct = (ts.isPropertyAccessExpression(expr.parent) || ts.isElementAccessExpression(expr.parent))
              && !expr.parent.questionDotToken;
            code = direct ? 'OPERATION_CONTEXT_DEREFERENCE' : 'OPERATION_CONTEXT_SOURCE';
          }
          if (method === 'getDataEntities' && node.expression.expression.kind === ts.SyntaxKind.ThisKeyword) {
            code = 'OPERATION_DATA_SOURCE';
          }
          const transaction = ['lock', 'tryLock', 'unlock', 'addCommitListener'].includes(method);
          const read = ['load', 'loadSingle', 'query', 'queryOne', 'exists'].includes(method);
          const decl = (code || transaction || read) && checker.getResolvedSignature(node)?.declaration;
          if (decl && declarations.has(decl.getSourceFile())) {
            const owner = decl.parent.name?.getText() ?? '';
            if (transaction && owner === 'DLock$') code = method === 'unlock' ? 'LOCK_RELEASE' : 'LOCK_ACQUIRE';
            if (method === 'addCommitListener' && owner.startsWith('TX')) {
              code = 'TRANSACTION_LISTENER';
              if (node.arguments[0]) {
                const missingCallbacks = missingCommitCallbacks(ts, checker, node.arguments[0]);
                if (missingCallbacks.length) {
                  addNativeReview(node, 'TRANSACTION_LISTENER_CALLBACKS', method, event, { missingCallbacks });
                }
              }
            }
            if (read && ['BusinessDataServiceHelper_S', 'QueryServiceHelper_S'].includes(owner)) {
              // loadSingle(pk, entityName) and loadSingle(entityName, filters) have different key positions.
              const index = decl.parameters.findIndex(param => param.name.getText() === 'entityName');
              if (node.arguments[index] && !ts.isStringLiteralLike(node.arguments[index])) code = 'DYNAMIC_ENTITY_READ';
            }
            if (method === 'exists' && owner === 'QueryServiceHelper_S' && node.arguments[1] &&
                usesScriptQFilters(ts, checker, declarations, node.arguments[1])) {
              addNativeReview(node, 'QFILTER_ARRAY_OVERLOAD', method, event);
            }
            if (code) addNativeReview(node, code, method, event,
              code === 'TRANSACTION_LISTENER' ? { requiresCallbackTest: true } : {});
          }
        }
      }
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
      ts.forEachChild(node, child => visit(child, event));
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
    if (checkHostLong) hostLongReview.push(...hostLongRisks(ts, checker, declarations, source));
  }
  return { status: diagnostics.length || issues.length ? 'fail' : 'pass',
           typescript: ts.version, files, issues, diagnostics,
           ...(reviewNative ? { nativeReview } : {}),
           ...(checkHostLong ? { hostLongReview } : {}) };
}

function main() {
  const { values, positionals } = parseArgs({
    options: { project: { type: 'string' }, sdk: { type: 'string' },
               typescript: { type: 'string' }, 'check-host-long': { type: 'boolean' },
               'review-native': { type: 'boolean' }, 'fail-on-bridge-risk': { type: 'boolean' },
               help: { type: 'boolean', short: 'h' } },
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
  const gate = values['fail-on-bridge-risk'];
  const result = check(ts, project, sdk, targets, values['check-host-long'], gate || values['review-native']);
  if (gate && result.nativeReview) {
    // Only concrete bridge hazards affect the opt-in delivery check. Other findings need business evidence.
    const hazards = new Set(['HOST_DATE_JS_MEMBER', 'HOST_DATE_ISO_TEXT', 'QFILTER_ARRAY_OVERLOAD',
      'OPERATION_CONTEXT_DEREFERENCE', 'TRANSACTION_LISTENER_CALLBACKS']);
    for (const {code, file, line, column} of result.nativeReview) {
      if (hazards.has(code)) result.issues.push({code, file, line, column});
    }
    if (result.issues.length) result.status = 'fail';
  }
  console.log(JSON.stringify(result, null, 2));
  process.exitCode = { pass: 0, fail: 1, error: 2 }[result.status];
}

try {
  main();
} catch {
  console.log(JSON.stringify({ status: 'error', error: '检查输入文件、SDK 目录及 TypeScript 编译器兼容性', usage }));
  process.exitCode = 2;
}
