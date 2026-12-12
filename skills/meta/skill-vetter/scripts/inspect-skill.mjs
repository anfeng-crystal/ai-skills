#!/usr/bin/env node

/**
 * 对本地 skill 路径做静态风险审查，输出 allow / review_needed / block 建议。
 */

import path from "node:path";

import { HOST_TARGETS, RULES } from "./risk-rules.mjs";
import { resolveSkillTarget, collectFiles, readScanText, BINARY_EXTENSIONS, AGENT_FILES } from "./scan-files.mjs";
import { redactReportPaths, redactSourceText } from "./redaction.mjs";

const usage = "Usage: node scripts/inspect-skill.mjs --path <skill directory or SKILL.md> [--json] [--strict] [--locations-only]";

main().catch((error) => {
  console.error(process.argv.slice(2).includes("--locations-only")
    ? "Inspection failed. Check the arguments and the input directory or SKILL.md."
    : redactSourceText(error instanceof Error ? error.message : String(error)));
  process.exit(1);
});

async function main() {
  const options = parseArgs(process.argv.slice(2));
  if (options.help) {
    console.log(usage + "\nA positional path is also accepted. --strict returns 2 for review_needed or block. Input errors return 1."
      + "\n--locations-only omits absolute roots, frontmatter and source excerpts. Relative filenames remain visible.");
    return;
  }
  if (!options.path) {
    throw new Error(usage);
  }

  const inputPath = path.resolve(options.path);
  const report = await inspectPath(inputPath);
  printReport(redactReportPaths(report, options.locationsOnly), options.json);

  if (options.strict && report.recommendation !== "allow") {
    process.exitCode = 2;
  }
}

function parseArgs(argv) {
  const parsed = {
    path: null,
    json: false,
    strict: false,
    locationsOnly: false,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    switch (token) {
      case "--path": {
        if (parsed.path !== null) throw new Error("Provide only one input path.");
        const value = argv[++index];
        if (!value || value.startsWith("--") || value === "-h") {
          throw new Error("--path requires a path value");
        }
        parsed.path = value;
        break;
      }
      case "--json":
        parsed.json = true;
        break;
      case "--locations-only":
        parsed.locationsOnly = true;
        break;
      case "--strict":
        parsed.strict = true;
        break;
      case "--help":
      case "-h":
        parsed.help = true;
        break;
      default:
        if (!token.startsWith("--") && !parsed.path) {
          parsed.path = token;
        } else {
          throw new Error(`Unknown argument: ${token}`);
        }
        break;
    }
  }

  return parsed;
}

