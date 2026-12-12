import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { loadCategoryNames } from "./config.mjs";
import { buildPlan, applyPlan, listSourceSkills, resolveTools } from "./sync-links.mjs";
import { copyInstallSource } from "./install-copy.mjs";
import { parseSourceUrl, recordSource } from "./meta.mjs";

const execFileAsync = promisify(execFile);

export async function buildInstallPlan(options) {
  const prepared = await prepareInstallSource(options);
  let retainForApply = false;
  try {
    const sourceSkillDir = options.path
      ? path.resolve(prepared.rootPath, options.path)
      : prepared.rootPath;
    const skillMdPath = path.join(sourceSkillDir, "SKILL.md");
    const frontmatter = await readSkillFrontmatter(skillMdPath);

    if (!frontmatter.exists) {
      return installResult(options, prepared, {
        ok: false,
        status: "invalid_source",
        reason: "skill_md_missing",
        sourceSkillDir,
      });
    }

    const skillName = kebabCase(options.name || frontmatter.name || path.basename(sourceSkillDir));
    const category = await resolveCategory(options.category, frontmatter, options.sourceRoot);
    const targetRelativePath = path.posix.join(category, skillName);
    const targetPath = path.join(options.sourceRoot, ...targetRelativePath.split("/"));
    const targetExists = await pathExists(targetPath);
    const collidingSkills = await findCollidingSkills(options.sourceRoot, skillName, targetRelativePath);
    const willSync = category !== "incoming";

    const plan = installResult(options, prepared, {
      ok: !targetExists && collidingSkills.length === 0,
      status: targetExists
        ? "target_exists"
        : collidingSkills.length > 0
          ? "source_name_collision"
          : category === "incoming"
            ? "needs_review"
            : "planned",
      reason: targetExists
        ? "target_directory_exists"
        : collidingSkills.length > 0
          ? "multiple_source_skills_share_target_name"
          : category === "incoming"
            ? "incoming_not_synced"
            : "ready_to_install",
      sourceSkillDir,
      skillName,
      category,
      targetRelativePath,
      targetPath,
      targetExists,
      collidingSkills,
      willSync,
      plannedSyncSkill: willSync ? targetRelativePath : null,
      frontmatter,
    });
    if (options.apply && plan.ok && prepared.type === "git") {
      await stageGitSource(prepared, sourceSkillDir);
    }
    // Only an applicable plan transfers ownership of the clone to apply.
    retainForApply = Boolean(options.apply && plan.ok);
    return plan;
  } finally {
    if (prepared.cleanupPath && !retainForApply) {
      await fs.rm(prepared.cleanupPath, { recursive: true, force: true });
    }
  }
}

async function stageGitSource(prepared, skillDir) {
  // Only canonical HTTPS GitHub repositories have a supported raw-content endpoint.
  const source = parseSourceUrl(prepared.input);
  if (source?.type !== "git" || source.url !== prepared.input || source.path !== null) return;
  const relative = path.relative(await fs.realpath(prepared.rootPath), await fs.realpath(skillDir));
  if (path.isAbsolute(relative) || relative === ".." || relative.startsWith(".." + path.sep)) {
    throw new Error("错误：Git Skill 目录须位于检出仓库内");
  }
  if (await pathExists(path.join(skillDir, ".skill-meta.json"))) return;

  // Read the actual checkout, never a second lookup of a moving remote branch.
  const git = async (...args) => (await execFileAsync("git", ["-C", prepared.rootPath, ...args])).stdout.trim();
  const ref = await git("rev-parse", "--symbolic-full-name", "HEAD");
  if (!ref.startsWith("refs/heads/")) return;
  const hash = await git("rev-parse", "--verify", "HEAD");
  source.url = source.url.replace(/\.git$/, "");
  source.branch = ref.slice("refs/heads/".length);
  source.path = relative.split(path.sep).map(encodeURIComponent).join("/") || ".";
  // Stage in the private clone so the same exclusive-copy and cleanup rules cover metadata.
  await recordSource(skillDir, source, hash);
}

async function findCollidingSkills(sourceRoot, skillName, targetRelativePath) {
  const skills = await listSourceSkills(sourceRoot, { includeExcluded: true });
  return skills.filter((skill) => path.posix.basename(skill) === skillName && skill !== targetRelativePath);
}

export async function applyInstallPlan(plan) {
  try {
    if (!plan.ok || plan.status === "target_exists" || !plan.sourceSkillDir || !plan.targetPath) {
      return {
        ...plan,
        applied: false,
      };
    }

    const copied = await copyInstallSource(plan.sourceSkillDir, plan.targetPath);
    if (!copied.ok) return { ...plan, ...copied };

    let syncPlan = null;
    let syncVerification = null;
    let syncError = null;
    if (plan.willSync) {
      const syncOptions = { ...plan.options, skills: [plan.targetRelativePath] };
      try {
        syncPlan = await buildPlan(syncOptions);
        await applyPlan(syncPlan.records);
        syncVerification = await buildPlan(syncOptions);
      } catch (error) {
        syncError = { code: error.code || null, message: error.message };
      }
    }

    const syncComplete = !plan.willSync || (!syncError && syncVerification.records.every(
      (record) => ["already_linked", "managed_via_external_dir", "optional_host_unavailable"].includes(record.status),
    ));
    return {
      ...plan,
      ok: syncComplete,
      status: syncComplete ? "installed" : "installed_sync_incomplete",
      reason: !syncComplete ? "source_installed_host_sync_incomplete"
        : plan.willSync ? "installed_and_synced" : "installed_to_incoming",
      targetExists: true,
      applied: true,
      sourceInstalled: true,
      synced: plan.willSync && syncComplete,
      syncPlan,
      syncVerification,
      syncError,
    };
  } finally {
    if (plan.cleanupPath) {
      await fs.rm(plan.cleanupPath, { recursive: true, force: true });
    }
  }
}

