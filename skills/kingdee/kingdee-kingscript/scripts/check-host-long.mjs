/** Review numeric handling of selected SDK long values and business identifiers. */
import { basename } from 'node:path';

const numberMethods = new Map([
  ['isSafeInteger', 'HOST_LONG_NUMBER_CHECK'], ['isInteger', 'HOST_LONG_NUMBER_CHECK'],
  ['isFinite', 'HOST_LONG_NUMBER_CHECK'], ['isNaN', 'HOST_LONG_NUMBER_CHECK'],
  ['parseInt', 'HOST_LONG_NUMBER_CAST'], ['parseFloat', 'HOST_LONG_NUMBER_CAST'],
]);
const nativeNumberCalls = new Map([
  ['Number', 'HOST_LONG_NUMBER_CAST'], ['parseInt', 'HOST_LONG_NUMBER_CAST'],
  ['parseFloat', 'HOST_LONG_NUMBER_CAST'], ['isNaN', 'HOST_LONG_NUMBER_CAST'],
  ['isFinite', 'HOST_LONG_NUMBER_CAST'],
]);
const numberAccessors = new Set(['getNumber', 'getBillNo', 'getBillNumber']);
const numberKeys = new Set(['number', 'billno', 'billnumber', 'fnumber', 'fbillno']);
const identityAccessors = new Map([
  ['getCurrUserId', 'user-id'], ['getUserId', 'user-id'], ['getCreatorId', 'user-id'],
  ['getOrgId', 'organization-id'], ['getOrgUnitId', 'organization-id'], ['getLoginOrgId', 'organization-id'],
  ['getPkValue', 'primary-key'], ['getPrimaryKey', 'primary-key'], ['getId', 'object-id'],
]);

