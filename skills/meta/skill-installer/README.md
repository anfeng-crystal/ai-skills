# Skill Linker

Distribute local AI skills to Codex, Claude Code, OpenCode, Grok Build, Junie, Agents, Hermes, qoder, WorkBuddy, Trae, and other supported hosts.

Skill Linker audits the source skill tree first, then creates only safe symlinks for supported tools. It refuses real-path conflicts, external symlink conflicts, and duplicate source names that would map to the same target skill.

## Install

```bash
npx @anfeng1314/skill-installer --help
```

Or install globally:

```bash
npm install -g @anfeng1314/skill-installer
skill-installer --help
```

## Quick Start

Run commands from your skills source root, set `AI_SKILLS_HOME`, or create a config file.

```bash
cd "$AI_SKILLS_HOME"

# Preview all link changes.
npx @anfeng1314/skill-installer --json

# Apply after reviewing the dry-run output.
npx @anfeng1314/skill-installer --apply
```

Sync one skill:

```bash
npx @anfeng1314/skill-installer --skill web-access --apply
```

Sync to selected tools:

```bash
npx @anfeng1314/skill-installer --skill web-access --tool codex --tool claude --apply
```

### Windows PowerShell with Qoder, WorkBuddy and Trae

Run each command **from this package directory** (the directory containing `bin/skill-installer.mjs`). Set `AI_SKILLS_HOME` to the source tree containing the category directories. The three host directories must already exist. Inspect the first command's JSON and the exit status before running the second. Repeat the first command to verify that `wouldChange` is zero and each requested host is present.

```powershell
node ./bin/skill-installer.mjs --dry-run --source-root "$env:AI_SKILLS_HOME" --home "$env:USERPROFILE" --tool qoder --tool workbuddy --tool trae --json
node ./bin/skill-installer.mjs --apply --source-root "$env:AI_SKILLS_HOME" --home "$env:USERPROFILE" --tool qoder --tool workbuddy --tool trae --json
```

If the chosen hosts are installed but their default skill directories are missing, initialize only the directories you intend to use before previewing again.

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.qoder\skills" | Out-Null
New-Item -ItemType Directory -Force "$env:USERPROFILE\.workbuddy\skills" | Out-Null
New-Item -ItemType Directory -Force "$env:USERPROFILE\.trae\skills" | Out-Null
```

If a host uses a different skills directory on the target machine, set `targetDirs` in `%APPDATA%\skill-installer\config.json` instead of editing the package.

## Install Skills

Install skills into the source tree first, then let Skill Linker distribute them. Do not install directly into host tool directories such as `~/.codex/skills` or `%USERPROFILE%\.codex\skills`.

```bash
# Dry-run
npx @anfeng1314/skill-installer install ./my-skill --category meta --json

# Apply after reviewing the target path and sync plan
npx @anfeng1314/skill-installer install ./my-skill --category meta --apply
```

Auto-classify a skill:

```bash
npx @anfeng1314/skill-installer install ./my-skill --category auto --json
```

If auto classification is uncertain, the skill goes to `incoming/<name>` and is not distributed by default.

## Recovering a partial sync

The statuses `installed_sync_incomplete`, `migrated_sync_incomplete` and `updated_sync_incomplete` mean that the source was written. Check the source and each target before retrying. Keep successful links, resolve the reported conflict and preview only the affected Skill and host. Apply that plan and repeat the preview to verify the final links. See [recovery steps](references/operations.md).

## Remove and Restore

Soft removal deletes only managed symlinks. The source skill directory stays in the active tree.

```bash
npx @anfeng1314/skill-installer remove web-access --apply
```

Restore a soft-removed skill by syncing it again:

```bash
npx @anfeng1314/skill-installer --skill web-access --apply
```

Restore only one tool:

```bash
npx @anfeng1314/skill-installer --skill web-access --tool codex --apply
```

Full sync also reports dangling symlinks that point inside the current `sourceRoot`.
With `--apply`, Skill Linker removes only those broken symlinks; real directories,
files, and symlinks that point outside `sourceRoot` are left untouched.

`remove --purge --apply` also deletes the source directory after unlinking. Preview with `remove <skill> --purge --dry-run --json` and verify the exact `sourcePath` first. Use a category path when a short name is ambiguous. After a purge, restore the source from Git or its upstream repository first, then run sync again.

## Hermes

Hermes should discover skills through `skills.external_dirs`. On macOS/Linux this is usually `~/.hermes/config.yaml`:

```yaml
skills:
  external_dirs:
    - /absolute/path/to/skills
