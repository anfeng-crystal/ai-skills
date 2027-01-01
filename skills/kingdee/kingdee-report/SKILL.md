---
name: kingdee-report
description: "解释苍穹报表列来源、筛选与统计口径，排查无数据，开发或评审报表、树表联动、穿透及 Algo/DataSet 取数，优化首查，核对导出和接口。普通单据列表除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, report, algo, dataset, plugin"
---

# Kingdee Reports & DataSet
> Cross-platform Agent Skill

## 触发条件与报表输入

报表按[明细与穿透验收](references/report-checks.md)验证。Gradle 主源码按[交付检查](runtime/kingdee-cosmic/rules/post-check.md#默认入口)只验本轮插件差异。保留旧口径，不顺带重构。

只读核对取数先说明环境边界。未指定环境时，不默认访问生产，明确生产口径仍需在获准后只读核对实际挂载、生效版本与筛选。对指定环境按同样路径核实。对同一业务键（如项目、期间）的源单与列表逐笔核对，交代指定列的来源、条件、分组与依据。缺实际挂载再查元数据，需要核值才用 `kingdee-sql-and-data`。普通树形单据列表交[单据插件](runtime/kingdee-cosmic/guide.md)。

按最新确认的列和取数口径核对样稿。仅需确认时标出待定项，要求先审就止于审阅稿。先确认条件来自表头、查询区、树节点还是已有参数。若只在导出丢失，沿列表到导出的传参链找到首次差异，复用原过滤逻辑，不另建筛选项。保留原首查、已确认正常的筛选、数据权限和统计粒度。报表只读。

先核实原生过滤、权限、关联取数和列超链接能否满足要求。能配置就沿用，仅为未覆盖的查询或交互补插件。涉及明细与原单时先核[授权范围与穿透](references/mental-model.md#授权范围与穿透)，多路一对多关联参照[按来源行汇总](references/architecture-patterns.md#按来源行汇总)。

## 开发与排查流程

| 需求 | 入口 |
| --- | --- |
| 列穿透、表头或查询区交互、树表联动 | [插件职责与使用边界](references/mental-model.md)。穿透从指定报表点击目标列做[页面验收](references/ui-testing.md) |
| 表格取数、树节点或动态列 | [字段与开发检查](references/codegen-checklist.md)。关联聚合、逐行换算或 AlgoX 见[架构与示例](references/architecture-patterns.md) |
| 查 Algo 签名 | [API 索引](references/algo-api.md)，按目标 SDK 核实所用重载 |
| 首开、重开或手动查询慢 | 分开计时，保留默认优化与正常事务，记录版本，对齐快照、筛选和权限 |

## 取数与过滤门禁

同一条业务规则只在一处定义。把条件提前到查询前时，沿调用链检查最后的筛选和展示。后续可直接使用已筛选的结果。确需在两个入口判断时，共用有业务含义的判断方法，保留各入口自己的适用范围。

多来源取数先按业务顺序写清主结果、补充条件和合并规则。保留主结果的范围与顺序，用含义明确的子集限定后续查询。来源的取舍规则不同，即使查询相似，也不要让读者靠表单编码猜测写入策略。交付前做可维护性复核（[post-check](runtime/kingdee-cosmic/rules/post-check.md)）。

只读解释无需加载 Java 正文。Java 取数或过滤有改动时执行读写性能检查（[post-check](runtime/kingdee-cosmic/rules/post-check.md)）。优化先定位慢段，未证实瓶颈前不引入缓存或改变默认过滤。实体与字段用 `kingdee-metadata-analyzer`。必需口径仍缺时标明 `contract_incomplete` 和受影响部分。普通单据插件用[Java 入口](runtime/kingdee-cosmic/guide.md)，编写脚本用 [KingScript](references/official-report-support.md)，只写测试用 `kingdee-testing`。

## 报表与接口对账

沿列绑定追到表达式、关联键和源单，复核组织范围。优先核对原生筛选、关联取数与报表权限。需独立核对多表统计时，按[复算命令](references/native-reconcile.md)从源单取数，按各自粒度聚合后再关联。查无数据时从已知源记录逐层核对关联和过滤，定位首次被排除的位置。分层统计要核对各层分组对象，涉及平均值或比率时再核对分子、分母与权重。

导出或接口按[同口径对账](references/codegen-checklist.md#导出与接口对账)核实筛选、明细和统计。对账沿用同身份、组织、筛选、模板和数据快照的原件。实测导出走真实入口，超时先查原任务。性能比较固定入口与快照，分开记录首开、连续查询、导出耗时。

空结果只验筛选与恢复。已有明细时按同一组来源行核对合计、导出和穿透。逐轮判断重开与连续查询，冷启动单列。更改默认临时表优化或事务后的计时不能代替原配置。按[后端验收](references/backend-checks.md)核对审核件。

## 对账输出与交接

按原授权交付已确认结果、依据和缺口，隐去凭据、内部地址和业务敏感值。
