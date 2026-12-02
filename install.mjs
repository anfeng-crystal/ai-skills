#!/usr/bin/env node

/**
 * One-line installer for anfeng/skills.
 *
 * Usage:
 *   git clone <skills-repo-url> <checkout-dir>
 *   node <checkout-dir>/install.mjs                    # install all skills
 *   node <checkout-dir>/install.mjs --dry-run          # preview only
 *   node <checkout-dir>/install.mjs --tool claude       # install for Claude Code only
 *   node <checkout-dir>/install.mjs --skill web-access  # install one skill
 *   node <checkout-dir>/install.mjs --list              # list available skills
 */

import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { listSourceSkills } from "./skills/meta/skill-installer/src/sync-links.mjs";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const SKILLS_DIR = path.join(SCRIPT_DIR, "skills");
const BOOTSTRAP = path.join(SCRIPT_DIR, "scripts/bootstrap.mjs");

const args = process.argv.slice(2);

if (args.includes("--help") || args.includes("-h")) {
  printHelp();
  process.exit(0);
}

const dryRun = args.includes("--dry-run");
if (dryRun && args.includes("--apply")) {
  console.error("--dry-run and --apply cannot be used together.");
  process.exit(1);
}

if (args.includes("--list")) {
  await listSkills(resolveSourceRoot(args));
  process.exit(0);
}

// Default to --apply (this is an installer, not a dry-run tool)
// Unless --dry-run is explicitly passed
const bootstrapArgs = args.filter((a) => a !== "--dry-run");
if (!dryRun) {
  bootstrapArgs.push("--apply");
}

const result = spawnSync(process.execPath, [BOOTSTRAP, ...bootstrapArgs], {
  stdio: "inherit",
  cwd: SCRIPT_DIR,
});
process.exit(result.status ?? 1);

function resolveSourceRoot(argv) {
  const index = argv.indexOf("--source-root");
  if (index >= 0 && argv[index + 1] && !argv[index + 1].startsWith("--")) {
    return path.resolve(argv[index + 1]);
  }
  return path.resolve(process.env.AI_SKILLS_HOME || SKILLS_DIR);
}

async function listSkills(skillsRoot) {
  const skills = await listSourceSkills(skillsRoot);
  const byDirectory = new Map();
  for (const skill of skills) {
    const directory = path.posix.dirname(skill);
    const name = path.posix.basename(skill);
    const skillDir = path.join(skillsRoot, skill);
    const hasScripts = existsSync(path.join(skillDir, "scripts")) || existsSync(path.join(skillDir, "bin"));
    const entries = byDirectory.get(directory) ?? [];
    entries.push(hasScripts ? `${name} [script]` : name);
    byDirectory.set(directory, entries);
  }

  console.log(`\nAvailable skills (${skills.length}):\n`);
  for (const [directory, entries] of byDirectory) {
    console.log(`  ${directory}/`);
    for (const entry of entries) {
      console.log(`    ${entry}`);
    }
    console.log();
  }
}

function printHelp() {
  console.log(`Usage:
  node install.mjs [options]

Options:
  --apply            Install skills (default behavior)
  --dry-run          Preview changes without applying
  --source-root <path>
                     Skills source root (default: checkout skills/ or AI_SKILLS_HOME)
  --tool <name>      Install for a specific host tool; repeatable
                     (claude, claude-code, codebuddy, codex, copilot, junie, agents,
                      hermes, qoder, qoder-cn, qoderwork, workbuddy, trae, trae-cn, openclaw, opencode,
                      antigravity, antigravity-cli, agy, antigravity-desktop)
  --skill <name>     Install a specific skill; repeatable
  --list             List all available skills
  --skip-doctor      Skip dependency checks
  --help             Show this help

Examples:
  node install.mjs                          # install all skills
  node install.mjs --dry-run                # preview only
  node install.mjs --tool claude            # Claude Code only
  node install.mjs --tool antigravity-cli   # Antigravity CLI only
  node install.mjs --skill web-access       # one skill
  node install.mjs --skill web-access --skill playwright  # two skills
`);
}
