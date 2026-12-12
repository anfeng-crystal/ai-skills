#!/usr/bin/env node
import { readFileSync } from 'node:fs';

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
const url = new URL(`../references/sdk/manifests/${manifest}.json`, import.meta.url);
const records = JSON.parse(readFileSync(url, 'utf8').replace(/^\uFEFF/, ''));
const matches = packageMode
  ? records.filter(row => row.package === lookup || row.module === lookup)
  : records.filter(row => row.alias === lookup || row.target === lookup || row.type_name === lookup);
console.log(JSON.stringify(matches, null, 2));
process.exitCode = matches.length ? 0 : 1;
