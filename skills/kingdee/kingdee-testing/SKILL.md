---
name: kingdee-testing
description: "苍穹插件、接口与页面测试，本地启动、部署交接与清理，CLI 菜单、导入导出、OpenAPI 登记核对、集成云和调度操作。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, java, testing, gradle, runtime"
---

# Kingdee Testing & Platform Tools
> Cross-platform Agent Skill: use UTF-8, host-neutral paths and project commands.

按验收动作选下表一项，只查需要的命令或章节。复合任务沿用同一环境、样本和授权，已验证的步骤不重复执行。

| 需要完成的事 | 最短路径 |
| --- | --- |
| 取包、回导、菜单、单据、集成云、调度、OpenAPI 登记只读核对 | `scripts/kingdee-platform.py --env 环境 命令 --help`（`dev` 或 `prod`）。菜单用 `scripts/kingdee-menu.py`。不确定命令再查[索引](references/platform-cli.md#命令索引)，参数和结果见[手册](references/platform-cli-manual.md)对应小节 |
| 准备测试数据 | 直接用[数据库前置数据流程](../kingdee-sql-and-data/references/test-fixtures.md)。只补前提，回读后交给被测入口。取号不启动苍穹、不建草稿 |
| 验收列表、F7、分录、页面保存或跨端回写 | [页面验收](references/ui-testing.md)。CLI 已核实的导出和回读无需重复点击，页面行为仍由真实入口验证 |
| 本地启动、部署、打包、交接或清理 | [交付证据](references/delivery-evidence.md)。明确要求启动测试时按指定配置启动或复用并验证就绪，造数完成不能代替启动。用户自己测试时交接地址、版本和样本，保留至约定时点 |
| 插件、服务、集成、回归 | [测试策略](references/test-strategy.md)。按需选[单测](references/unit-test-generation.md)、[隔离运行](references/cosmic-runtime-harness.md)或[回归](references/regression-playbook.md)。`scripts/run_gradle_tests.py` 执行目标模块测试 |
| 直接 HTTP 探测 | 按[请求范围](references/execution-contract.md)选择 `local`、`dev-test`、`prod-readonly` 或 `approved-write`，依[运行验证](references/dev-runtime-verification.md)检查请求和结果 |

核对实际目标和副作用。本地进程连接生产仍按生产权限执行。读、写、发布和清理分别沿用已有授权，范围内连续执行。写前核对输入、对象、数量和恢复方式，超时先按原记录或实例回读。本地工程清理不删除在线单据，只清理由本次创建且允许清理的资产。

按业务预期核对真实结果。编译成功、`NO-SOURCE`、服务就绪和页面验收分别记录。区分产品、测试和环境故障，修复后复跑受影响场景。报告实际通过、未覆盖和残留，凭据、会话及业务样本脱敏。