async function prepareInstallSource(options) {
  if (!options.installSource) {
    throw new Error("错误：install 子命令需要指定本地路径或 Git URL");
  }

  if (isGitUrl(options.installSource)) {
    const tempRoot = await fs.mkdtemp(path.join(os.tmpdir(), "skill-installer-install-"));
    const clonePath = path.join(tempRoot, "repo");
    try {
      await execFileAsync("git", ["clone", "--depth", "1", options.installSource, clonePath]);
    } catch (error) {
      await fs.rm(tempRoot, { recursive: true, force: true });
      throw error;
    }
    return {
      input: options.installSource,
      type: "git",
      rootPath: clonePath,
      cleanupPath: tempRoot,
    };
  }

  return {
    input: options.installSource,
    type: "local",
    rootPath: path.resolve(options.installSource),
    cleanupPath: null,
  };
}

function installResult(options, prepared, fields) {
  return {
    sourceRoot: options.sourceRoot,
    home: options.home,
    command: "install",
    applied: false,
    options: sanitizeOptions(options),
    input: prepared.input,
    inputType: prepared.type,
    cleanupPath: prepared.cleanupPath,
    ...fields,
  };
}

function sanitizeOptions(options) {
  // The plan is printed as JSON. Keep only the routing data used by this install.
  const targets = resolveTools(options.tools || [], options.home, options.config);
  const targetDirs = Object.fromEntries(targets
    .filter(tool => !tool.invalid && options.config?.targetDirs?.[tool.name])
    .map(tool => [tool.name, tool.root]));
  const hermes = targets.find(tool => tool.name === "hermes");
  return {
    config: {
      targetDirs,
      hermesConfigPath: hermes && options.config?.hermesConfigPath ? hermes.hermesConfigPath : null,
    },
    sourceRoot: options.sourceRoot,
    home: options.home,
    skills: options.skills || [],
    tools: options.tools || [],
    category: options.category,
    name: options.name,
    path: options.path,
  };
}

export async function resolveCategory(category, frontmatter, sourceRoot) {
  if (!category) {
    category = "auto";
  }

  if (category !== "auto") {
    const validNames = await loadCategoryNames(sourceRoot);
    if (!validNames.has(category)) {
      throw new Error(`错误：未知 category: ${category}`);
    }
    return category;
  }

  const text = [
    frontmatter.name,
    frontmatter.description,
    ...(Array.isArray(frontmatter.tags) ? frontmatter.tags : []),
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  if (/(金蝶|苍穹|kingdee|cosmic|bos|元数据|sdk)/i.test(text)) return "kingdee";
  if (/(playwright|browser|web-access|e2e|automation|data|spreadsheet|document|deploy|ci|cd|pipeline|发布|部署|monitor|log|trace|observ|监控|日志|database|sql|query|数据|查询)/i.test(text)) return "automation";
  if (/(darwin|meta|linker|vetter|multi-agent|search|cleanup|neat|tidy|sanitiz|清理|洁癖|knowledge|docs|memory|sync|文档|记忆)/i.test(text)) return "meta";
  if (/(explain|review|fix|implement|clarify|core|security|auth|login|鉴权|安全|frontend|ui|ux|css|design|界面|设计|lint|format|prettier|eslint|格式|test|spec|jest|vitest|测试)/i.test(text)) return "core";

  // 从 tags 派生新分类名
  if (Array.isArray(frontmatter.tags) && frontmatter.tags.length > 0) {
    return kebabCase(frontmatter.tags[0]);
  }

  return "incoming";
}

async function readSkillFrontmatter(skillMdPath) {
  try {
    const content = await fs.readFile(skillMdPath, "utf8");
    return {
      exists: true,
      ...parseFrontmatter(content),
    };
  } catch {
    return { exists: false };
  }
}

function parseFrontmatter(content) {
  if (!content.startsWith("---")) {
    return {};
  }

  const end = content.indexOf("\n---", 3);
  if (end === -1) {
    return {};
  }

  const values = {};
  for (const rawLine of content.slice(3, end).split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;

    const match = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/);
    if (!match) continue;

    const [, key, rawValue] = match;
    values[key] = parseScalar(rawValue);
  }

  return values;
}

function parseScalar(value) {
  const trimmed = value.trim();
  if (trimmed.startsWith("[") && trimmed.endsWith("]")) {
    return trimmed
      .slice(1, -1)
      .split(",")
      .map((item) => normalizeScalar(item))
      .filter(Boolean);
  }
  return normalizeScalar(trimmed);
}

function normalizeScalar(value) {
  return String(value).trim().replace(/^['"]|['"]$/g, "");
}

function kebabCase(value) {
  return String(value)
    .trim()
    .replace(/([a-z0-9])([A-Z])/g, "$1-$2")
    .replace(/[^A-Za-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .toLowerCase();
}

function isGitUrl(value) {
  return /^(https?:\/\/|git@|ssh:\/\/).+\.git(?:#.+)?$/.test(value) || /^https:\/\/github\.com\/[^/]+\/[^/]+(?:\.git)?$/.test(value);
}

async function pathExists(targetPath) {
  try {
    await fs.lstat(targetPath);
    return true;
  } catch {
    return false;
  }
}
