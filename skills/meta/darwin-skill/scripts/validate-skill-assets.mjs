#!/usr/bin/env node

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_SOURCE_ROOT = path.resolve(SCRIPT_DIR, "../../..");
const CANONICAL_RESULT_FIELDS = [
  "timestamp",
  "commit",
  "skill",
  "prompt_id",
  "baseline_score",
  "old_score",
  "new_score",
  "avg_skill_delta",
  "eval_mode",
  "model_set",
  "status",
  "notes",
];
const LEGACY_RESULT_FIELDS = [
  "timestamp",
  "commit",
  "skill",
  "baseline_score",
  "old_score",
  "new_score",
  "status",
  "dimension",
  "note",
  "eval_mode",
  "model_set",
  "avg_skill_delta",
];
const PROMPT_FIELDS = ["id", "prompt", "expected", "eval_focus", "baseline_risk"];
const TEXT_EXTENSIONS = new Set([
  ".css",
  ".html",
  ".ini",
  ".java",
  ".js",
  ".json",
  ".jsx",
  ".md",
  ".mjs",
  ".properties",
  ".py",
  ".sh",
  ".ts",
  ".tsx",
  ".tsv",
  ".txt",
  ".xml",
  ".yaml",
  ".yml",
]);

main();

function main() {
  const options = parseArgs(process.argv.slice(2));
  if (options.resultsHeader) {
    console.log(CANONICAL_RESULT_FIELDS.join("\t"));
    return;
  }
  const report = buildReport(options);

  if (options.json) {
    console.log(JSON.stringify(report, null, 2));
  } else {
    printReport(report);
  }

  if (!report.ok) {
    process.exitCode = 1;
  }
}

function parseArgs(argv) {
  const parsed = {
    sourceRoot: path.resolve(process.env.AI_SKILLS_HOME || DEFAULT_SOURCE_ROOT),
    json: false,
    strictResults: false,
    includeIncoming: false,
    requireEvalAssets: false,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    switch (token) {
      case "--source-root": {
        const value = argv[++index];
        if (!value || value.startsWith("--") || value === "-h") {
          throw new Error("--source-root requires a path value");
        }
        parsed.sourceRoot = path.resolve(value);
        break;
      }
      case "--json":
        parsed.json = true;
        break;
      case "--results-header":
        parsed.resultsHeader = true;
        break;
      case "--strict-results":
        parsed.strictResults = true;
        break;
      case "--include-incoming":
        parsed.includeIncoming = true;
        break;
      case "--require-eval-assets":
        parsed.requireEvalAssets = true;
        break;
      case "--help":
      case "-h":
        printHelp();
        process.exit(0);
      default:
        throw new Error(`Unknown argument: ${token}`);
    }
  }

  return parsed;
}

function printHelp() {
  console.log(`Usage:
  node skills/meta/darwin-skill/scripts/validate-skill-assets.mjs [options]

Options:
  --source-root <path>   Category root containing <category>/<skill>/SKILL.md (repository: skills/).
                         Defaults to AI_SKILLS_HOME or this script's bundled skills/ directory.
  --json                 Emit JSON.
  --results-header       Print the canonical TSV header without scanning files.
  --strict-results       Reject legacy headers, mismatched skill names and invalid result statuses.
  --include-incoming     Include incoming/ skills in the scan.
  --require-eval-assets  Require every skill to have local test-prompts.json and results.tsv.
  --help                 Show this help.
`);
}

function buildReport(options) {
  const errors = [];
  const warnings = [];
  const skills = findSkills(options.sourceRoot, options.includeIncoming, errors);

  if (skills.length === 0 && errors.length === 0) {
    errors.push({
      code: "no_skills_found",
      message: `No SKILL.md files found under ${options.sourceRoot}`,
    });
  }

  for (const skill of skills) {
    checkEvalAssets(skill, options, errors, warnings);
    checkTriggerCases(skill, errors);
  }

  checkPortableText(options.sourceRoot, options.includeIncoming, errors);

  return {
    ok: errors.length === 0,
    sourceRoot: options.sourceRoot,
    strictResults: options.strictResults,
    requireEvalAssets: options.requireEvalAssets,
    summary: {
      skills: skills.length,
      errors: errors.length,
      warnings: warnings.length,
    },
    errors,
    warnings,
  };
}

