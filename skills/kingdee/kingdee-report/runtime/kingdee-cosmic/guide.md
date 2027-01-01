---
name: kingdee-cosmic
description: "开发、审查或排查苍穹 Java 插件、扩展点、工作流、服务端 OpenAPI、单据过滤、F7 性能及批量读写。报表口径、接口登记与外部调用除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.5.2"
  tags: "kingdee, cosmic, java, plugin, BOS, SDK"
---

# Kingdee Java Extensions

> Cross-platform Agent Skill

查询按业务键核挂载和入口，区分显示、编辑与落库。方案或评审只说明影响。开发先查平台能力和已有实现，沿原挂载补缺口。仅在用户明确要求时重构历史业务。

## 开发流程

局部修改一次读目标方法、直接调用和项目适用条款。长类按符号截取。已有依据足够就实施，缺什么查什么。只改条件时保留原调用，不为消警换接口。区分未传对象、字段为空和正常输入，保持其他分支的权限、状态和异常语义。编码或数值转换要核对输入范围和越界行为。

新增或存疑的调用和回调先用目标 SDK 批量核对所需签名。已核实的声明不重复追查，覆写用 `@Override` 并编译复核。

新业务在旧方法内也须合规。规则只维护一份，取数、加锁与写入来源可追溯。新增静态方法、内部类和工具类须有独立职责与调用者。显式导入，用短类名。常量和成员变量逐项声明，上方各写用途，项间空行。非空方法体、结束花括号和独立语句分行。

## 编译门禁与输出

工程根按模块只列本轮插件。Gradle 主源码用项目 JDK 和 SDK，一次完成编译、源码规范、弃用和 JDK 检查。

`python3 <SKILL_ROOT>/scripts/cosmic-post-check.py A.java [B.java ...] --strict --check-deprecation`

- 旧插件有存量问题时，读源码时将末尾两项换成 `--save-baseline 临时文件`，改后按原清单换成 `--baseline 同一文件`。基线是摘要，不读回正文。新文件单独验。只修新增问题，旧诊断单列，禁止压制。
- 改后同一轮核差异并执行检查，复用同版结果。按项目要求补齐构建、扫描和测试。输入校验、鉴权等触发 Semgrep 时限扫改动文件，离线用本地规则文件。核对退出码和覆盖范围。
- 验证正常、反例与原有分支，报结果和未验项。默认看摘要，遇到失败、[其他构建](rules/post-check.md#默认入口)或[差异验收](rules/post-check.md#差异验收)再查对应小节。

## 任务路由

按待解决的问题选读。报表口径已定、仅改 Java 插件时沿用上面的流程。

| 场景 | 入口 |
| --- | --- |
| 需求、选型与新插件 | [方案](references/requirements-review.md)、[原生规则](references/native-design.md)、[路由](rules/intent-routing.md)、[插件矩阵](rules/decision-matrix.md)、[骨架](references/java-scaffold.md) |
| 事件、授权、状态、附件、编号、删除或联动 | [开发与业务约束](references/rules/plugin-dev-flow.md)、[生命周期](references/event-lifecycle.md)、[事务动作](rules/post-check.md#事务动作核对) |
| 读写、过滤、引入与 F7 | [实体读写](references/query-dataset.md)、[回调](references/operation-import-f7.md)、[读写性能](rules/post-check.md#读写性能)。核权限与写入来源，大集合按单条核 SQL 和绑定上限 |
| 接口、在线查询与排障 | [OpenAPI](references/openapi-metadata-contract.md)、[配置与取证](references/rules/workflow.md)、[内网连接](references/rules/plugin-dev-flow.md#交付与排障)、[首次差异](references/diagnostics/issue-analysis.md#多入口与配置差异)、[案例](references/issue-analysis/examples.md) |
| 安全、设计文档及专项能力 | [安全审阅](references/security-review.md)、[交付](references/rules/plugin-dev-flow.md#交付与排障)、[专题索引](references/index.md) |

字段与挂载用 `kingdee-metadata-analyzer`，改包用 `kingdee-metadata-change`。仅在声明或版本不确定时用 `kingdee-sdk-helper`。报表口径用 `kingdee-report`，登记与授权用 `kingdee-platform`，外部调用用 `kingdee-openapi-client`，日志用 `kingdee-observability`。

## 权限契约

`author` 限本地开发与验证。`diagnose-readonly` 只读授权目标。`execute-approved` 仅执行已授权环境、对象和动作，保留回滚条件，凭据脱敏。用户自行导入或测试时按约定交接。
