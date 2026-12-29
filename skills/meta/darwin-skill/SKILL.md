---
name: darwin-skill
description: "审阅和优化本地 Skill，对照评测业务首答、触发、命令及能力回退。第三方审计用 skill-vetter，分发用 skill-installer。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "skill, optimizer, darwin, auto-tune, evaluation"
---

# Darwin Skill

> Cross-platform Agent Skill · 文档命令检查使用 Python 3，评测资产检查使用 Node.js。

## 触发条件与审阅模式

只读审阅只交问题、证据和建议。获准优化后保留指定审核点，批量任务读[批量优化](references/optimization-loop.md)。发布、付费、Git 写入、共享配置、记忆和外部操作各按已有授权执行。

## 业务首答评测

- 优先复用已有答卷和运行记录，按原判据逐题分析未通过、退步和多轮波动。只要求分析时不发新题。证据不足时仅在授权范围内补测相关题，默认不做大规模盲评。
- 每题使用全新独立上下文，各模型、推理档位和版本分别隔离。批量调度时也只给每个上下文一道原题及必要材料，不带入其他题、旧答、参考答案或评分反馈。只计首次作答，后续修正与复测另列。
- 怀疑串题且需要验证时，只把有疑点的题按原条件单独复测。保留原分组成绩，单题结果单列。一次恢复不能证明串题，也不足以据此改写被测 Skill。

## 对照评测流程

有浏览器验证时先核对[隔离环境的页面实测](references/evaluation-contract.md#隔离环境的页面实测)条件，明确文件检查与宿主操作的分工。

1. 核对可维护源、宿主实际加载入口和未提交改动，按范围保存工作区原件。系统或供应商缓存的改进落在可维护源或受支持配置。追查历史失败时按[历史审计](references/history-audit.md)核对已有证据，必要时再复现。
2. 逐句检查描述和正文，以真实任务和反例核对触发、路由、动作、限制与例外。删冗词和重复，保留参数、输入输出、权限、隐私及宿主差异，说明合并、迁移和删除依据。区分用户要求、平台契约和可调默认值。优先选日常模型和真实失误场景，先定成功依据，涉及恢复时保留失败样本。达到约定轮次或成本上限就停发。
3. 制定或评审对照方案时，写清如何从运行记录核对各组实际加载的入口及处理后输入。固定题面、时限、模型、推理设置、工具和验收口径，每次只变一项。串组时保留结果，不能归因。可自动判定的缺陷先以反例复现，再修复并跑真实入口。复用依赖或按声明来源隔离补齐，以原参数验证恢复和再次复用。写入重试前核实上次结果。
4. 多项同改只评价组合。要单独归因于正文时加无正文对照。多模型分别比较各自前后结果，保留首轮失败与复测，不用总分掩盖单项退步。多轮任务另验已确认条件能否延续、局部变更是否只影响对应结果。把无相关 Skill、原版和改版分开比较。核心用途、授权或复杂恢复变化时按权限独立复核。逐题说明改善、持平和退步，再按版本与时限汇总成功数、总次数、耗时、原始及扣缓存用量。失败和超时计入原组，缺失用量标未知，补测另列。仅推演记 `dry_run`，执行并核对所求产物才记 `full_test`。审阅题可检验判断，不能证明真实服务已执行。评分、字节和静态检查无法证明业务效果。

## 验证门禁

从源仓库运行 `npm run check:docs`、`node scripts/validate-cross-platform.mjs`、`node skills/meta/darwin-skill/scripts/validate-skill-assets.mjs --source-root skills`、`npm test` 和 `git diff --check`。

- 定位一项文档问题用 `npm run check:docs -- --skill <名称>`。
- 资产检查加 `--strict-results` 可拦截旧表头、错归的 Skill 和非法状态。`--require-eval-assets` 会要求全部纳入扫描的 Skill 都有评测记录。

独立安装从本 Skill 根运行 `python3 scripts/validate-skill-docs.py --source-root <分类根> --skill <名称>` 和 `node scripts/validate-skill-assets.mjs --source-root <分类根>`，其余用可用的等价检查。按[评测约定](references/evaluation-contract.md)区分参数校验、仅查路径和实际运行。

- 独立分发时加 `--standalone-scripts` 查文档中的跨目录脚本。按交付单位隔离验证单个 Skill 目录或单装插件，从外部目录按原参数运行，核实辅助模块与随包依赖。多插件并存、各操作系统实测另列。维护回归资料放分发目录外。
## 输出与恢复

按差异交付路径、问题、能力落点、前后证据、恢复方式和未测项。只保留有改善且能力和权限无回退的改动。组合无法归因时注明限制，回滚只撤对应差异。通用流程兼容 Windows、macOS 和 Linux，注明实测平台及 Token、耗时和评分口径与来源。默认用 Markdown，图文对比可生成[结果卡](references/result-card.md)。只清理本轮临时产物。
