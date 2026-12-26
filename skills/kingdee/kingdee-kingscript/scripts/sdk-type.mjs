#!/usr/bin/env node
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const args = process.argv.slice(2);
const usage = 'Usage: node sdk-type.mjs <type name> | --package <package or module>';
if (args.length === 1 && ['--help', '-h'].includes(args[0])) {
  console.log(usage);
  process.exit(0);
}
const packageMode = args[0] === '--package';
const lookup = packageMode ? args[1] : args[0];
if (!lookup?.trim() || lookup.startsWith('-') || args.length !== (packageMode ? 2 : 1)) {
  console.error(usage);
  process.exit(2);
}
const manifest = packageMode ? 'packages' : 'types';
const dir = process.env.KINGDEE_KINGSCRIPT_MANIFESTS;
const url = dir ? resolve(dir, manifest + '.json') : new URL(`../references/sdk/manifests/${manifest}.json`, import.meta.url);
let records;
try {
  records = JSON.parse(readFileSync(url, 'utf8').replace(/^\uFEFF/, ''));
} catch (error) {
  console.error('无法读取 KingScript 声明清单，请核对 KINGDEE_KINGSCRIPT_MANIFESTS 和 ' + manifest + '.json (' + (error.code || 'JSON') + ')');
  process.exit(2);
}
const matches = packageMode
  ? records.filter(row => row.package === lookup || row.module === lookup)
  : records.filter(row => row.alias === lookup || row.target === lookup || row.type_name === lookup);
console.log(JSON.stringify(matches, null, 2));
process.exitCode = matches.length ? 0 : 1;
