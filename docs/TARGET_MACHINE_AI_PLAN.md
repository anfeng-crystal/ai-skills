# Target Machine AI Execution Plan

本文件是交给其它机器上的 AI 执行的固定计划。目标机器包括：

- MacBook Air: macOS
- Honor MagicBook Pro 14: Windows 11 native
- Honor MagicBook Pro 14: WSL Ubuntu 24

执行 AI 必须按本计划操作，不要把宿主历史、登录态、token、cookie、浏览器 profile、缓存目录或运行日志从任何机器复制到另一台机器。

## 0. Rules Before Acting

1. 先确认当前运行环境：macOS、Windows PowerShell、或 WSL Ubuntu 24。
2. Windows native 与 WSL Ubuntu 各自 clone、安装，并核查各自的用户配置。
3. WSL 不得使用 `/mnt/c/Users/...` 下的 Windows checkout；WSL 必须 clone 到 Linux home 下的 `~/AI/ai-skills`。
4. 用户级规则由各工具在本机维护。
5. 不迁移以下内容：
   - `~/.codex/auth.json`
   - `~/.codex/*sqlite*`
   - `~/.codex/sessions/`
   - `~/.codex/archived_sessions/`
   - `~/.claude/history.jsonl`
   - `~/.claude/settings.local.json`
   - `~/.claude/file-history/`
   - `~/.claude/sessions/`
   - `~/.gemini/antigravity*/conversations/`
   - `~/.gemini/antigravity*/cache/`
   - `~/.gemini/antigravity*/log/`
   - `.env`、cookies、downloads、responses、browser profiles、`node_modules/`
6. 本计划只安装 Skill；本机私有文件例如 `~/.claude/RTK.md` 不在默认迁移范围内。

## 1. Bootstrap Repository

### macOS and WSL Ubuntu

```bash
mkdir -p ~/AI
if [ -e ~/AI/ai-skills/.git ]; then
  cd ~/AI/ai-skills
  git pull --ff-only origin main
else
  git clone https://github.com/anfeng-crystal/ai-skills.git ~/AI/ai-skills
  cd ~/AI/ai-skills
fi
```

### Windows 11 PowerShell

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\AI" | Out-Null
if (Test-Path "$env:USERPROFILE\AI\ai-skills\.git") {
  Set-Location "$env:USERPROFILE\AI\ai-skills"
  git pull --ff-only origin main
} else {
  git clone https://github.com/anfeng-crystal/ai-skills.git "$env:USERPROFILE\AI\ai-skills"
  Set-Location "$env:USERPROFILE\AI\ai-skills"
}
```

## 2. Install Skills

Pi also discovers the shared `~/.agents/skills` directory natively in the verified `@earendil-works/pi-coding-agent 1.0.0`. Use the existing `agents` install target for shared Skills instead of creating a second copy. Verify discovery against the installed Pi version; use `/reload` in an active Pi session after updating Skills.

### macOS and WSL Ubuntu

```bash
cd ~/AI/ai-skills
node scripts/sync-and-install.mjs
```

### Windows 11 PowerShell

```powershell
Set-Location "$env:USERPROFILE\AI\ai-skills"
node .\scripts\sync-and-install.mjs --home "$env:USERPROFILE"
```

## 3. Configure Local-Only Environment

The target machine owner must configure local paths and secrets. Do not infer or copy them from another machine.

Required only when the target machine needs the related workflows:

- `AI_KNOWLEDGE_ROOT`: required for Kingdee knowledge-backed workflows.
- `YTDLP_COOKIES_FILE`: optional cookie file for download workflows.
- Tool logins, API keys, browser profiles, and cookies: configure manually in each host tool.

If `AI_KNOWLEDGE_ROOT` is not configured, Kingdee knowledge-backed skills may be installed but must be treated as degraded until `doctor` passes with a valid knowledge root.

## 4. Verify

Run the verification commands in the active repo.

### macOS and WSL Ubuntu

```bash
cd ~/AI/ai-skills
npm test
node scripts/validate-cross-platform.mjs
node scripts/doctor.mjs --source-root "$HOME/AI/ai-skills" --home "$HOME"
```

### Windows 11 PowerShell

```powershell
Set-Location "$env:USERPROFILE\AI\ai-skills"
npm test
node .\scripts\validate-cross-platform.mjs
node .\scripts\doctor.mjs --source-root "$env:USERPROFILE\AI\ai-skills" --home "$env:USERPROFILE"
```

Expected result:

- `npm test`: all tests pass.
- `validate-cross-platform`: all skills pass.
- `doctor`: `Overall: ok`.

Warnings about optional tools are acceptable only when the target machine owner confirms those workflows are not needed on that machine.

## 5. Report Back

The executing AI must report:

1. OS and shell used.
2. Active repo path.
3. Current commit: `git rev-parse --short HEAD`.
4. Selected Skill install targets.
5. `npm test` result.
6. `validate-cross-platform` result.
7. `doctor` result and warnings.
8. Any local-only environment variables still missing.

## 6. Rollback

If the target machine has problems after migration:

### macOS and WSL Ubuntu

```bash
cd ~/AI/ai-skills
git checkout <known-good-ref>
node install.mjs
node scripts/doctor.mjs --source-root "$HOME/AI/ai-skills" --home "$HOME"
```

### Windows 11 PowerShell

```powershell
Set-Location "$env:USERPROFILE\AI\ai-skills"
git checkout <known-good-ref>
node .\install.mjs --home "$env:USERPROFILE"
node .\scripts\doctor.mjs --source-root "$env:USERPROFILE\AI\ai-skills" --home "$env:USERPROFILE"
```