```

Skill Linker checks Hermes `external_dirs` and reports local shadow conflicts. It does not create new directory-level symlinks for Hermes. In the default all-tool audit, an unconfigured Hermes host is treated as an optional skipped host. When `--tool hermes` is specified explicitly, missing `external_dirs` is reported as a configuration issue.

## Cross-Platform Configuration

Configuration priority is:

1. CLI flags
2. Environment variables
3. Config file
4. Auto-detection

Supported environment variables:

| Variable | Description |
| --- | --- |
| `AI_SKILLS_HOME` | Source skills root. |
| `AI_HOST_HOME` | Home directory used to derive host tool skill directories. |

Config file locations:

| Platform | Path |
| --- | --- |
| macOS/Linux | `$XDG_CONFIG_HOME/skill-installer/config.json` or `~/.config/skill-installer/config.json` |
| Windows | `%APPDATA%\skill-installer\config.json` |

Example config:

```json
{
  "sourceRoot": "/absolute/path/to/skills",
  "home": "<host-home>",
  "targetDirs": {
    "codex": "<host-home>/.codex/skills"
  },
  "hermesConfigPath": "<host-home>/.hermes/config.yaml"
}
```

PowerShell example:

```powershell
$env:AI_SKILLS_HOME = "<skills-root>"
npx "@anfeng1314/skill-installer" install .\my-skill --category meta --json
```

## Publishing

This package is published as `@anfeng1314/skill-installer`.

Release flow:

```bash
cd <skill-installer-root>
npm version patch
git push origin main --tags
```

Tags matching `skill-installer-v*` are published by GitHub Actions from this package directory. Configure npm Trusted Publishing once for repository `anfeng-crystal/ai-skills` and workflow `publish-skill-installer.yml`.

## Commands

```bash
skill-installer [options]
skill-installer install <local-path-or-git-url> --category <category> [options]
skill-installer remove <skill> [options]
skill-installer diff <skill> [options]
skill-installer update <skill|--all> [options]
skill-installer history [options]
```

Key options:

| Option | Description |
| --- | --- |
| `--source-root <path>` | Source skills root. Defaults to `AI_SKILLS_HOME`, config, or the current source tree. |
| `--home <path>` | Host home. Defaults to `AI_HOST_HOME` or `$HOME`. |
| `--skill <name>` | Skill name or relative path. Repeat or use comma-separated values. |
| `--tool <name>` | `codex`, `claude`, `claude-code`, `codebuddy`, `copilot`, `junie`, `agents`, `grok`, `grok-build`, `hermes`, `qoder`, `qoder-cn`, `qoderwork`, `workbuddy`, `trae`, `trae-cn`, `openclaw`, `opencode`, `antigravity`, `antigravity-cli`, or `antigravity-desktop`. `grok` aliases `agents`. |
| `--category <name>` | `core`, `automation`, `kingdee`, `meta`, `incoming`, or `auto`. |
| `--name <name>` | Override installed skill directory name. |
| `--path <subdir>` | Use a subdirectory inside a Git source. |
| `--apply` | Apply sync, install, migrate or remove plans. These operations default to preview. |
| `--dry-run` | Preview without writing. Use explicitly for `update` and `--check-updates`, which can otherwise change files. |
| `--json` | Print JSON output. |
| `--purge` | Delete source directory after unlinking during `remove`. |

## License

MIT
