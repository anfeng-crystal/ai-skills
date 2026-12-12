---
name: kingdee-metadata-analyzer
description: "只读核对金蝶苍穹的实体字段与继承、表单和列表规则、操作及插件挂载、业务库路由。用于设计取证、离线对比 .dym 修改记录、跨环境对比、引用检查和元数据导出。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, metadata, analysis, plugin-binding"
---

# 苍穹元数据分析

> Cross-platform Agent Skill

## 触发条件与取证输入

优先用已有设计 XML、缓存或源码。需要在线证据时复用目标环境的[项目配置](references/config.md)，未指定环境默认 dev。在线采集只读，生产限制对象、超时和结果范围。`metadataAnalyzer.enabled=false` 时仅用离线证据。

## 查询与比对流程

| 目标 | 入口与判断 |
| --- | --- |
| 字段、枚举、操作或插件 | [快速查询](docs/quick-query-guide.md)。`--fields --inherit` 返回各层候选。判定字段不存在须有完整有效链或运行期证据。分录、物理列与关联实体见[字段证据](references/field-evidence.md)。 |
| 插件源码、页面或完整设计 | 新配置先用 [check-config](references/config.md#快捷入口)，再用 `analyze` 采集插件。按[页面挂载](references/page-binding.md)回读实体、表单和列表设计，覆盖继承与扩展层、字段、界面和业务规则、列表配置。共表或共用插件仍须分别核对 PC、移动、列表和操作入口。 |
| 实体到业务表的映射 | [定位业务库](references/database-routing.md)，分别核对主表、所需分录和关联实体。业务取值交 `kingdee-sql-and-data`。 |
| 两份普通页面 .dym 的修改人、时间与版本差异 | [离线比对设计记录](references/cross-env-diff.md#离线比对设计记录)，按表单、实体分别取证。追查实际操作人仍需平台日志。 |
| 跨环境对比、引用检查、Excel 或 HTML 导出 | 按环境独立取证，见[对比与导出](references/cross-env-diff.md)。 |

元数据修改和基对象知识刷新交 `kingdee-metadata-change`，SDK 签名交 `kingdee-sdk-helper`。Java、报表和 KingScript 实现由对应领域 Skill 处理。

## 失败处理与输出

连接失败、截断或祖先缺失时，按原因补查同项目配置、原始设计、缓存、源码或 JAR。交付注明环境、来源、警告和证据缺口。跨 Skill 用[输出契约](references/output-contract.md)，正式报告按需用[取证评分](references/analysis-rubric.md)和[报告模板](references/report-template.md)。

凭据从项目配置解析，跳过原始市场包 `config.json`。生产配置仅留在项目私有位置。可交付所需路由、库和表标识，隐去账号、密码、连接串、内部地址与业务样本。
