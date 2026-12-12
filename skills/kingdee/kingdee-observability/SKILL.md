---
name: kingdee-observability
description: "只读排查苍穹、星瀚及 ISCB 运行日志、Trace、异常、慢 SQL 和耗时。按指定来源分析文件、直连服务器或查询 Monitor。KCS 变更、业务库查询和代码修改另行处理。"
---

# 苍穹与星瀚运行诊断

> Cross-platform Agent Skill: use UTF-8, host-neutral paths and the configured tools.

## 诊断路由与输入来源

| 来源 | 入口 |
| --- | --- |
| 已有文件 | 用 `scripts/analyze_logs.py` 离线分析，保留原件。查同一请求内重复或累计耗时较高的 SQL，加 [`--sql-breakdown`](references/evidence-model.md#sql-breakdown)。 |
| 服务器或容器 | 按[直连步骤](references/server-container-logs.md)定位运行节点。只连到发布机或只查到 KCS 状态时，说明卡点，不改走 Monitor。 |
| 指定 Monitor，或没有服务器入口且 Monitor 可用 | 用 [Monitor 查询与监听](references/monitor-cli.md)。平台 CLI 的 `logs` 也走 Monitor。 |

## 在线查询流程与门禁

在线按[查询合同](references/query-contract.md)限定环境、时间、筛选和总条数。`dev-query` 指明测试目标，`prod-readonly` 需生产只读授权。范围内连续查，凭据留在客户端。查业务库用 `kingdee-sql-and-data`，修改 Java 或 ISCB 映射用 `kingdee-cosmic` 或 `kingdee-iscb-script`。

## 诊断输出与证据缺口

接口验收须核对目标环境的真实响应。日志、事件和监听分别记录时间窗、筛选、实收条数与截断情况。空结果只能说明该次查询未命中，无法验证记录字段或脱敏。离线样本不计入联机验收。平台 CLI 的 `logs` 和 Monitor 使用同一数据源，按同一 TraceId 和时间窗比对可验证转发。

按同一请求核对服务、实例、版本和运行时取值。脱敏报告已证实的事实、推断及缺口。缺响应字段时，仅在授权内用同环境、同主键复测接口。只读查询不含启用监听或业务复现，业务测试交 `kingdee-testing`。

按问题查[组件耗时](references/component-timing-evidence.md)、[工作流和 Job 积压](references/workflow-job-backlog.md)或[实体字段与分录变化](references/entity-runtime-monitor.md)。
