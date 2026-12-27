const commitCallbacks = ['preCommit', 'onCommitted', 'preRollback', 'onRollbacked', 'onEnded'];
const scriptDateMembers = new Set([
  'getFullYear', 'getMilliseconds', 'getUTCFullYear', 'getUTCMonth', 'getUTCDate', 'getUTCDay',
  'getUTCHours', 'getUTCMinutes', 'getUTCSeconds', 'getUTCMilliseconds', 'toISOString',
]);

function constValue(ts, checker, node) {
  const value = ts.skipOuterExpressions(node);
  if (!ts.isIdentifier(value)) return value;
  const declaration = checker.getSymbolAtLocation(value)?.valueDeclaration;
  if (declaration && ts.isVariableDeclaration(declaration) && declaration.initializer &&
      (declaration.parent.flags & ts.NodeFlags.Const)) {
    return ts.skipOuterExpressions(declaration.initializer);
  }
  return value;
}

function textShape(ts, node) {
  if (ts.isStringLiteralLike(node)) return node.text;
  if (ts.isTemplateExpression(node)) {
    return node.head.text + node.templateSpans.map(span => '?' + span.literal.text).join('');
  }
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    return textShape(ts, node.left) + textShape(ts, node.right);
  }
  return '?';
}

export function hostDateRisk(ts, program, checker, node) {
  if (!ts.isNewExpression(node) || !ts.isIdentifier(node.expression) ||
      node.expression.text !== 'Date' || node.arguments?.length !== 1) return false;
  const definition = checker.getSymbolAtLocation(node.expression)?.valueDeclaration;
  if (!definition || !program.isSourceFileDefaultLibrary(definition.getSourceFile())) return false;
  return /T\d{2}:\d{2}.*(?:Z|[+-]\d{2}:\d{2})$/i.test(textShape(ts, constValue(ts, checker, node.arguments[0])));
}

export function hostDateMemberRisk(ts, checker, declarations, receiver, member) {
  if (!scriptDateMembers.has(member)) return false;
  const value = constValue(ts, checker, receiver);
  if (!ts.isCallExpression(value)) return false;
  // The SDK declares Date, but an entity reads its Java date object across the host bridge.
  const declaration = checker.getResolvedSignature(value)?.declaration;
  return declaration?.name?.getText() === 'getDate' && declaration.parent.name?.getText() === 'DynamicObject$' &&
    declaration.type?.getText() === 'Date' && declarations.has(declaration.getSourceFile());
}

export function usesScriptQFilters(ts, checker, declarations, argument) {
  const value = constValue(ts, checker, argument);
  return ts.isArrayLiteralExpression(value) && value.elements.some(element => {
    const type = checker.getTypeAtLocation(element).getSymbol();
    return type?.name === 'QFilter' && type.declarations?.some(d => declarations.has(d.getSourceFile()));
  });
}

export function missingCommitCallbacks(ts, checker, argument) {
  const value = constValue(ts, checker, argument);
  const type = checker.getTypeAtLocation(value);
  const localClass = type.getSymbol()?.declarations?.some(d => !d.getSourceFile().isDeclarationFile &&
    (ts.isClassDeclaration(d) || ts.isClassExpression(d)));
  // Only inspect concrete script listeners. Java implementations and opaque parameters need runtime evidence.
  if (!ts.isObjectLiteralExpression(value) && !localClass) return [];
  return commitCallbacks.filter(name => {
    const member = type.getProperty(name);
    return !member || !checker.getTypeOfSymbolAtLocation(member, value).getCallSignatures().length;
  });
}
