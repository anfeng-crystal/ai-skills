import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { lstat, mkdir, mkdtemp, realpath, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { buildPlan, parseArgs } from "./sync-and-install.mjs";

test("parseArgs captures host and install filters", () => {
  const options = parseArgs([
    "--home",
    "/tmp/host-home",
    "--source-root",
    "/tmp/skills root",
    "--tool",
    "codex",
    "--tool",
    "claude",
    "--skill",
    "web-access",
    "--skip-doctor",
    "--no-pull",
  ]);

  assert.equal(options.home, path.resolve("/tmp/host-home"));
  assert.equal(options.sourceRoot, path.resolve("/tmp/skills root"));
  assert.deepEqual(options.tools, ["codex", "claude"]);
  assert.deepEqual(options.skills, ["web-access"]);
  assert.equal(options.runDoctor, false);
  assert.equal(options.pull, false);
});

test("buildPlan runs git pull, install, and doctor in order", () => {
  const plan = buildPlan({
    activeRoot: "/repo/skills/active",
    gitRoot: "/repo",
    home: "/home/anfeng",
    sourceRoot: "/repo/skills",
    tools: ["codex"],
    skills: ["web-access"],
    runDoctor: true,
    pull: true,
  });

  assert.deepEqual(
    plan.commands.map((command) => command.label),
    ["Pull latest skills", "Install skills", "Run doctor"],
  );

  assert.deepEqual(plan.commands[0], {
    label: "Pull latest skills",
    command: "git",
    args: ["pull", "--ff-only"],
    cwd: "/repo",
  });
  assert.equal(plan.commands[1].command, process.execPath);
  assert.deepEqual(plan.commands[1].args, [
    path.join("/repo/skills/active", "install.mjs"),
    "--skip-doctor",
    "--source-root",
    "/repo/skills",
    "--home",
    "/home/anfeng",
    "--tool",
    "codex",
    "--skill",
    "web-access",
  ]);
  assert.equal(plan.commands[1].cwd, "/repo/skills/active");
  assert.equal(plan.commands[2].command, process.execPath);
  assert.deepEqual(plan.commands[2].args, [
    path.join("/repo/skills/active", "scripts/doctor.mjs"),
    "--source-root",
    "/repo/skills/active",
    "--home",
    "/home/anfeng",
  ]);
});

test("buildPlan supports non-mutating dry runs", () => {
  const plan = buildPlan({
    activeRoot: "/repo/skills/active",
    gitRoot: "/repo",
    home: "/home/anfeng",
    sourceRoot: "/repo/skills",
    tools: [],
    skills: [],
    runDoctor: true,
    pull: true,
    dryRun: true,
  });

  assert.equal(plan.dryRun, true);
  assert.deepEqual(
    plan.commands.map((command) => command.label),
    ["Pull latest skills", "Install skills", "Run doctor"],
  );
});

test("buildPlan skips diagnosis when requested", () => {
  const plan = buildPlan({
    activeRoot: "/repo/skills/active",
    gitRoot: "/repo",
    home: "/host",
    sourceRoot: "/repo/skills",
    tools: [],
    skills: [],
    runDoctor: false,
    pull: false,
  });

  assert.deepEqual(plan.commands.map((command) => command.label), ["Install skills"]);
  assert.ok(plan.commands[0].args.includes("--skip-doctor"));
});

test("install lists the same skills it distributes and rejects a preview mixed with apply", async (t) => {
  const root = await mkdtemp(path.join(os.tmpdir(), "skills-install-test-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const sourceRoot = path.join(root, "source");
  const home = path.join(root, "home");
  const targetRoot = path.join(home, ".codex", "skills");
  const installPath = fileURLToPath(new URL("../install.mjs", import.meta.url));

  for (const skill of ["root-example", "core/active-example", "incoming/review-example"]) {
    const directory = path.join(sourceRoot, skill);
    await mkdir(directory, { recursive: true });
    await writeFile(path.join(directory, "SKILL.md"), `---\nname: ${path.basename(skill)}\ndescription: Fixture\n---\n`);
  }
  await mkdir(targetRoot, { recursive: true });

  const runInstall = (...args) => spawnSync(process.execPath, [
    installPath, "--source-root", sourceRoot, "--home", home, "--tool", "codex", "--skip-doctor", ...args,
  ], {
    encoding: "utf8",
    env: { ...process.env, APPDATA: root, XDG_CONFIG_HOME: root },
  });

  const list = runInstall("--list");
  assert.equal(list.status, 0, list.stderr);
  assert.match(list.stdout, /Available skills \(2\)/);
  assert.match(list.stdout, /root-example/);
  assert.match(list.stdout, /active-example/);
  assert.doesNotMatch(list.stdout, /review-example/);

  const mixed = runInstall("--dry-run", "--apply");
  assert.equal(mixed.status, 1);
  assert.match(mixed.stderr, /--dry-run and --apply cannot be used together/);
  await assert.rejects(lstat(path.join(targetRoot, "active-example")), { code: "ENOENT" });

  const applied = runInstall();
  assert.equal(applied.status, 0, applied.stderr);
  assert.equal(await realpath(path.join(targetRoot, "root-example")), await realpath(path.join(sourceRoot, "root-example")));
  assert.equal(await realpath(path.join(targetRoot, "active-example")), await realpath(path.join(sourceRoot, "core", "active-example")));
  await assert.rejects(lstat(path.join(targetRoot, "review-example")), { code: "ENOENT" });
});
