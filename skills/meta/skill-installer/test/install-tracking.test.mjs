import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const cli = fileURLToPath(new URL("../bin/skill-installer.mjs", import.meta.url));
const github = "https://github.com/offline/fixture";
const branch = "release/next";
const skill = "core/demo";
const entry = "---\nname: demo\ndescription: Demo\n---\n";

async function fixture(t, { url = github + ".git", subdir = "packs/example", metadata } = {}) {
  const base = await fs.mkdtemp(path.join(os.tmpdir(), "skill-git-source-"));
  t.after(() => fs.rm(base, { recursive: true, force: true }));
  const upstream = path.join(base, "upstream"), sourceRoot = path.join(base, "library");
  const home = path.join(base, "home"), target = path.join(sourceRoot, skill);
  const dir = path.join(upstream, subdir);
  for (const p of [dir, path.dirname(target), path.join(home, ".codex", "skills")]) {
    await fs.mkdir(p, { recursive: true });
  }
  // Git performs a real shallow clone and ref lookup. Only this fixture's file URL is reachable.
  const rewrite = "url." + pathToFileURL(upstream).href + ".insteadOf";
  const env = {
    PATH: process.env.PATH, SystemRoot: process.env.SystemRoot, HOME: home, USERPROFILE: home,
    XDG_CONFIG_HOME: home, APPDATA: home, TMPDIR: base, TEMP: base, TMP: base,
    GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: path.join(base, "empty-gitconfig"),
    GIT_CONFIG_COUNT: "2", GIT_CONFIG_KEY_0: rewrite, GIT_CONFIG_VALUE_0: url,
    GIT_CONFIG_KEY_1: rewrite, GIT_CONFIG_VALUE_1: github,
    GIT_ALLOW_PROTOCOL: "file", GIT_TERMINAL_PROMPT: "0",
  };
  const git = (...args) => execFileSync("git", ["-C", upstream, ...args], { env, encoding: "utf8" }).trim();
  git("init", "-q", "-b", branch);
  async function publish(text) {
    await fs.writeFile(path.join(dir, "SKILL.md"), text);
    git("add", ".");
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture");
    return git("rev-parse", "HEAD");
  }
  if (metadata) await fs.writeFile(path.join(dir, ".skill-meta.json"), metadata);
  const commit = await publish(entry);
  function run(args, code = 0) {
    const result = spawnSync(process.execPath, [cli, ...args, "--source-root", sourceRoot,
      "--home", home, "--tool", "codex", "--json"], { cwd: base, env, encoding: "utf8", timeout: 15000 });
    assert.equal(result.status, code, result.stderr);
    return code === 1 ? result.stderr : JSON.parse(result.stdout);
  }
  const install = ["install", url, "--category", "core", ...(subdir ? ["--path", subdir] : [])];
  return { base, target, dir, commit, publish, run, install, meta: path.join(target, ".skill-meta.json") };
}

test("Git install records the exact checked-out branch, commit and repository directory for subsequent checks", async t => {
  const f = await fixture(t);
  assert.equal(f.run([...f.install, "--dry-run"]).status, "planned");
  await assert.rejects(fs.lstat(f.target), { code: "ENOENT" });
  assert.equal(f.run([...f.install, "--apply"]).status, "installed");
  const bytes = await fs.readFile(f.meta, "utf8");
  const meta = JSON.parse(bytes);
  assert.deepEqual(meta.source, { type: "git", url: github, branch, path: "packs/example" });
  assert.equal(meta.lastUpstreamHash, f.commit);
  assert.equal(meta.installedBy, "skill-installer");
  assert.equal(bytes.includes(f.base), false);
  await assert.rejects(fs.lstat(path.join(f.dir, ".skill-meta.json")), { code: "ENOENT" });
  const check = () => f.run(["--check-updates", "--dry-run", "--skill", skill]).skills[skill];
  assert.deepEqual(check(), { status: "up_to_date", source: github, hash: f.commit });
  const next = await f.publish(entry + "New version\n");
  assert.deepEqual(check(), { status: "updatable", source: github, localHash: f.commit, upstreamHash: next });
  assert.equal(f.run([...f.install, "--apply"], 2).status, "target_exists");
  assert.equal(await fs.readFile(f.meta, "utf8"), bytes);
  assert.equal(await fs.readFile(path.join(f.target, "SKILL.md"), "utf8"), entry);
});

test("repository root is explicit and special characters in Git subdirectories are URL-encoded", async t => {
  for (const [subdir, expected] of [["", "."], ["a b/Hash#1", "a%20b/Hash%231"]]) {
    const f = await fixture(t, { url: github, subdir });
    assert.equal(f.run([...f.install, "--apply"]).status, "installed");
    assert.deepEqual(JSON.parse(await fs.readFile(f.meta, "utf8")).source,
      { type: "git", url: github, branch, path: expected });
  }
});

test("Git install preserves bundled metadata, and local or unsupported sources gain no tracking file", async t => {
  const metadata = JSON.stringify({ source: { type: "git", url: "https://github.com/offline/original" } });
  const saved = await fixture(t, { metadata });
  assert.equal(saved.run([...saved.install, "--apply"]).status, "installed");
  assert.equal(await fs.readFile(saved.meta, "utf8"), metadata);
  for (const url of ["https://example.invalid/fixture.git", "https://user:synthetic@github.com/offline/fixture.git", null]) {
    const f = await fixture(t, { url: url || github });
    const args = url ? f.install : ["install", f.dir, "--category", "core"];
    assert.equal(f.run([...args, "--apply"]).status, "installed");
    await assert.rejects(fs.lstat(f.meta), { code: "ENOENT" });
  }
});

test("a Git install cannot stage metadata outside its own checkout", async t => {
  const f = await fixture(t);
  const message = f.run(["install", github, "--category", "core", "--path", f.dir, "--apply"], 1);
  assert.match(message, /检出仓库内/);
  await assert.rejects(fs.lstat(path.join(f.dir, ".skill-meta.json")), { code: "ENOENT" });
  await assert.rejects(fs.lstat(f.target), { code: "ENOENT" });
  assert.deepEqual((await fs.readdir(f.base)).filter(name => name.startsWith("skill-installer-install-")), []);
});