async function inspectPath(inputPath) {
  const target = await resolveSkillTarget(inputPath);
  const { files: discoveredFiles, unscanned } = await collectFiles(target.scanRoot);
  // A known entry can remain readable even when its directory cannot be listed.
  // Include it once so both its cached read result and risk evidence are reported.
  const files = [...new Set([
    ...discoveredFiles,
    ...target.skillRoots.map((root) => path.join(root, "SKILL.md")),
  ])].sort();
  const directoryGaps = [...unscanned, ...(target.discoveryGaps || [])];
  const textCache = new Map();
  const report = {
    scannedAt: new Date().toISOString(),
    inputPath,
    inspectedRoot: target.scanRoot,
    skillRoot: target.skillRoots.length === 1 ? target.skillRoots[0] : null,
    skillRoots: target.skillRoots,
    frontmatter: {
      hasFrontmatter: false,
      name: null,
      description: null,
    },
    skills: [],
    entryFiles: [],
    agentFiles: [],
    binaryArtifacts: [],
    fileSummary: {
      totalFiles: files.length,
      textScanned: 0,
      scriptFiles: 0,
      installScripts: 0,
      readmeFiles: 0,
      skippedBinaryOrLarge: 0,
      unscannedDirectories: new Set(directoryGaps.map((gap) => gap.filePath)).size,
    },
    hostTargetsDetected: [],
    findings: new Map(),
    manualReview: [],
    recommendation: "allow",
    rationale: [],
    networkDbAccess: [],
    filesystemWrites: [],
    destructiveOps: [],
    secretHits: [],
    absolutePathHits: [],
    autoActionHits: [],
  };

  for (const gap of directoryGaps) {
    addFinding(report, {
      severity: "medium",
      category: "unscanned_content",
      file: gap.filePath === target.scanRoot ? "." : relativeFile(target.scanRoot, gap.filePath),
      line: 1,
      match: gap.reason,
      reason: "目录内容或入口发现未完成；需补充审查后才能完成安装前判断。",
    });
  }

  if (target.skillRoots.length > 1) {
    addFinding(report, {
      severity: "medium",
      category: "multiple_skill_roots",
      file: ".",
      line: 1,
      match: redactSourceText(target.skillRoots.map((item) => relativeFile(target.scanRoot, item)).join(", ")),
      reason: "同一输入路径下发现多个 SKILL.md，需要人工确认要安装或审查哪一个宿主 variant。",
    });
    report.manualReview.push("这是一个多宿主 skill bundle；安装前请先确认实际要落到哪个宿主 variant。");
  }

  for (const skillRoot of target.skillRoots) {
    const skillMdPath = path.join(skillRoot, "SKILL.md");
    const result = await readScanText(skillMdPath);
    textCache.set(skillMdPath, result);
    const frontmatter = parseFrontmatter(result.text || "");
    report.skills.push({
      root: skillRoot,
      relativeRoot: relativeFile(target.scanRoot, skillRoot),
      frontmatter,
    });
    report.entryFiles.push(relativeFile(target.scanRoot, skillMdPath));

    if (target.skillRoots.length === 1) {
      report.frontmatter = frontmatter;
    }

    if (!frontmatter.hasFrontmatter) {
      addFinding(report, {
        severity: "medium",
        category: "skill_structure",
        file: relativeFile(target.scanRoot, skillMdPath),
        line: 1,
        match: "SKILL.md",
        reason: "缺少 YAML frontmatter，触发质量和安装识别都需要人工确认。",
      });
      continue;
    }

    if (!frontmatter.name) {
      addFinding(report, {
        severity: "medium",
        category: "skill_structure",
        file: relativeFile(target.scanRoot, skillMdPath),
        line: 1,
        match: "name",
        reason: "frontmatter 缺少 name。",
      });
    }
    if (!frontmatter.description) {
      addFinding(report, {
        severity: "medium",
        category: "skill_structure",
        file: relativeFile(target.scanRoot, skillMdPath),
        line: 1,
        match: "description",
        reason: "frontmatter 缺少 description。",
      });
    }
  }

  for (const filePath of files) {
    const relative = relativeFile(target.scanRoot, filePath);
    const ext = path.extname(filePath).toLowerCase();
    const base = path.basename(filePath).toLowerCase();

    if (base === "readme.md") {
      report.fileSummary.readmeFiles += 1;
    }
    if (AGENT_FILES.has(path.basename(filePath))) {
      report.agentFiles.push(relative);
    }
    if (BINARY_EXTENSIONS.has(ext)) {
      report.binaryArtifacts.push(relative);
    }
    if (isScriptLike(filePath)) {
      report.fileSummary.scriptFiles += 1;
      if (/^(?:install|setup|bootstrap)(?:[-_.]|$)/.test(base) || /(?:^|[\\/])setup[\\/]/i.test(relative)) {
        report.fileSummary.installScripts += 1;
      }
    }

    const result = textCache.get(filePath) || await readScanText(filePath);
    if (result.reason) {
      report.fileSummary.skippedBinaryOrLarge += 1;
      addFinding(report, {
        severity: "medium",
        category: "unscanned_content",
        file: relative,
        line: 1,
        match: result.reason,
        reason: "内容未扫描；需核对该文件及其真实目标后才能完成安装前审查。",
      });
      continue;
    }

    const text = result.text;
    report.fileSummary.textScanned += 1;
    recordHostTargets(report, text);
    scanText(report, relative, text);
  }

  if (report.fileSummary.installScripts > 0) {
    report.manualReview.push("包含 install、setup 或 bootstrap 类脚本，请人工复核安装步骤和宿主目录影响。");
  }
  if (report.fileSummary.readmeFiles > 0) {
    report.manualReview.push("存在 README 或额外说明文档；请确认是否包含安装副作用或环境假设。");
  }
  if (report.hostTargetsDetected.length > 0) {
    report.manualReview.push(`检测到宿主集成痕迹：${report.hostTargetsDetected.join(", ")}。`);
  }

  finalizeRecommendation(report);
  return report;
}