function findSkills(sourceRoot, includeIncoming, errors) {
  if (!fs.existsSync(sourceRoot)) return [];

  const skills = [];
  for (const category of readDirectory(sourceRoot, errors).sort()) {
    if (category.startsWith(".")) continue;
    if (!includeIncoming && category === "incoming") continue;

    const categoryDir = path.join(sourceRoot, category);
    if (!isDirectory(categoryDir)) continue;

    for (const name of readDirectory(categoryDir, errors).sort()) {
      const dir = path.join(categoryDir, name);
      const skillPath = path.join(dir, "SKILL.md");
      if (isDirectory(dir) && fs.existsSync(skillPath)) {
        skills.push({ category, name, dir, skillPath });
      }
    }
  }
  return skills;
}

function checkTriggerCases(skill, errors) {
  const file = path.join(skill.dir, "evals", "trigger_eval.json");
  let cases;
  try {
    cases = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (error) {
    if (error.code !== "ENOENT") errors.push(issue(skill, "unreadable_trigger_eval", "Cannot read trigger_eval.json as JSON"));
    return;
  }
  if (!Array.isArray(cases)) {
    errors.push(issue(skill, "invalid_trigger_eval", "Trigger cases must be an array"));
    return;
  }
  const labels = new Map();
  for (const [index, row] of cases.entries()) {
    if (typeof row?.query !== "string" || !row.query.trim() || typeof row.should_trigger !== "boolean") {
      errors.push(issue(skill, "invalid_trigger_case", `Trigger case #${index + 1} requires a query and a boolean label`));
      continue;
    }
    const query = row.query.trim();
    if (labels.has(query) && labels.get(query) !== row.should_trigger) {
      errors.push(issue(skill, "conflicting_trigger_label", `Trigger case #${index + 1} contradicts an earlier label`));
    }
    labels.set(query, row.should_trigger);
  }
  if (new Set(labels.values()).size !== 2) {
    errors.push(issue(skill, "missing_trigger_polarity", "Trigger cases must include both positive and negative examples"));
  }
}

function checkEvalAssets(skill, options, errors, warnings) {
  const promptPath = path.join(skill.dir, "test-prompts.json");
  const resultPath = path.join(skill.dir, "results.tsv");
  const hasPrompt = fs.existsSync(promptPath);
  const hasResult = fs.existsSync(resultPath);

  if (!options.requireEvalAssets && !hasPrompt && !hasResult) {
    return;
  }

  const promptIds = checkPromptAsset(skill, promptPath, hasPrompt, options.requireEvalAssets, errors, warnings);
  checkResultAsset(skill, resultPath, hasResult, options, promptIds, errors, warnings);
}

function checkPromptAsset(skill, file, exists, required, errors, warnings) {
  if (!exists) {
    const target = required ? errors : warnings;
    target.push(issue(skill, "missing_test_prompts", "Missing local test-prompts.json"));
    return;
  }

  let text;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch (error) {
    errors.push(issue(skill, "test_prompts_read_failed", `Cannot read test-prompts.json (${readErrorCode(error)})`));
    return;
  }

  let prompts;
  try {
    prompts = JSON.parse(text);
  } catch {
    // Parser messages can include raw prompt content.
    errors.push(issue(skill, "invalid_test_prompts_json", "test-prompts.json contains invalid JSON"));
    return;
  }

  if (!Array.isArray(prompts) || prompts.length === 0) {
    errors.push(issue(skill, "empty_test_prompts", "test-prompts.json must be a non-empty array"));
    return;
  }

  const seenIds = new Set();
  prompts.forEach((prompt, index) => {
    if (!prompt || typeof prompt !== "object" || Array.isArray(prompt)) {
      errors.push(issue(skill, "invalid_prompt_entry", `Prompt #${index + 1} must be an object`));
      return;
    }

    for (const field of PROMPT_FIELDS) {
      if (typeof prompt[field] !== "string" || prompt[field].trim() === "") {
        errors.push(issue(skill, "missing_prompt_field", `Prompt #${index + 1} missing ${field}`));
      }
    }

    if (typeof prompt.id === "string") {
      if (seenIds.has(prompt.id)) {
        errors.push(issue(skill, "duplicate_prompt_id", `Prompt #${index + 1} repeats an earlier id`));
      }
      seenIds.add(prompt.id);
    }
  });
  return seenIds;
}

function checkResultAsset(skill, file, exists, options, promptIds, errors, warnings) {
  if (!exists) {
    const target = options.requireEvalAssets ? errors : warnings;
    target.push(issue(skill, "missing_results", "Missing local results.tsv"));
    return;
  }

  let text;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch (error) {
    errors.push(issue(skill, "results_read_failed", `Cannot read results.tsv (${readErrorCode(error)})`));
    return;
  }
  const lines = text.split(/\r?\n/).filter((line) => line.trim() !== "");
  if (lines.length < 2) {
    errors.push(issue(skill, "empty_results", "results.tsv must contain a header and at least one data row"));
    return;
  }

  const headers = lines[0].split("\t");
  if (new Set(headers).size !== headers.length) {
    errors.push(issue(skill, "duplicate_results_header", "results.tsv contains duplicate column names"));
    return;
  }
  const resultMode = classifyResultHeader(headers);
  if (resultMode === "unknown") {
    errors.push(issue(skill, "unsupported_results_header", "Unsupported results.tsv header"));
    return;
  }

  if (resultMode !== "canonical") {
    const target = options.strictResults ? errors : warnings;
    target.push(issue(skill, "legacy_results_header", `Non-canonical results.tsv header: ${resultMode}`));
  }

  const evalModeIndex = headers.indexOf("eval_mode");
  for (let index = 1; index < lines.length; index += 1) {
    const values = lines[index].split("\t");
    if (values.length !== headers.length) {
      errors.push(issue(skill, "results_column_mismatch", `Row ${index + 1} has ${values.length} columns; expected ${headers.length}`));
      continue;
    }

    if (resultMode === "canonical") {
      for (const field of CANONICAL_RESULT_FIELDS) {
        const fieldIndex = headers.indexOf(field);
        if (fieldIndex < 0 || values[fieldIndex].trim() === "") {
          errors.push(issue(skill, "empty_result_field", `Row ${index + 1} missing ${field}`));
        }
      }
      const promptId = values[headers.indexOf("prompt_id")];
      if (promptId.trim() && promptIds && !promptIds.has(promptId)) {
        errors.push(issue(skill, "unknown_result_prompt", `Row ${index + 1} prompt_id is not declared in test-prompts.json`));
      }
      // A per-skill prompt id can also exist in another skill's results.
      const target = options.strictResults ? errors : warnings;
      const name = values[headers.indexOf("skill")];
      const status = values[headers.indexOf("status")];
      if (name.trim() && name !== skill.name) {
        target.push(issue(skill, "unexpected_result_skill", `Row ${index + 1} skill does not match its directory`));
      }
      if (status.trim() && !["baseline", "keep", "revert"].includes(status)) {
        target.push(issue(skill, "invalid_result_status", `Row ${index + 1} status must be baseline, keep or revert`));
      }
    }

    if (evalModeIndex >= 0 && !["dry_run", "full_test"].includes(values[evalModeIndex])) {
      errors.push(issue(skill, "invalid_eval_mode", `Row ${index + 1} eval_mode must be dry_run or full_test`));
    }
  }
}

function classifyResultHeader(headers) {
  if (containsAll(headers, CANONICAL_RESULT_FIELDS)) return "canonical";
  if (containsAll(headers, LEGACY_RESULT_FIELDS)) return "legacy";
  if (headers.includes("skill") && headers.includes("eval_mode") && (headers.includes("notes") || headers.includes("note"))) {
    return "custom";
  }
  return "unknown";
}

function checkPortableText(sourceRoot, includeIncoming, errors) {
  const forbidden = buildForbiddenPatterns();
  for (const file of walkTextFiles(sourceRoot, errors, includeIncoming)) {
    let text;
    try {
      text = fs.readFileSync(file, "utf8");
    } catch (error) {
      errors.push({
        skill: null,
        path: file,
        code: "text_read_failed",
        message: `Cannot check portable text (${readErrorCode(error)})`,
      });
      continue;
    }
    for (const pattern of forbidden) {
      const match = text.match(pattern.re);
      if (match) {
        errors.push({
          skill: null,
          path: file,
          code: "non_portable_text",
          message: `Matched ${pattern.name}: ${match[0]}`,
        });
      }
    }
  }
}

function readErrorCode(error) {
  // Code shape alone is insufficient: an arbitrary exception can embed source data.
  return typeof error?.code === "string" && Object.hasOwn(os.constants.errno, error.code) ? error.code : "UNKNOWN";
}

function buildForbiddenPatterns() {
  const patterns = [
    { name: "example_user_home", re: /\/Users\/(?:anfeng|you)\b/g },
    { name: "linux_home_literal", re: /\/home\/[^/\s]+/g },
    { name: "windows_user_home_literal", re: /C:\\Users\\/gi },
    { name: "tilde_ai_skills", re: /~[\\/]+AI[\\/]+skills/g },
    { name: "old_active_root", re: /AI[\\/]+skills[\\/]+active|skills[\\/]+active/g },
    { name: "old_active_words", re: new RegExp(["active" + " skills", "active " + "目录", "active " + "源"].join("|"), "gi") },
  ];

  const home = process.env.HOME || process.env.USERPROFILE;
  if (home) {
    patterns.push({ name: "current_host_home", re: new RegExp(escapeRegExp(path.normalize(home)), "g") });
  }

  return patterns;
}

function* walkTextFiles(root, errors, includeIncoming = true) {
  if (!fs.existsSync(root)) return;
  for (const entry of readDirectory(root, errors, { withFileTypes: true })) {
    if (entry.name.startsWith(".") || entry.name === "node_modules") continue;
    // Only the source-root incoming tree is opt-in; nested resource names are ordinary paths.
    if (!includeIncoming && entry.name === "incoming" && entry.isDirectory()) continue;

    const fullPath = path.join(root, entry.name);
    if (entry.isDirectory()) {
      yield* walkTextFiles(fullPath, errors);
    } else if (entry.isFile() && TEXT_EXTENSIONS.has(path.extname(entry.name))) {
      yield fullPath;
    }
  }
}

function readDirectory(directory, errors, options) {
  try {
    return fs.readdirSync(directory, options);
  } catch (error) {
    errors.push({
      skill: null,
      path: directory,
      code: "directory_read_failed",
      message: `Cannot scan directory (${readErrorCode(error)})`,
    });
    return [];
  }
}

function containsAll(values, required) {
  return required.every((field) => values.includes(field));
}

function isDirectory(target) {
  try {
    return fs.statSync(target).isDirectory();
  } catch {
    return false;
  }
}

function issue(skill, code, message) {
  return {
    skill: `${skill.category}/${skill.name}`,
    path: skill.dir,
    code,
    message,
  };
}

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function printReport(report) {
  console.log(`Skill asset validation: ${report.ok ? "PASS" : "FAIL"}`);
  console.log(`Source root: ${report.sourceRoot}`);
  console.log(`Skills: ${report.summary.skills}  Errors: ${report.summary.errors}  Warnings: ${report.summary.warnings}`);

  if (report.errors.length > 0) {
    console.log("\nErrors:");
    for (const item of report.errors) {
      console.log(`  - ${formatIssue(item)}`);
    }
  }

  if (report.warnings.length > 0) {
    console.log("\nWarnings:");
    for (const item of report.warnings) {
      console.log(`  - ${formatIssue(item)}`);
    }
  }
}

function formatIssue(item) {
  const scope = item.skill || item.path;
  return `${scope}: ${item.code}: ${item.message}`;
}
