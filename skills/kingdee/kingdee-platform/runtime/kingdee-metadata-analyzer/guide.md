---
name: kingdee-metadata-analyzer
description: "只读核对苍穹实体、字段、继承、表单和列表规则、操作、挂载及库表路由，查 DYM 修改记录、跨环境差异、引用与分析结果导出。改包用 kingdee-metadata-change。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, metadata, analysis, plugin-binding"
---

# 苍穹元数据分析

> Cross-platform Agent Skill

## 触发条件与取证输入

按环境、对象和版本复用挂载与字段证据，只补继承链缺项。从项目目录运行下表脚本，路径相对本 Skill。示例为 DEV，按目标选择同环境配置。命令与参数明确时直接用，回执在本地筛选。

先分清实体、表单、派生布局、列表和运行状态。审查需求冲突时，按同一对象、角色、状态和动作对齐原文。适用条件相同且要求互斥时列明冲突及出处，条件不同或资料未说明的另列。查字段是否保存看实体与实际列，查能否编辑看目标布局、角色和状态。设计器隐藏元素、默认画布和业务页面分开取证。优先用已有同版设计 XML、缓存或源码。离线核包按批次、相对目录、环境和包内对象匹配，旁路同名文件分开。原件、候选与回读字节不同时再定位 XML 差异。需要在线证据时复用目标环境的[项目配置](references/config.md)，未指定环境默认 dev。在线采集只读，生产限制对象、超时和结果范围。`metadataAnalyzer.enabled=false` 时仅用离线证据。

查编码规则和编号显示差异时，分别核对规则、表单开关、目标端回读、实际挂载和运行版本。要求预览等于正式编号时，按每个分组条件（如组织、类型）分别切换，覆盖并发新增与交错保存。按记录键从列表或数据库核对各自保存值，页面刷新只能证明显示结果。只读审查时列出待验场景，不取号或写入。

## 查询与比对流程

| 目标 | 入口与判断 |
| --- | --- |
| 字段、枚举、操作或插件 | [快查](docs/quick-query-guide.md) `python3 scripts/quick-query.py 实体 --config ok-cosmic.dev.json --plugins`。模式单选。核本层多项改用 `--all`。查各层候选字段用 `--fields --inherit --cache-dir 任务目录`。判缺须有完整有效链或运行证据。分录与列见[字段证据](references/field-evidence.md)。 |
| 插件、页面或完整设计 | 新配置先 [check-config](references/config.md#快捷入口)，再用 `analyze` 采集插件。按[页面挂载](references/page-binding.md)核实体、表单、列表的继承、扩展、字段、界面和规则。共表或共用插件仍须分 PC、移动、列表及操作核对。 |
| 实体到业务表的映射 | [查路由](references/database-routing.md) `python3 scripts/resolve-business-db.py --config ok-cosmic.dev.json --environment dev 实体甲 实体乙`。确认 `status=verified`，核主表、分录和关联实体。取值用 `kingdee-sql-and-data`。 |
| 普通页面 .dym 修改人、时间与版本差异 | [离线比对设计记录](references/cross-env-diff.md#离线比对设计记录)，按表单、实体分别取证。追查实际操作人仍需平台日志。 |
| 跨环境对比、引用检查、Excel 或 HTML 导出 | 按环境独立取证，见[对比与导出](references/cross-env-diff.md)。 |

取原包用 `kingdee-platform`，改包和刷新基对象知识用 `kingdee-metadata-change`，签名用 `kingdee-sdk-helper`。Java、报表和 KingScript 用各自 Skill。

整页评审按[页面验收](references/ui-testing.md#元数据整页验收)分别核对 UI、交互、样式和逻辑。属性按模型、控件类型和实际下拉选项核实，保留未取得的运行证据。

## 失败处理与输出

连接失败、截断或祖先缺失时，按原因补查同项目配置、原始设计、缓存、源码或 JAR。交付注明环境、来源、警告和证据缺口。跨 Skill 用[输出契约](references/output-contract.md)，正式报告按需用[取证评分](references/analysis-rubric.md)和[报告模板](references/report-template.md)。

凭据从项目配置解析，跳过原始市场包 `config.json`。生产配置仅留在项目私有位置。可交付所需路由、库和表标识，隐去账号、密码、连接串、内部地址与业务样本。
