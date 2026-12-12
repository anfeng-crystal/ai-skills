---
name: kingdee-testing
description: "验证苍穹插件、接口和页面的业务行为，运行 Gradle 测试、本地启动、部署交接和清理。用平台 CLI 操作菜单、导入导出、集成云和调度，核对 OpenAPI 登记、验证 queryOpenApi 或创建增强型 Token 测试应用。不用于安全测试。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, java, testing, gradle, runtime"
---

# 苍穹测试与平台操作
> Cross-platform Agent Skill · 脚本路径相对本 Skill，平台命令从业务工程运行。

## 触发条件与验收输入

按验收点选择入口，复用同环境、同版本的有效证据。断言公开入口的业务结果和失败后的状态，平台行为用目标 SDK 或实际操作核实。

## 分场景测试流程

| 任务 | 入口与验收 |
| --- | --- |
| 插件、服务、集成 | [测试策略](references/test-strategy.md)按依赖选[单测与离线执行](references/unit-test-generation.md)、[隔离运行](references/cosmic-runtime-harness.md)或[回归](references/regression-playbook.md) |
| Gradle | 用 `scripts/run_gradle_tests.py` 跑[目标模块](references/test-strategy.md#gradle-验证)，核对实际执行的用例 |
| 菜单、单据、取包回导、集成云、调度、OpenAPI 登记只读核对 | 查[平台命令索引](references/platform-cli.md)和对应的[参数及结果](references/platform-cli-manual.md) |
| 第三方应用、清单接口 | 按目标工程和环境用 [api-app](references/platform-cli-manual.md#增强型-token-测试应用) 核对或创建测试应用。获准临时登记和授权时，用 [api-catalog verify](references/platform-cli-manual.md#清单接口验证) 验证并恢复。已有权限只需调用时，用 [OpenAPI 客户端](../kingdee-openapi-client/SKILL.md) |
| 报表穿透、列表、F7、分录、保存或跨端回写 | 从[指定页面](references/ui-testing.md)实测，复用 CLI 导出与回读 |
| 直接 HTTP 探测 | 依[请求范围](references/execution-contract.md)做[运行验证](references/dev-runtime-verification.md) |
| 打包、部署、本地启动、交接或清理 | 核对[交付证据](references/delivery-evidence.md)。明确要求启动就启动或复用匹配实例并验证就绪。用户自测时交接地址、版本和样本，保留至约定时点 |
| 仅造数或取号 | 按[前置数据流程](../kingdee-sql-and-data/references/test-fixtures.md)补齐条件并回读。取号无需启动或存草稿 |
| 服务器、容器、Monitor | 按[日志来源](../kingdee-observability/SKILL.md)取证 |

## 写入门禁与清理

以实际目标区分读、写、发布和清理授权，本地连生产也按生产范围。写前核对对象、输入、数量和恢复方式，超时先回读原记录或实例。只清理本次创建且获准清理的资产，本地清理不删除在线单据。

## 失败处理与验收输出

区分产品、测试和环境故障，修复后复跑受影响场景。分别报告构建、测试、服务就绪和业务验收的结果与缺口，脱敏凭据、会话和样本。
