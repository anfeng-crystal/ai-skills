# AI Skills / 通用 AI 技能库

本仓库的 `skills/` 是跨 Agent 共用的技能源：新建和维护技能改这里，宿主目录只接收安装结果。上层工作区通过 Git 子模块锁定版本；已有子模块的机器按工作区锁定的 revision 更新，不另拉一份覆盖。

This repo is the shared skill source for supported agents on Windows, macOS and Linux. A parent workspace may pin it as a Git submodule; host install directories are not the source of truth.

[金蝶开发与测试](skills/kingdee/README.md)按交付结果选入口。从原生规则设计到实际首页和菜单验收，各阶段有独立入口。[独立插件](https://github.com/anfeng-crystal/kingdee-dev/releases) 合并元数据分析与变更，提供 DEV 与生产共用的原生 CLI 和本地 ZIP 样式对照。[npm 使用说明](https://www.npmjs.com/package/kingdee-dev)提供完整安装、按需安装和使用示例。同一宿主只需启用一套。

| 界面任务 | 从哪里开始 |
| --- | --- |
| 选设计体系、制定 DESIGN.md、比较方案或评审设计 | [design-direction](skills/core/design-direction/SKILL.md) · [六套规范摘编](skills/core/design-direction/references/design-systems.md) · [组件搭配与实例](skills/core/design-direction/references/component-composition.md) |
| 按已定设计实现视觉并核对还原 | [visual-implementation](skills/core/visual-implementation/SKILL.md) |
| 按项目主题实现页面，核对组件和跨尺寸交互 | [frontend-development](skills/core/frontend-development/SKILL.md) · [项目规范与渲染检查](skills/core/frontend-development/references/design-input.md) |

| 苍穹开发任务 | 从哪里开始 |
| --- | --- |
| 选择插件挂载点，核对操作校验、引入及 F7 事件 | [kingdee-cosmic](skills/kingdee/kingdee-cosmic/SKILL.md) |
| 核对表单继承、按钮和绑定，审查元数据包或恢复指定版本 | [只读分析](skills/kingdee/kingdee-metadata-analyzer/SKILL.md) · [变更与回退](skills/kingdee/kingdee-metadata-change/SKILL.md) |
| 删除实体或字段时核对存储映射，按授权同步清理不再使用的表或列，分别回读元数据和数据库 | [元数据变更](skills/kingdee/kingdee-metadata-change/SKILL.md) · [数据库变更](skills/kingdee/kingdee-sql-and-data/SKILL.md) |
| 用随 Skill 提供的本地设计器对照页面设计与预览，配合 `review-page` 核查显隐、锁定、背景及交互 | [页面包检查](skills/kingdee/kingdee-metadata-change/SKILL.md) · [页面验收](skills/kingdee/kingdee-testing/references/ui-testing.md) |
| 核对服务流程分支、画出完整预览或核实只有坐标和标注发生变化 | [ISCB 画布](skills/kingdee/kingdee-iscb-script/references/flow-canvas.md) |
| 排查报表查询、过滤、导出及数据集生命周期 | [kingdee-report](skills/kingdee/kingdee-report/SKILL.md) |
| 只查菜单、取包回导、查调度或实例、管理接口登记并回读 | [kingdee-platform](skills/kingdee/kingdee-platform/SKILL.md) · [命令索引](skills/kingdee/kingdee-platform/references/platform-cli.md) |
| 按依赖选复测范围，核对新增与保存、跨端同步、回退、超时恢复和报表性能 | [kingdee-testing](skills/kingdee/kingdee-testing/SKILL.md) · [验收材料与命令](skills/kingdee/kingdee-testing/references/backend-checks.md) |

用 [原生设计检查](skills/kingdee/kingdee-metadata-change/references/native-design.md) 比较同版模板与候选的受控字段、来源、列组、列表方案、移动卡片和数量精度。用 [脚本检查](skills/kingdee/kingdee-kingscript/references/host-long.md) 核宿主标识、操作上下文、动态依赖、事务监听、日期与查询重载。按环境和版本复用基线，批量检查差量，证据留本地并按缺口续办。

批量改包用 `metadata_package_guard.py review-batch` 输出一次摘要。详细证据留在本轮报告，按逻辑名只改差量并检查受影响项。

需要 Gradle 编译证据时，Java 检查使用 `cosmic-post-check.py --require-gradle`。KingScript 检查用 `check-project.mjs --fail-on-bridge-risk` 识别宿主调用风险。真实保存、回读和事务回调分别验收。

已有本地复现工程时，按工程入口重现问题并核对修复后的业务结果。平台验收按实际环境和授权范围取证，分别核对配置、运行版本和页面行为。

金蝶业务验收可按依赖复用有效回执，用 `regression` 定位待验项，`resume` 核实超时结果，`delta` 按主键检查单头、分录、库存和反写。元数据批次可核对语言包与运行字段。脚本批次先预览版本、制品和挂载，按授权逐项处理。现场结果按真实入口、身份和持久数据确认。

仓库维护时，在[金蝶回归测试目录](docs/kingdee-regression/README.md)运行本批回归用例。

## 日常使用与换机

日常开发可只启用本仓的 18 个金蝶 Skill。独立插件由另一个仓库维护，按需单装或在空白配置中对照。相同宿主避免同时启用两套同名入口。

整套换机时保留完整源目录。在新机初始化目标宿主的 Skill 目录后，从本仓根目录预览、应用并复查。只用 Codex 时可去掉 `--tool agents`。只链接一个入口时加 `--skill kingdee-testing`。

```sh
node skills/meta/skill-installer/bin/skill-installer.mjs --source-root skills/kingdee --tool codex --tool agents --dry-run --json
node skills/meta/skill-installer/bin/skill-installer.mjs --source-root skills/kingdee --tool codex --tool agents --apply --json
node skills/meta/skill-installer/bin/skill-installer.mjs --source-root skills/kingdee --tool codex --tool agents --dry-run --json
```

单独使用本地版时，完整复制 `skills/kingdee/<名称>` 即可，保留其中的 `runtime`。18 个入口均可脱离同级目录使用。[单装与验证](skills/kingdee/README.md#单装与验证)列出依赖和检查命令。插件版有 17 个入口，元数据分析和变更合并在 `kingdee-metadata`，可用 `npx --yes kingdee-dev@0.11.0 install kingdee-testing --target skills --standalone --out portable` 导出单个入口。目标环境的模板按[知识库迁移](skills/kingdee/kingdee-metadata-change/references/knowledge-base.md#换机和独立安装)分别复制并校验。宿主、项目授权和运行依赖在新机单独核实。

直接 HTTP 验证与平台客户端按实际连接对端选择 HTTPS 策略，支持显式校验。报表单装可独立运行 Java 示例的 9 项验证。换机前按[知识库迁移说明](skills/kingdee/kingdee-metadata-change/references/knowledge-base.md#换机和独立安装)核对两套私有资料。

直连企业内网开发默认无需提供证书，按实际连接地址判断。需要校验时用 `KINGDEE_TLS_VERIFY=1` 或 `KINGDEE_CA_FILE`。详见[内网 HTTPS 与适用范围](skills/kingdee/README.md#企业内网-https-开发)。

## 金蝶开发包发行

npm 软件包由独立的 `anfeng-crystal/kingdee-dev` 仓库发布。将新版本及验收通过的制品摘要提交到该仓库的 `main` 后，GitHub Actions 会重建并校验安装包，创建 GitHub Release，经 npm 可信发布上传同一个制品，再核对 npm 的 `dist.integrity`。 [发布工作流](https://github.com/anfeng-crystal/kingdee-dev/actions/workflows/publish-kingdee-dev.yml)

## Codex 中切换金蝶入口

只装一套时直接使用。若既要跟随本地源码迭代，又要随时切回发行版，先在当前用户下安装[完整插件](https://github.com/anfeng-crystal/kingdee-dev/releases)并将本仓金蝶目录链接到 `~/.codex/skills` 和 `~/.agents/skills`。在本仓根目录用 Python 3.11 或更高版本运行下列命令。切换命令省略 `--apply` 时只预览。

```sh
python3 scripts/select-kingdee.py status
python3 scripts/select-kingdee.py local --apply
```

切回插件时改用 `python3 scripts/select-kingdee.py plugin --apply`。脚本只调整 Codex 插件的启用状态和本仓对应的 Skill 路径配置，保留源码、链接、插件安装与其他设置。缺链接、同名外部链接或已有独立开关冲突时先按提示核对。全量同步后仍沿用选择。新开会话核对启用的来源，本地为 18 项，插件为 17 项。其他宿主的启用状态独立管理。

## 日常使用与验证

| 任务 | 要检查的结果 |
| --- | --- |
| [明确需求](skills/core/in-your-own-words/SKILL.md)与[改写提示词](skills/core/sharpen/SKILL.md) | 保留交付范围、已确认条件和决策人。仅确认理解时止于复述。[会话标题](skills/core/conversation-title/SKILL.md)按主任务命名，续办时保留原题。 |
| [前端交互](skills/core/frontend-development/SKILL.md)与 [HTML 验收](skills/meta/html-output-quality/SKILL.md) | 在实际尺寸检查可见状态与操作结果，逐项核对记录，保留已通过的视口。 |
| [文档与表格](skills/core/office-polish/SKILL.md) | 复核原模板、行粒度、统计单位、公式与打印分页，在副本中检查改值和追加行。 |
| [网页读取](skills/automation/web-access/SKILL.md)、[多平台检索](skills/meta/multi-search/README.md)和[浏览器操作](skills/automation/playwright/SKILL.md) | 复用已有登录，核对操作回执和可用文件。受限进程避免反复启动桌面浏览器。 |
| [引入审查](skills/meta/skill-vetter/SKILL.md)与[安装恢复](skills/meta/skill-installer/README.md) | 按入口检查静态证据。源已写入时保留成功项，只重试未完成的链接。 |
| [迭代评测](skills/meta/darwin-skill/README.md)与[全局规则](docs/global-rules/codex/AGENTS.md) | 对照相同输入和工具权限，按独立首答、真实产物、耗时和用量分别记录，保留失败与退步。 |

## What Is Included / 包含内容

- The installer scans `skills/` for visible directories containing `SKILL.md`. `skills/incoming/` is reserved for review and excluded from default distribution.
- 分发器在 `skills/` 下发现包含 `SKILL.md` 的可见目录。`skills/incoming/` 用于待审核 Skill，排除在默认分发范围外。
- See [installer commands and targets](skills/meta/skill-installer/references/commands-and-targets.md) for host paths, aliases, and Hermes `skills.external_dirs`.
- 各宿主目录、别名与 Hermes `skills.external_dirs` 见[分发器入口与宿主目录](skills/meta/skill-installer/references/commands-and-targets.md)。

## Quick Start / 快速开始

macOS and WSL Ubuntu / macOS 与 WSL Ubuntu：

```bash
git clone https://github.com/anfeng-crystal/ai-skills.git ~/AI/ai-skills
cd ~/AI/ai-skills
node install.mjs
```

Windows PowerShell / Windows PowerShell：

```powershell
git clone https://github.com/anfeng-crystal/ai-skills.git "$env:USERPROFILE\AI\ai-skills"
Set-Location "$env:USERPROFILE\AI\ai-skills"
node .\install.mjs --home "$env:USERPROFILE"
```

More install controls / 更多安装控制：

```bash
node install.mjs --dry-run --skip-doctor  # preview host links / 预览宿主链接
node install.mjs --tool claude       # Claude Code only / 仅安装到 Claude Code
node install.mjs --skill web-access  # one skill / 只安装一个技能
node install.mjs --list              # list available skills / 列出可用技能
```

`install.mjs` calls `bootstrap.mjs --apply` by default. `bootstrap.mjs` performs a link audit and materializes the planned links when `--apply` is present.

`install.mjs` 默认调用 `bootstrap.mjs --apply`。`bootstrap.mjs` 会先审计链接计划，并在带有 `--apply` 时写入目标宿主链接。

`npm-deps.mjs install` prefetches npm packages used by skill scripts into local `node_modules` with a repo-local `.npm-cache`. Runtime wrappers still try `npx` first; when npm registry access is poor, they fall back to the local install.

`npm-deps.mjs install` 会把技能脚本使用的 npm 包预取到本地 `node_modules`，缓存放在仓库内的 `.npm-cache`。运行时包装器仍会优先尝试 `npx`，当 npm registry 访问不稳定时再回退到本地安装。

### OpenCode 1 的业务 Skill 手动入口

OpenCode 1 忽略 `disable-model-invocation`。用 `node scripts/opencode-v1.mjs` 启动已安装的 OpenCode 1，可通过 `/in-your-own-words` 和 `/sharpen` 调用两份 pstack 原版。启动器核对版本，在本次进程的有效权限中禁止模型自动调用这两份 Skill。斜杠命令读取经 SHA-256 校验的原文。

OpenCode 可执行文件位于其他位置时，用 `AI_OPENCODE_BIN` 指定路径。已有 `OPENCODE_CONFIG_CONTENT` 时提供 JSON，JSONC 文件可用 `OPENCODE_CONFIG`。OpenCode 2 通过常规入口使用原版的 `disable-model-invocation`。 [OpenCode 1 Skill](https://opencode.ai/v1/docs/skills/) · [OpenCode 2 Skill](https://opencode.ai/docs/skills/)

## Environment / 环境变量

Copy `.env.example` to a local `.env`, or export the variables in your shell profile.

可以把 `.env.example` 复制为本机 `.env`，也可以在 shell profile 中导出环境变量。

- `AI_HOST_HOME`: base directory for the installer’s default host paths
- `AI_HOST_HOME`：分发器默认宿主目录的基路径
- `AI_KNOWLEDGE_ROOT`: required by `kingdee-cosmic` and `kingdee-metadata-analyzer`
- `AI_KNOWLEDGE_ROOT`：`kingdee-cosmic` 和 `kingdee-metadata-analyzer` 需要的知识库根目录
- `DARWIN_PLAYWRIGHT_CANDIDATES`: optional fallback module/path list for `darwin-skill`
- `DARWIN_PLAYWRIGHT_CANDIDATES`：`darwin-skill` 可选的 Playwright 模块或路径候选列表
- `YTDLP_COOKIES_FILE`: explicit cookie file for `multi-search` download commands
- `YTDLP_COOKIES_FILE`：`multi-search` 下载命令使用的显式 cookie 文件

## Install And Update Flow / 安装与更新流程

1. Clone this repo to the target machine.
2. Run `node install.mjs` to install all skills and check dependencies.
3. For later updates, use `node scripts/sync-and-install.mjs`.

1. 把本仓库 clone 到目标机器。
2. 运行 `node install.mjs` 安装全部技能并检查依赖。
3. 以后更新时，运行 `node scripts/sync-and-install.mjs`。

If another machine's AI is doing the setup, give it [the target-machine setup plan](docs/TARGET_MACHINE_AI_PLAN.md) and require it to follow that plan.

如果由其它机器上的 AI 执行安装，请把 `docs/TARGET_MACHINE_AI_PLAN.md` 交给它，并要求它严格按计划执行。

`scripts/sync-and-install.mjs` is the routine update entrypoint for other machines. It runs `git pull --ff-only`, installs the active skills into the target host home, and then runs `scripts/doctor.mjs`.

`scripts/sync-and-install.mjs` 是其它机器的常规更新入口。它会依次执行 `git pull --ff-only`、把活跃技能安装到目标宿主 home，然后运行 `scripts/doctor.mjs`。

macOS and WSL Ubuntu / macOS 与 WSL Ubuntu：

```bash
cd ~/AI/ai-skills
node scripts/sync-and-install.mjs
```

Windows PowerShell / Windows PowerShell：

```powershell
Set-Location "$env:USERPROFILE\AI\ai-skills"
node .\scripts\sync-and-install.mjs --home "$env:USERPROFILE"
```

Windows selected tools / Windows 指定工具：

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.qoder\skills" | Out-Null
New-Item -ItemType Directory -Force "$env:USERPROFILE\.workbuddy\skills" | Out-Null
New-Item -ItemType Directory -Force "$env:USERPROFILE\.trae\skills" | Out-Null
node .\install.mjs --dry-run --home "$env:USERPROFILE" --tool qoder --tool workbuddy --tool trae --skip-doctor
node .\install.mjs --home "$env:USERPROFILE" --tool qoder --tool workbuddy --tool trae --skip-doctor
```

If a Windows tool uses another skills directory, set `targetDirs` in `%APPDATA%\skill-installer\config.json` and rerun the same install command.

如果 Windows 目标工具实际使用其它 skills 目录，请在 `%APPDATA%\skill-installer\config.json` 配置 `targetDirs` 后重新运行同一安装命令。

Windows and WSL are separate hosts. Use a separate WSL clone under `~/AI`; do not point WSL at the Windows checkout under `/mnt/c/Users/...`.

Windows 原生环境和 WSL 是两个独立宿主。WSL 请在 `~/AI` 下单独 clone，不要让 WSL 指向 `/mnt/c/Users/...` 下的 Windows checkout。

For more control, use `bootstrap.mjs` directly.

需要更细粒度控制时，可以直接使用 `bootstrap.mjs`。

## Packaging For Transfer / 打包迁移

Use the repo root as the migration unit, not any single host-specific skills directory. `scripts/package-migration.mjs` creates a clean `tar.gz` transfer package with SHA256 checksum.

迁移时以仓库根目录为单位，不要迁移某个宿主自己的 skills 目录。`scripts/package-migration.mjs` 会创建干净的 `tar.gz` 迁移包，并生成 SHA256 校验文件。

- Primary entry file: `README.md`
- 主入口文件：`README.md`
- Migration runbook: `docs/MIGRATION.md`
- 迁移操作说明：`docs/MIGRATION.md`
- Install entry: `install.mjs`
- 安装入口：`install.mjs`
- Validation entry: `scripts/doctor.mjs`
- 验证入口：`scripts/doctor.mjs`
- Packaging entry: `scripts/package-migration.mjs`
- 打包入口：`scripts/package-migration.mjs`

```bash
node scripts/package-migration.mjs --include-submodules
```

The script writes a clean `tar.gz` snapshot under `dist/` and excludes `.git`, `.env`, caches, and other local-only runtime artifacts.

该脚本会在 `dist/` 下写入干净的 `tar.gz` 快照，并排除 `.git`、`.env`、缓存以及其它本机运行产物。

## Rollback / 回滚

Rollback is operational rather than destructive:

回滚采用操作式回滚，不做破坏性清理：

1. Use `git checkout <known-good-ref>` in this repo.
2. Rerun `node ./scripts/bootstrap.mjs --apply` if link targets changed.
3. Rerun `node ./scripts/doctor.mjs` to confirm hosts and prerequisites still pass.

1. 在本仓库执行 `git checkout <known-good-ref>`。
2. 如果链接目标发生过变化，重新运行 `node ./scripts/bootstrap.mjs --apply`。
3. 重新运行 `node ./scripts/doctor.mjs`，确认宿主链接和前置依赖仍然通过。

## Repository Notes / 仓库说明

- `skills/meta/multi-search/` is tracked in this repository. Use the migration command above to include it, since the packager still excludes it by default.
- `skills/meta/multi-search/` 已由本仓库跟踪。迁移打包仍默认排除它，使用上方带 `--include-submodules` 的命令可完整打包。
- This tree assumes a Git-first distribution model but does not provision remotes for you.
- 本目录假设采用 Git 优先的分发模型，但不会自动为你创建或配置远端仓库。
