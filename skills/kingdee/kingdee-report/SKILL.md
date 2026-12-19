---
name: kingdee-report
description: "开发或评审苍穹报表、树表联动、穿透及 Algo/DataSet 取数，优化首查，核对导出与接口。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, report, algo, dataset, plugin"
---

# Kingdee Reports & DataSet
> Cross-platform Agent Skill

## 触发条件与报表输入

先核对表头、查询区、树节点或取数已有能力，避免重复添加筛选。保留原首查、已确认正常的筛选、数据权限和统计粒度。报表只读。

## 开发与排查流程

| 需求 | 入口 |
| --- | --- |
| 列穿透、表头或查询区交互、树表联动 | [插件职责与使用边界](references/mental-model.md)。穿透从指定报表点击目标列做[页面验收](../kingdee-testing/references/ui-testing.md) |
| 表格取数、树节点或动态列 | [字段与开发检查](references/codegen-checklist.md)。关联聚合、逐行换算或 AlgoX 见[架构与示例](references/architecture-patterns.md) |
| 查 Algo 签名 | [API 索引](references/algo-api.md)，按目标 SDK 核实所用重载 |
| 首开、重开或手动查询慢 | 分开计时，保留默认优化与正常事务，记录版本，对齐快照、筛选和权限 |

## 取数与过滤门禁

取数或过滤有改动时运行[源码门禁](../kingdee-cosmic/rules/post-check.md#读写性能)，性能优化还要比较实测结果。实体与字段用 `kingdee-metadata-analyzer`。必需口径仍缺时标明 `contract_incomplete` 和受影响部分。普通单据插件用 `kingdee-cosmic`，编写脚本用 [kingdee-kingscript](../kingdee-kingscript/references/official-report-support.md)，只写测试用 `kingdee-testing`。

## 报表与接口对账

对齐环境、组织、权限、期间、过滤、排序和分页。按验收范围核对明细、列类型、行序、合计与顶部统计，区分空值、零和格式化值。要求导出一致时，按同条件实际导出。已有审核件就逐列、逐行对照审核件，查询与导出分别计时。

## 对账输出与交接

交付已确认结果、依据和缺口。隐去凭据、内部地址和业务敏感值。[环境操作和交付边界](../kingdee-cosmic/SKILL.md#契约)沿用原授权。