function parseFrontmatter(text) {
  const match = text.replace(/\r\n/g, "\n").match(/^---\n([\s\S]*?)\n---/);
  if (!match) {
    return {
      hasFrontmatter: false,
      name: null,
      description: null,
    };
  }

  const body = match[1];
  return {
    hasFrontmatter: true,
    name: readFrontmatterValue(body, "name"),
    description: readFrontmatterValue(body, "description"),
  };
}

function readFrontmatterValue(body, key) {
  // Keep empty fields on their own line: newline whitespace must never supply
  // another field's value. This remains a scalar excerpt, not a YAML parser.
  const raw = body.match(new RegExp(`^[\\t ]*${key}:[\\t ]*([^\\r\\n]*)$`, "m"))?.[1]?.trim();
  if (!raw) return null;
  const quote = raw[0];
  const value = (quote === '"' || quote === "'") && raw.at(-1) === quote
    ? raw.slice(1, -1).trim()
    : raw;
  return value ? redactSourceText(value) : null;
}

function scanText(report, relative, text) {
  const lines = text.split(/\r?\n/);
  const reference = /(?:^|[\\/])references[\\/].+\.md$/i.test(relative) &&
    !/^(?:SKILL|README|AGENTS|CLAUDE)\.md$/i.test(path.basename(relative));
  const diagnostic = path.basename(relative) === "validation-report.json" && validReport(text);
  const rules = RULES.filter(rule => (!rule.files || rule.files.test(relative))
    && (rule.id !== "auto_action" || shouldCheckAutoAction(relative)));
  let fence = "";
  for (let lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
    const line = lines[lineIndex];
    if (reference) {
      const marker = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/);
      if (marker && !fence) fence = marker[1];
      else if (marker && marker[1].startsWith(fence) && !marker[2].trim()) fence = "";
    }
    for (const rule of rules) {
      if (!rule.regex.test(line) || rule.exclude?.test(line)) continue;
      const example = rule.severity === "critical" && isProhibitedExample(line, reference && !fence, diagnostic);
      addFinding(report, {
        severity: example ? "high" : rule.severity,
        ...(example && { originalSeverity: rule.severity, context: "prohibited_example" }),
        category: rule.category,
        file: relative,
        line: lineIndex + 1,
        match: trimExcerpt(line),
        reason: example ? "仅命中列为禁止项的命令名，原规则为 critical。需核对安装入口和实际调用。" : rule.reason,
      });
    }
  }

  const lowerRelative = relative.toLowerCase();
  if (isTopLevelReadme(lowerRelative)) {
    addFinding(report, {
      severity: "low",
      category: "extra_docs",
      file: relative,
      line: 1,
      match: "README.md",
      reason: "存在 README；请确认是否混入额外安装流程或宿主假设。",
    });
  }
}

function validReport(text) {
  try {
    const value = JSON.parse(text);
    return value !== null && typeof value === "object";
  } catch {
    return false;
  }
}

