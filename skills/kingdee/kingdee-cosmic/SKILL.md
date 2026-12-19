---
name: kingdee-cosmic
description: "开发、审查或排查苍穹 Java 插件、扩展点、工作流、服务端 OpenAPI、单据过滤和批量读写。报表与外部调用除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.5.0"
  tags: "kingdee, cosmic, java, plugin, BOS, SDK"
---

# Kingdee Java Extensions

> Cross-platform Agent Skill

核实业务入口和挂载。沿用工程公开 API，签名和事件语义查目标 SDK。仅评审时只给意见。

## 任务路由与开发流程

| 任务 | 资料 |
| --- | --- |
| 需求与扩展点 | [方案评审](references/requirements-review.md)、[配置覆盖](rules/intent-routing.md)。已知类型查[插件矩阵](rules/decision-matrix.md) |
| 开发或修改插件 | [开发流程](references/rules/plugin-dev-flow.md)、[服务端 OpenAPI 映射](references/openapi-metadata-contract.md) |
| 单据读写、列表或 F7 过滤 | [实体读写](references/query-dataset.md)用平台事件、`QFilter` 和原保存操作。漏行或越权查[过滤链](references/diagnostics/issue-analysis.md) |
| 回调与监听 | [事件生命周期](references/event-lifecycle.md)。跨入口校验先说明现有挂载覆盖和漏掉哪些入口，再找共用的服务端操作。[字段准备](references/base/plugin/plugin-operation.md#字段准备取决于操作输入)区分按主键加载和直接传包 |
| 字段类型、F7 或父子页回填 | [过滤与类型复核](references/error-review-patterns.md)、[弹窗与分录](references/dialog-entry-contract.md) |
| BOTP、工作流、Cache/MQ、水印或专用工具 | [专题索引](references/index.md) |
| 在线查平台 API、知识库或扩展点 | [配置与取证](references/rules/workflow.md) |

字段与挂载用 `kingdee-metadata-analyzer`，改包用 `kingdee-metadata-change`。SDK 用 `kingdee-sdk-helper`，报表用 `kingdee-report`，外部调用用 `kingdee-openapi-client`，日志用 `kingdee-observability`。

## 契约

`author` 限本地开发与验证。`diagnose-readonly` 只读授权目标。`execute-approved` 仅执行已授权环境、对象和动作，保留回滚条件，凭据脱敏。用户自行导入或测试时按约定交接。

## 交付门禁与输出

按[交付检查](rules/post-check.md)验证改动。单据或报表取数、过滤、写入变更须跑[读写门禁](rules/post-check.md#读写性能)。区分源码推断、SDK 依据、环境回读和业务实测。分别报告导入、部署、就绪与验收。提交、推送及发布依授权，交接查[交付证据](../kingdee-testing/references/delivery-evidence.md)。