export function hostLongRisks(ts, checker, sdkDeclarations, source) {
  const risks = [];
  const summaries = new Map();

  function unwrap(node) {
    while (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) ||
           ts.isTypeAssertionExpression(node) || ts.isNonNullExpression(node) || ts.isSatisfiesExpression(node)) {
      node = node.expression;
    }
    return node;
  }

  function origin(node, parameters, seen = new Set()) {
    node = unwrap(node);
    if (seen.has(node)) return undefined;
    seen.add(node);
    if (ts.isIdentifier(node)) {
      const symbol = checker.getSymbolAtLocation(node);
      if (parameters.has(symbol)) return parameters.get(symbol);
      const declaration = symbol?.valueDeclaration;
      if (declaration && ts.isVariableDeclaration(declaration) && ts.isVariableDeclarationList(declaration.parent) &&
          declaration.parent.flags & ts.NodeFlags.Const && declaration.initializer) {
        return origin(declaration.initializer, parameters, seen);
      }
    }
    if (ts.isCallExpression(node)) return sdkOrigin(node);
  }

  function sdkOrigin(call) {
    const declaration = checker.getResolvedSignature(call)?.declaration;
    const sdk = declaration && sdkDeclarations.get(declaration.getSourceFile());
    const type = declaration?.type;
    if (!sdk || !type || !declaration.name || !ts.isIdentifier(declaration.name)) return undefined;
    const accessor = declaration.name.text;
    const string = type.kind === ts.SyntaxKind.StringKeyword;
    const field = call.arguments[0];
    if (string && (numberAccessors.has(accessor) || accessor === 'getString' &&
        field && ts.isStringLiteralLike(field) && numberKeys.has(field.text.toLowerCase()))) {
      return { category: 'business-number', accessor, sdk, expression: call };
    }
    const long = ts.isTypeReferenceNode(type) && /(^|\.)(long|Long)$/.test(type.typeName.getText());
    const primaryKey = ['getPkValue', 'getPrimaryKey'].includes(accessor);
    if (!long && !primaryKey) return undefined;
    let category = identityAccessors.get(accessor);
    if (!category && accessor === 'getLong' && field && ts.isStringLiteralLike(field)) {
      if (/^(?:id|fid|pk|primarykey)$/i.test(field.text)) category = 'primary-key';
      if (/^(?:user|creator|operator)_?id$/i.test(field.text)) category = 'user-id';
      if (/^(?:org|organization)_?id$/i.test(field.text)) category = 'organization-id';
    }
    return { category: category || 'host-long', accessor, sdk, expression: call };
  }

  function isStandardGlobal(name) {
    return ts.isIdentifier(name) && Boolean(checker.getSymbolAtLocation(name)?.declarations?.some(d =>
      /^lib\..+\.d\.ts$/.test(basename(d.getSourceFile().fileName)) && d.getSourceFile().hasNoDefaultLib));
  }

  function numericUse(node) {
    if (ts.isCallExpression(node) && node.arguments.length) {
      const callee = unwrap(node.expression);
      if (ts.isPropertyAccessExpression(callee) && isStandardGlobal(callee.expression) &&
          callee.expression.text === 'Number') {
        return [numberMethods.get(callee.name.text), [node.arguments[0]]];
      }
      if (isStandardGlobal(callee)) return [nativeNumberCalls.get(callee.text), [node.arguments[0]]];
    }
    if ((ts.isAsExpression(node) || ts.isTypeAssertionExpression(node)) &&
        node.type.kind === ts.SyntaxKind.NumberKeyword) return ['HOST_LONG_NUMBER_ASSERTION', [node.expression]];
    if (ts.isPrefixUnaryExpression(node) &&
        [ts.SyntaxKind.PlusToken, ts.SyntaxKind.MinusToken, ts.SyntaxKind.TildeToken].includes(node.operator)) {
      return ['HOST_LONG_NUMBER_OPERATOR', [node.operand]];
    }
  }

  function forNumericUses(root, parameters, emit) {
    function visit(node) {
      const use = numericUse(node);
      if (use?.[0]) {
        const [code, inputs] = use;
        for (const input of inputs) {
          const from = origin(input, parameters);
          if (from !== undefined) emit(code, node, from);
        }
      }
      ts.forEachChild(node, visit);
    }
    visit(root);
  }

  function summary(declaration) {
    if (summaries.has(declaration)) return summaries.get(declaration);
    const uses = [];
    const parameters = new Map();
    declaration.parameters.forEach((p, i) => {
      if (ts.isIdentifier(p.name) && !p.dotDotDotToken) {
        const symbol = checker.getSymbolAtLocation(p.name);
        if (symbol) parameters.set(symbol, i);
      }
    });
    forNumericUses(declaration.body, parameters, (code, node, index) => {
      uses.push({ code, node, index });
    });
    summaries.set(declaration, uses);
    return uses;
  }

  function position(node) {
    const file = node.getSourceFile();
    const spot = file.getLineAndCharacterOfPosition(node.getStart(file));
    return { file: basename(file.fileName), line: spot.line + 1, column: spot.character + 1 };
  }

  function report(code, use, from, where = use) {
    risks.push({ code, ...position(where), category: from.category, accessor: from.accessor, sdk: from.sdk,
                 origin: position(from.expression), use: position(use) });
  }

  const noParameters = new Map();
  forNumericUses(source, noParameters, report);
  function visitCalls(node) {
    if (ts.isCallExpression(node) && node.arguments.length) {
      const declaration = checker.getResolvedSignature(node)?.declaration;
      if (declaration?.body && !declaration.getSourceFile().isDeclarationFile) {
        const uses = summary(declaration);
        for (const use of uses) {
          const candidate = node.arguments[use.index];
          const from = candidate && origin(candidate, noParameters);
          if (from) report(use.code, use.node, from, candidate);
        }
      }
    }
    ts.forEachChild(node, visitCalls);
  }
  visitCalls(source);
  return risks.sort((a, b) => a.line - b.line || a.column - b.column);
}