// Match only a standalone prohibition of a bare command. A filename, a negation
// elsewhere, a path operand or a second instruction cannot soften a finding.
function isProhibitedExample(line, reference, diagnostic) {
  let description;
  if (diagnostic) {
    description = line.match(/^\s*\{?\s*"(?:message|reason|description|note|detail)"\s*:\s*"([^"\\]+)"\s*\}?\s*,?\s*$/)?.[1];
  } else if (reference && !/^(?: {4}|\t)/.test(line)) {
    description = line.trim().replace(/^[-*+]\s+/, "");
  }
  return Boolean(description && /^(?:(?:禁止|严禁|不得|不要)(?:使用|运行|执行)?|(?:do not|never) (?:run|execute))\s*[:：]?\s*(`?)(?:rm -rf|git reset --hard|git checkout --|(?:curl|wget) \| (?:sh|bash))\1[。.]?$/i.test(description));
}

function recordHostTargets(report, text) {
  for (const target of HOST_TARGETS) {
    if (target.pattern.test(text) && !report.hostTargetsDetected.includes(target.name)) {
      report.hostTargetsDetected.push(target.name);
    }
  }
}

function addFinding(report, finding) {
  const dedupeKey = `${finding.category}:${finding.file}:${finding.line}:${finding.match}`;
  if (!report.findings.has(dedupeKey)) report.findings.set(dedupeKey, finding);
}

function finalizeRecommendation(report) {
  report.findings = [...report.findings.values()].sort(compareFindings);
  const severities = report.findings.map((finding) => finding.severity);
  const hasCritical = severities.includes("critical");
  const hasHigh = severities.includes("high");
  const hasMedium = severities.includes("medium");

  if (hasCritical) {
    report.recommendation = "block";
    report.rationale.push("发现 critical 风险，默认不建议继续安装或分发。");
  } else if (hasHigh || hasMedium) {
    report.recommendation = "review_needed";
    report.rationale.push("存在中高风险项，需人工复核后再决定。");
  } else {
    report.recommendation = "allow";
    report.rationale.push("未发现阻断性静态风险，可进入后续安装或分发流程。");
  }

  report.manualReview = Array.from(new Set(report.manualReview));
  report.entryFiles = Array.from(new Set(report.entryFiles)).sort();
  report.agentFiles = Array.from(new Set(report.agentFiles)).sort();
  report.binaryArtifacts = Array.from(new Set(report.binaryArtifacts)).sort();
  report.networkDbAccess = uniqueFindingsByCategory(report.findings, ["network_access", "database_access"]);
  report.filesystemWrites = uniqueFindingsByCategory(report.findings, ["host_integration", "symlink_or_copy", "filesystem_delete"]);
  report.destructiveOps = uniqueFindingsByCategory(report.findings, ["destructive_command", "remote_bootstrap", "filesystem_delete"]);
  report.secretHits = uniqueFindingsByCategory(report.findings, ["secrets_or_auth"]);
  report.absolutePathHits = uniqueFindingsByCategory(report.findings, ["hardcoded_path"]);
  report.autoActionHits = uniqueFindingsByCategory(report.findings, ["auto_action"]);
}

function compareFindings(left, right) {
  const order = { critical: 0, high: 1, medium: 2, low: 3 };
  return (
    order[left.severity] - order[right.severity] ||
    left.file.localeCompare(right.file) ||
    left.line - right.line
  );
}

function printReport(report, json) {
  if (json) {
    console.log(JSON.stringify(report, null, 2));
    return;
  }

  console.log(`Recommendation: ${report.recommendation}`);
  if (report.inspectedRoot) {
    console.log(`Inspected root: ${report.inspectedRoot}`);
    console.log(`Skill root: ${report.skillRoot || "(multiple)"}`);
    console.log(`Skill name: ${report.frontmatter.name || "(missing)"}`);
  }
  console.log(`Host targets: ${report.hostTargetsDetected.join(", ") || "none"}`);
  console.log(`Entry files: ${report.entryFiles.join(", ") || "none"}`);
  console.log(`Agent files: ${report.agentFiles.join(", ") || "none"}`);
  console.log(`Binary artifacts: ${report.binaryArtifacts.join(", ") || "none"}`);
  console.log("Summary:");
  console.log(JSON.stringify(report.fileSummary, null, 2));

  if (report.findings.length === 0) {
    console.log("Findings: none");
  } else {
    console.log("Findings:");
    for (const finding of report.findings) {
      console.log(
        `- [${finding.severity}] ${finding.category} ${finding.file}:${finding.line} -> ${finding.reason}`,
      );
    }
  }

  if (report.manualReview.length > 0) {
    console.log("Manual review:");
    for (const item of report.manualReview) {
      console.log(`- ${item}`);
    }
  }

  if (report.rationale.length > 0) {
    console.log("Rationale:");
    for (const item of report.rationale) {
      console.log(`- ${item}`);
    }
  }
}

function isScriptLike(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  return [".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".bat", ".cmd", ".ps1"].includes(ext);
}

function uniqueFindingsByCategory(findings, categories) {
  return [...new Set(findings
    .filter((finding) => categories.includes(finding.category))
    .map((finding) => `${finding.file}:${finding.line}`))];
}

function shouldCheckAutoAction(relative) {
  const normalized = relative.replace(/\\/g, "/");
  const basename = path.basename(normalized);
  return (
    basename === "SKILL.md" ||
    basename === "AGENTS.md" ||
    basename === "CLAUDE.md" ||
    basename === "openai.yaml" ||
    basename === "install.sh" ||
    normalized === "README.md" ||
    /^[^/]+\/README\.md$/i.test(normalized)
  );
}

function isTopLevelReadme(relative) {
  return relative === "readme.md" || /^[^/]+\/readme\.md$/i.test(relative);
}

function trimExcerpt(line) {
  return redactSourceText(line.trim()).slice(0, 160);
}

function relativeFile(root, filePath) {
  return path.relative(root, filePath) || path.basename(filePath);
}
