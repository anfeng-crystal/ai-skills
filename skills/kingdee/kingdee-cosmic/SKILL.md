---
name: kingdee-cosmic
description: "开发、审查或排查苍穹 Java 插件、扩展点、工作流、服务端 OpenAPI、单据过滤和批量读写。报表口径、接口登记与外部调用除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.5.0"
  tags: "kingdee, cosmic, java, plugin, BOS, SDK"
---

# Kingdee Java Extensions

> Cross-platform Agent Skill

先定位实际 Java 调用链或回调，只读相关方法、绑定及调用方。复用已核实的扩展点和签名。局部修改给出差异和受影响行为，公共逻辑或跨入口约束有变时查全调用范围。

判断归属或口径时，分别核对需求指定的位置、实际生效的入口和取值依据。新对象可与目标环境同类对象交叉核实归属。跨系统分清各字段以哪一端为准。按对象、角色、单据状态和动作核实现有入口。原生操作、权限、业务或界面规则已覆盖的部分直接保留。只为缺失的行为选扩展点，局部修复沿原挂载处理。沿用工程公开 API，签名和事件语义查目标 SDK。仅评审时只给意见。

排查多入口行为、漏行或规则差异时，从同一对象的等价初态查[首次差异](references/diagnostics/issue-analysis.md#多入口与配置差异)。

建档、匹配或关联变更先核[业务键与依赖关系](references/requirements-review.md#建档与依赖关系)，区分条件不全、未命中和已有记录。

## 任务路由与开发流程

| 任务 | 资料 |
| --- | --- |
| 需求与扩展点 | [方案评审](references/requirements-review.md)、[配置覆盖](rules/intent-routing.md)。已知类型查[插件矩阵](rules/decision-matrix.md) |
| 开发或修改插件 | [开发流程](references/rules/plugin-dev-flow.md)。仅服务端接口查 [OpenAPI 映射](references/openapi-metadata-contract.md) |
| 单据读写、列表或 F7 过滤 | [实体读写](references/query-dataset.md)用平台事件、`QFilter` 和原保存操作。漏行或越权查[过滤链](references/diagnostics/issue-analysis.md) |
| 回调与监听 | [事件生命周期](references/event-lifecycle.md)。跨入口校验先说明现有挂载覆盖和漏掉哪些入口，再找共用的服务端操作。[字段准备](references/base/plugin/plugin-operation.md#字段准备取决于操作输入)区分按主键加载和直接传包 |
| 字段类型、F7 或父子页回填 | [过滤与类型复核](references/error-review-patterns.md)、[弹窗与分录](references/dialog-entry-contract.md) |
| BOTP、工作流、Cache/MQ、水印或专用工具 | [专题索引](references/index.md) |
| 在线查平台 API、知识库或扩展点 | [配置与取证](references/rules/workflow.md) |

字段与挂载用 `kingdee-metadata-analyzer`，改包用 `kingdee-metadata-change`。仅在声明或版本不确定时用 `kingdee-sdk-helper`。报表口径用 `kingdee-report`，登记与授权用 `kingdee-platform`，外部调用用 `kingdee-openapi-client`，日志用 `kingdee-observability`。

## 契约

`author` 限本地开发与验证。`diagnose-readonly` 只读授权目标。`execute-approved` 仅执行已授权环境、对象和动作，保留回滚条件，凭据脱敏。用户自行导入或测试时按约定交接。

## 交付门禁与输出

按[交付检查](rules/post-check.md)验证改动。单据或报表取数、过滤、写入变更须跑[读写门禁](rules/post-check.md#读写性能)。区分源码推断、SDK 依据、环境回读和业务实测。涉及导入或部署时，分开核实部署状态、服务就绪和业务结果，指标含义未明时只记录原值。修订已有设计文档时，从原版另存，沿用样式和修订历史，按确认要求逐项核对实际实现与验收记录。提交、推送及发布依授权，交接查[交付证据](../kingdee-testing/references/delivery-evidence.md)。
