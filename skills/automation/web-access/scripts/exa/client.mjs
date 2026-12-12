// Keep the SDK out of the installed Skill. Only an Exa request needs it.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";

const require = createRequire(import.meta.url);
const lock = fs.readFileSync(new URL("./package-lock.json", import.meta.url));
const cache = path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"), "ai-skills", "web-access");
const runtime = path.join(cache, createHash("sha256").update(lock).digest("hex").slice(0, 16));

function installed(dir) {
  for (const [name, meta] of Object.entries(JSON.parse(lock).packages)) {
    if (name && JSON.parse(fs.readFileSync(path.join(dir, name, "package.json"))).version !== meta.version) {
      throw new Error("MCP dependency version mismatch");
    }
  }
  return require(path.join(dir, "node_modules/@modelcontextprotocol/client/dist/index.cjs"));
}

export function loadClient() {
  const previous = fs.statSync(runtime, { throwIfNoEntry: false });
  if (previous) {
    try { return installed(runtime); } catch { /* Incomplete cache. */ }
  }
  fs.mkdirSync(cache, { recursive: true, mode: 0o700 });
  const work = fs.mkdtempSync(path.join(cache, "install-"));
  const stage = path.join(work, "new");
  try {
    fs.mkdirSync(stage);
    for (const file of ["package.json", "package-lock.json"]) {
      fs.copyFileSync(new URL(file, import.meta.url), path.join(stage, file));
    }
    // npm only sees fixed install arguments. No query, API keys, project config or lifecycle scripts.
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) =>
      /^(PATH|HOME|USERPROFILE|SYSTEMROOT|APPDATA|LOCALAPPDATA|TEMP|TMP|TMPDIR|npm_config_cache|npm_config_offline)$/i.test(key)));
    const npm = process.platform === "win32"
      ? [process.execPath, path.join(path.dirname(process.execPath), "node_modules/npm/bin/npm-cli.js")]
      : ["npm"];
    execFileSync(npm[0], [...npm.slice(1), "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--prefer-offline",
      "--userconfig=.npmrc", "--fetch-retries=1", "--fetch-retry-mintimeout=1000", "--no-update-notifier"],
      { cwd: stage, env, stdio: "ignore", timeout: 60_000 });
    // Publish a complete tree atomically. Never replace another cold start's winning tree.
    installed(stage);
    if (previous && fs.statSync(runtime, { throwIfNoEntry: false })?.ino === previous.ino) {
      try { fs.renameSync(runtime, path.join(work, "previous")); } catch (error) {
        if (error.code !== "ENOENT") throw error;
      }
    }
    try { fs.renameSync(stage, runtime); } catch (error) {
      if (!fs.existsSync(runtime)) throw error;
    }
    return installed(runtime);
  } finally {
    fs.rmSync(work, { recursive: true, force: true });
  }
}
