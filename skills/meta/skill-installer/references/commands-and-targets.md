# 本地分发入口与目标

执行安装、同步、链接审计或 doctor 前，按任务选择下方入口；不要求运行全部入口。

## 源和目标
- 源目录优先来自 `--source-root`、`AI_SKILLS_HOME`、config 或当前 source tree；不要在 skill 规则里写死某台机器的 home 路径。
- macOS/Linux 使用 symlink；Windows 需要时使用 junction。
- 配置文件在 macOS/Linux 上为 `$XDG_CONFIG_HOME/skill-installer/config.json` 或 `~/.config/skill-installer/config.json`，在 Windows 上为 `%APPDATA%\skill-installer\config.json`。
- 下表的默认目录相对于 `AI_HOST_HOME`（默认为用户 home）。宿主使用不同目录时，可用 `targetDirs.<目标>` 配置绝对路径。默认全量分发跳过不可用的宿主目录。显式指定的已安装宿主缺目录时，按该产品的用户级路径初始化。

| `--tool` 目标及别名 | 默认目录或接入方式 |
| --- | --- |
| `codex` | `.codex/skills` |
| `claude`、`claude-code` | `.claude/skills` |
| `codebuddy` | `.codebuddy/skills` |
| `copilot` | `.copilot/skills` |
| `junie` | `.junie/skills` |
| `agents`、`grok`、`grok-build` | `.agents/skills`，也供支持公共用户目录的 Agent 读取 |
| `hermes` | `skills.external_dirs`，兼容 `.hermes/skills` 下已有的链接 |
| `qoder` | `.qoder/skills` |
| `qoder-cn` | `.qoder-cn/skills` |
| `qoderwork`、`qoder-work` | `.qoderwork/skills` |
| `workbuddy` | `.workbuddy/skills` |
| `trae`、`trae-ide` | `.trae/skills` |
| `trae-cn` | `.trae-cn/skills` |
| `openclaw` | `.openclaw/workspace/skills` |
| `opencode` | `.config/opencode/skills` |
| `antigravity-cli`、`antigravity`、`agy` | `.gemini/antigravity-cli/skills` |
| `antigravity-desktop` | `.gemini/config/plugins/anfeng-active-skills/skills`，用于已有的独立插件目录 |

需要 CLI、Antigravity App 与独立 IDE 共用目录时，将 `targetDirs.antigravity-cli` 设为本机 `.gemini/config/skills` 的绝对路径。其他支持 `.agents/skills` 的 Agent 可复用 `agents` 目标。

## 入口与默认动作

`<skills-root>` 包含 `core/`、`meta/` 等分类目录。仓库检出的 `<active-root>` 是它的父目录，包含 `install.mjs` 和 `scripts/doctor.mjs`。未显式指定源时，按前述优先级核对配置和宿主链接的真实路径。不要把宿主目录或单个 Skill 目录当作分类根。无法唯一定位时再询问。

| 任务 | 入口 | 预览及实际动作 |
| --- | --- | --- |
| 逐目标审计、同步或本地安装 | 当前包的 `bin/skill-installer.mjs` | 默认同步和 `install`、`migrate`、`remove` 无 `--apply` 只预览。用 `--json` 取证 |
| 检出目录内安装 | `<active-root>/install.mjs` | 默认写入。用 `--list` 列举，或 `--dry-run --skip-doctor` 检查链接 |
| 拉取、安装、诊断 | `<active-root>/scripts/sync-and-install.mjs` | 默认执行三步。加 `--no-pull` 跳过拉取。`--dry-run` 仅打印命令，不能证明链接正常 |
| 只读健康诊断 | `<active-root>/scripts/doctor.mjs` | `--source-root` 传检出根。需要目标级证据时另跑包内 CLI |

### 逐目标执行

