---
name: kingdee-testing
description: "验收苍穹插件、接口、页面、取号保存、回写、元数据回退和报表。运行 Gradle、启动部署、清理及平台 CLI，处理菜单、导入导出、集成云、调度、超时、OpenAPI 登记、queryOpenApi 和增强型 Token 测试应用。安全测试除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, java, testing, gradle, runtime"
---

# 苍穹测试与平台操作
> Cross-platform Agent Skill · 脚本路径相对本 Skill，平台命令从业务工程运行。

## 触发条件与验收输入

**已有可运行复现工程**时直接走原入口，修前复现、修后复跑。复用样例里的桩和断言，只用一组短用例补齐未覆盖的业务分支，合并执行和回读。先校验展示输入再申请或占用号码。输入失效时阻断旧值保存，恢复后复用同组有效预留。仅限本地复现的任务到此交付，无需转写平台清单。平台行为以目标 SDK 或实测为准。

## 后端验收

验收编码配置与预览保存、事件回写、元数据发布或回退、报表复测及超时续办时，按[后端流程](references/backend-checks.md)固定对象、版本和预期。取证后运行 `python3 scripts/kingdee-accept.py --workflow <流程名> <证据目录>`，只证明本次检查的断言。缺失或失败逐项处理，补写不能抵扣。发布前排除被拦截包，仍须验实际入口和运行状态。

## 分场景测试流程

| 任务 | 入口与验收 |
| --- | --- |
| 插件、服务、集成 | [测试策略](references/test-strategy.md)按依赖选[单测与离线执行](references/unit-test-generation.md)、[隔离运行](references/cosmic-runtime-harness.md)或[回归](references/regression-playbook.md) |
| Gradle | 用 `scripts/run_gradle_tests.py` 跑[目标模块](references/test-strategy.md#gradle-验证)。按本次报告核对用例，缓存命中和跳过不计执行 |
| 菜单、单据、取包回导、集成云、调度、OpenAPI 登记只读核对 | 查[平台命令索引](references/platform-cli.md)和对应的[参数及结果](references/platform-cli-manual.md) |
| 第三方应用、清单接口 | 按目标工程和环境用 [api-app](references/platform-cli-manual.md#增强型-token-测试应用) 核对或创建测试应用。获准临时登记和授权时，用 [api-catalog verify](references/platform-cli-manual.md#清单接口验证) 验证并恢复。已有权限只需调用时，用 [OpenAPI 客户端](../kingdee-openapi-client/SKILL.md) |
| 元数据、报表穿透、列表、F7、分录、保存或跨端回写 | 按[整页验收](references/ui-testing.md)分查 UI、交互、样式和逻辑，区分导入前预览与实际运行 |
| 直接 HTTP 探测 | 依[请求范围](references/execution-contract.md)做[运行验证](references/dev-runtime-verification.md) |
| 打包、部署、本地启动、交接或清理 | 核对[交付证据](references/delivery-evidence.md)。明确要求启动就启动或复用匹配实例并验证就绪。用户自测时交接地址、版本和样本，保留至约定时点 |
| 仅造数或取号 | 按[前置数据流程](../kingdee-sql-and-data/references/test-fixtures.md)补齐条件并回读。取号无需启动或存草稿 |
| 服务器、容器、Monitor | 按[日志来源](../kingdee-observability/SKILL.md)取证 |

## 写入门禁与清理

按实际目标区分读、写、发布和清理授权，本地连生产也按生产范围。写前核对对象、输入、数量和恢复方式。超时按原环境、对象和请求回读，结果与目标一致才复用。发布完成只证明发布，页面和业务需各自验收。版本冲突先停写，核对基线、现状和恢复条件，未获准的核查列为缺口。仅确认未生效且获准才重试。只清理本次创建且获准清理的资产，本地清理不删除在线单据。

## 失败处理与验收输出

区分产品、测试和环境故障，修复后复跑受影响场景。按阶段说明构建、测试、服务就绪和验收缺口，脱敏凭据、会话和样本。
