---
name: kingdee-cosmic
description: "开发、评审和排查苍穹 Java 插件、工作流、扩展点及服务端 OpenAPI，优化单据过滤和批量读写。报表取数、外部接口调用另有专用 Skill。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.5.0"
  tags: "kingdee, cosmic, java, plugin, BOS, SDK"
---

# Kingdee Java Extensions

> Cross-platform Agent Skill

先确认业务入口和挂载。沿用工程公开 API，新签名和事件语义以目标 SDK 为准。仅受托评审时只给意见。

## 任务路由与开发流程

| 任务 | 资料 |
| --- | --- |
| 审需求或选扩展点 | [方案评审](references/requirements-review.md)或[核对配置覆盖](rules/intent-routing.md)。已知插件类型可直接查[插件矩阵](rules/decision-matrix.md) |
| 开发或修改 Java 插件 | [开发流程](references/rules/plugin-dev-flow.md) |
| 单据读写、列表或 F7 过滤 | [实体读写](references/query-dataset.md)用平台事件、`QFilter` 和原保存操作。漏行或越权按[过滤链](references/diagnostics/issue-analysis.md)排查 |
| 选择回调、注册监听 | [事件生命周期](references/event-lifecycle.md) |
| 查字段与过滤类型、F7 或父子页回填 | [错误复核](references/error-review-patterns.md)、[弹窗与分录](references/dialog-entry-contract.md) |
| BOTP、工作流、Cache/MQ、水印或专用工具 | [专题索引](references/index.md) |
| 在线查平台 API、知识库或扩展点 | [配置与取证](references/rules/workflow.md) |

字段和挂载用 `kingdee-metadata-analyzer`，改包用 `kingdee-metadata-change`。查 SDK 用 `kingdee-sdk-helper`，报表用 `kingdee-report`，调用外部接口用 `kingdee-openapi-client`，采集日志用 `kingdee-observability`。

## 契约

`author` 限本地开发与验证。`diagnose-readonly` 只读授权目标。`execute-approved` 仅执行已授权环境、对象和动作，保留回滚条件，凭据脱敏。用户自行导入或测试时按约定交接。

## 交付门禁与输出

按[交付检查](rules/post-check.md)验证改动。单据或报表取数、过滤、写入还须跑[读写门禁](rules/post-check.md#读写性能)。区分源码推断、SDK 依据、环境回读和业务实测；导入、部署、就绪与验收分别报告。提交、推送及发布依授权，交接缺项见[交付证据](../kingdee-testing/references/delivery-evidence.md)。
