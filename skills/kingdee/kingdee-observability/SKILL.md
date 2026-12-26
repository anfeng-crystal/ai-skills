---
name: kingdee-observability
description: "只读分析苍穹、星瀚与 ISCB 的文件、服务器或 Monitor 日志，按 Trace 排查异常、慢 SQL 和耗时。查库值、改码和服务操作除外。"
---

# 苍穹与星瀚运行诊断

> Cross-platform Agent Skill: use UTF-8, host-neutral paths and the configured tools.

## 诊断路由与输入来源

| 来源 | 入口 |
| --- | --- |
| 已有文件 | 保留原件，用 `scripts/analyze_logs.py` 离线分析。查同一请求重复或累计耗时高的 SQL，加 [`--sql-breakdown`](references/evidence-model.md#sql-breakdown)。 |
| 服务器或容器 | 按[直连步骤](references/server-container-logs.md)定位运行节点。只连到发布机或只取得 KCS 状态时，报明卡点，不改走 Monitor。 |
| 指定 Monitor，或未指定来源、无服务器入口且 Monitor 可用 | 按 [Monitor 查询与监听](references/monitor-cli.md)操作。平台 CLI 的 `logs` 与 Monitor 同源，按同一 TraceId 和时间窗比对可验证转发。 |

## 在线查询流程与门禁

已有平台 `logs` 结果时按同一 Trace、节点和时间窗复用，先看首个异常及关联片段。只有因果链不完整才扩大范围。服务状态与获准操作交 `kingdee-kcs-ops`。

按[查询合同](references/query-contract.md)限定环境、时间、筛选和总条数。`dev-query` 指明测试目标，`prod-readonly` 需生产只读授权。范围内连续查，凭据留在客户端。只读查询不含启用监听或业务复现。查库用 `kingdee-sql-and-data`，修改 Java 或 ISCB 映射用 `kingdee-cosmic` 或 `kingdee-iscb-script`，业务测试用 `kingdee-testing`。

## 诊断输出与证据缺口

联机验收核对目标环境真实响应。日志、事件和监听分别记录时间窗、筛选、实收条数与截断。空结果仅说明此次未命中，不能验证记录字段或脱敏。离线样本不计入联机验收。缺响应字段时，仅在授权内用同环境、同主键复测接口。

核查请求来源时沿调用代码核对实际路径、参数和响应，截图只证明当时画面。流程异常按单据、流程实例和节点定位，核对出错时的动作、节点状态与后续结果，分开不同轮次。

用已有 Trace、动作和时间窗定位，命中足以判断时不扩到其他服务。按同一请求核对服务、实例、版本、运行时取值和耗时单位。并行区间按时间线判断，父子跨度不能直接相加得到墙钟耗时。先排除重复采集，再按 Trace 和 SQL 签名统计次数与有计时的合计。重复仅是线索。并发或嵌套期间的累计值不能当作请求总耗时。脱敏区分事实、推断和缺口。

按问题查[组件耗时](references/component-timing-evidence.md)、[工作流和 Job 积压](references/workflow-job-backlog.md)或[实体字段与分录变化](references/entity-runtime-monitor.md)。
