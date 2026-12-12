---
name: darwin-skill
description: "审阅、优化或评测本地可编辑的 Skill，排查误触发、失效的文档命令和能力回退。第三方包安全审查用 skill-vetter，安装分发用 skill-installer。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "skill, optimizer, darwin, auto-tune, evaluation"
---

# Darwin Skill

> Cross-platform Agent Skill · 文档命令检查使用 Python 3，评测资产检查使用 Node.js。

## 触发条件与审阅模式

只读审阅交付问题、证据和建议。获准优化后按指定阶段推进，批量任务读[批量优化](references/optimization-loop.md)。保留用户指定的审核点。发布、付费、Git 写入、共享配置、记忆和外部操作各按已有授权执行。

## 对照评测流程

1. 核对可维护源、宿主实际加载入口和未提交改动。按本轮范围保存工作区原件，系统或供应商缓存的改进落在可维护源或受支持配置。回看历史失败时读[历史审计](references/history-audit.md)，先在当前版本复现。
2. 先确定代表请求、误触发反例、失败恢复和通过条件。分清用户要求、平台契约与可调整的默认策略。逐项核对触发、路由、工具参数、输入输出、权限和隐私。保留改变行动的指令，按需加载宿主差异，说明合并、迁移和删除的依据。
3. 用相同输入比较原件与候选。只比较文案时固定工具版本、模型和推理设置，核对引用和关键决策。能自动判定的问题先让反例在旧版失败，再修复并运行真实入口。复用依赖或从声明来源隔离补齐，以原参数验证缺件恢复和再次复用。重试写操作前先核实上次结果。
4. 核心用途、授权或复杂恢复改变时，按可用权限做独立复核。衡量正文收益时再加无正文对照，记录串用资料或未加载入口的情况。仅推演记 `dry_run`，执行并核对产物才记 `full_test`。评分、字节和静态检查无法证明业务效果。

## 验证门禁

从源仓库运行 `npm run check:docs`、`node scripts/validate-cross-platform.mjs`、`node skills/meta/darwin-skill/scripts/validate-skill-assets.mjs --source-root skills`、`npm test` 和 `git diff --check`。

- 定位一项文档问题用 `npm run check:docs -- --skill <名称>`。
- 资产检查加 `--strict-results` 可拦截旧表头、错归的 Skill 和非法状态。`--require-eval-assets` 会要求全部纳入扫描的 Skill 都有评测记录。

独立安装从本 Skill 根运行 `python3 scripts/validate-skill-docs.py --source-root <分类根> --skill <名称>` 和 `node scripts/validate-skill-assets.mjs --source-root <分类根>`，其余用可用的等价检查。按[评测约定](references/evaluation-contract.md)区分参数校验、仅查路径和实际运行。

## 输出与恢复

按实际差异交付目标路径、问题、能力落点、前后证据、恢复方式和未测项。只采纳有改善且关键能力与权限无回退的改动，需恢复时仅撤本轮差异。通用流程兼容 Windows、macOS 和 Linux，注明实测平台。Token、耗时和分数注明来源和口径。默认用 Markdown，需要图文对比时生成[结果卡](references/result-card.md)。只清理本轮临时产物。