以下包内命令从当前 Skill 目录运行。把占位符作为单个参数传入，按实际 shell 引用带空格的路径。PowerShell 调用带引号的可执行文件用 `&`。`--skill` 可传唯一短名或分类路径，`--tool` 可重复。裸同步省略 `--skill` 会覆盖全部可分发项并检查托管断链，省略 `--tool` 会选择全部宿主。

```bash
node ./bin/skill-installer.mjs --source-root "<skills-root>" --home "<host-home>" --skill core/demo --tool codex --dry-run --json
node ./bin/skill-installer.mjs --source-root "<skills-root>" --home "<host-home>" --skill core/demo --tool codex --apply --json
```

安装新源时先执行下列预览，核对 `targetRelativePath`、`willSync`、分类与目标配置。该计划不保证宿主无冲突。授权覆盖后将 `--dry-run` 换为 `--apply`。安装后的复核用上面的同步预览，替换为实际分类路径。

```bash
node ./bin/skill-installer.mjs install "<local-skill>" --source-root "<skills-root>" --home "<host-home>" --category auto --tool codex --dry-run --json
```

移动仓库路径后，从新检出目录执行分发。旧路径仍通过目录别名指向同一份源文件时，预检会把对应宿主链接标为 `replace_link`，应用后链接指向新的源路径。不同来源或文件系统上已被替换的目标仍须单独处理。

### 仓库检出目录

```text
<node> <active-root>/install.mjs --source-root <skills-root> --home <host-home> --tool hermes --dry-run --skip-doctor
<node> <active-root>/scripts/sync-and-install.mjs --tool hermes --dry-run
<node> <active-root>/scripts/doctor.mjs --source-root <active-root> --home <host-home>
```

内部 CLI 拒绝同时传入 `--dry-run` 和 `--apply`，参数错误返回退出码 `1`。未知长选项（如 `--dryrun`）和未支持的等号写法（如 `--tool=codex`）在执行前报参数错误；带值选项使用 `--tool codex` 形式，错误只回显参数名。同步、`install`、`remove`、`migrate` 的已识别冲突返回退出码 `2`，包括只读预览；调用方仍须检查 JSON 的具体状态。`remove` 指定白名单外工具时阻塞该批次，不执行链接删除或 `--purge`。

## 移除与上游检查

- `remove` 只解除匹配的托管链接。仅在用户明确要求删源时才预览 `remove <skill> --purge --dry-run --json`，逐一核对 `sourcePath` 后再把 `--dry-run` 换成 `--apply`。清源影响所有使用该源的宿主。短名歧义需给出分类路径。未发现的源不可清除。执行失败先检查源与链接现状。
- 只读检查用 `--check-updates --dry-run --json`，省略预览标记可能写检查时间。`update <分类路径> --dry-run` 预览上游更新，去掉 `--dry-run` 会写入。检查和更新可能访问网络。详见[更新与失败恢复](operations.md)。

## 安装分类
- `--category` 省略时默认 `auto`。
- 匹配优先级：kingdee -> automation -> meta -> core -> tags 派生 -> incoming。
- tag 可派生新分类；无 tag 才进入 `incoming/`。
- `incoming/<skill>` 不参与默认分发；需要人工复核/分类后再同步。
- 内部 CLI 的 `install <source>` 无 `--apply` 只生成安装计划，不写 source tree 或宿主目录。
- `install <source> --apply` 先复制到 source tree 的分类子目录；分类不是 `incoming` 时，再构造并 apply 选定宿主链接；对于 `incoming` 分类，apply 仅完成 source tree 写入，不默认分发。

内部 CLI 接受 Git 源时，clone 使用本次创建的独立临时目录：clone 失败、计划抛错、计划冲突和 dry-run 结束都会清理；可执行的 apply 计划保留该目录至复制与同步结束，再清理。临时目录清理不作用于本地输入源、安装目标或其他临时目录；操作系统拒绝清理时仍会报告错误，不保证强制终止进程后的自动回收。
