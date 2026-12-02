---
name: kingdee-testing
description: "用本地 CLI 操作苍穹 DEV 平台，定位菜单、导入导出、管理集成云与调度，或在生产做限定只读核查；设计和执行插件、服务和集成测试，使用 Gradle 或平台回读验证结果。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, java, testing, gradle, runtime"
---

# Kingdee Testing
> Cross-platform Agent Skill: use UTF-8, host-neutral paths, and current project commands.

## 职责与交接

开发任务按所需平台动作调用下方 CLI，完成取包、配置、回导或产物交付。测试任务把业务验收点转为可执行检查，区分产品缺陷、测试缺陷和环境问题。源码修复与 `kingdee-cosmic` 协同；需要实测页面控件、F7 或分录交互时交 `kingdee-ui-testing`；多日志 Trace、慢 SQL、N+1、线程/GC 交 `kingdee-observability`。

任务包含业务验收时，先确认由谁执行。用户说“我来测试”时，完成授权的本地检查、构建和环境就绪，保留其页面/业务操作；“总体检查”不自动撤销该分工。用户要求代理实测时按下述运行合同执行，不能用计划或静态检查冒充实测。

## 范围与证据合同

| 模式 | 范围 | 必要事实 |
| --- | --- | --- |
| `local` | 静态、单元测试、Gradle、隔离 harness | 项目、窄测试目标；网络探测仅 loopback |
| `dev-test` | 指定 DEV/TEST 的只读运行验证 | 环境、目标对象或接口、范围标识、预期证据 |
| `prod-readonly` | 已授权生产范围的只读验证 | 授权、环境、时间/记录边界、脱敏 |
| `approved-write` | 任务明确授权的业务写操作 | 环境、动作、对象、输入来源、范围与上限、恢复及结果核对 |

从当前指令、项目配置和连接器恢复已有事实，不让用户重复可查值；凭据存在不代表获授权。运行前读[执行合同](references/execution-contract.md)。直接发 HTTP 请求时按合同核对方法、URL、路径及请求数上限。调用平台 CLI 时按命令、选项、业务对象和对应操作上限确定范围，由命令处理原生传输。授权覆盖的步骤继续执行，不逐次确认；越出目标、动作、记录、路径或时间范围则停在边界。凭据仅在运行内存使用，不进入输出或资产。

## 平台开发操作与测试

平台操作优先从本 Skill 目录调用 `scripts/kingdee-dev.py` 或菜单脚本；业务目录是工作目录。按目标环境、动作和验收点选择命令，以退出码、业务断言和必要产物核对结果。部分命令自行驱动原生页面，不需要代理重复导航、截图或点击。仅对命令未覆盖的已授权步骤选择其他入口；页面体验按 UI 测试合同验收。命令、参数与结果字段见[命令索引](references/platform-cli.md)和[操作手册](references/platform-cli-manual.md)。

| 开发或验证任务 | 操作与结果核对 |
| --- | --- |
| 菜单能定位到目标页面 | `scripts/kingdee-dev-menu.py 表单标识` 比对设计态、运行态路径和打开类型。集成管理用 `integration-menu --group 分组 --form 表单标识`，调度或 OpenAPI 用 `platform-menu`。验证页面行为时把路径交给 UI 测试。 |
| 元数据、模板、单据 | 普通页面 ZIP 用 `metadata export` 取原包、`inspect` 检查候选、授权后 `import` 回导。结果为 `needs_runtime_check` 时，设计态已匹配，按授权从实际入口核对候选行为；勿按退出码重传。导入导出模板用 `template` 查询、配置或下载，单据数据用 `bill import/export`。导入前后按同一编码执行 `bill check 表单 编码 --expect absent` 或 `--expect present`；验证改值再回读实际字段。打印或导出检查产物内容。 |
| 插件用例、转换、工作流 | 本地先用目标模块 Gradle 检查用例结果。受权运行已登记的 `junit 用例编码` 时，核对本次新结果、用例数和断言。`conversion-check` 核对指定字段对，`workflow-check` 核对发布定义；业务回写另按同一单据回读。 |
| 服务流程、数据集成、调度 | 先 `service-flow show/resources`、`data-integration show` 或 `resource schedule-plan` 取基线。获准触发后跟踪同一实例、执行或作业，以终态、预期输出和目标记录断言；超时先 `wait`、`trigger-wait` 或回读运行记录。 |
| API、异常与副作用 | 接口定义用 `api-inspect` 或对应命令族的 `show`。需要容器证据时，用同一 TraceId、带时区的时间窗与结果上限调用 `logs query`。业务库取证复用 `kingdee-sql-and-data` 已核实的映射。 |

按实际副作用选择模式。`junit` 和 `schedule-detect` 会执行作业，菜单 `--preview` 会填写表单，在线导入 `--parse-only` 会上传文件并建立任务。导入可用 `--expect-count` 校验业务编码数，用 `--expect-sha256` 校验工作簿版本。环境、数据或输入不符时停止写入。超时后按已有任务号回读状态。

## 测试任务的验证流程

1. **建立验收映射**：`业务结果 → 受影响调用链/分支 → 检查和断言 → 证据/缺口`。失败时保存命令、断言、堆栈和位置，区分编译、测试逻辑、产品、依赖、元数据或运行问题。按变更选择正常、空值、边界、失败、状态和副作用，不机械穷举。
2. **确认平台事实**：字段/入口复用有效 analyzer inventory，缺失或范围不足才补查；API 交 `kingdee-sdk-helper`。测试基类、断言、JDK 与 SDK 使用实际项目合同，`SvcUnitTest*` 只是条件化示例，不默认要求，也不靠无来源黑名单判废弃。
3. **选择最小有效检查**：纯逻辑优先单元测试；平台事件核对独立的 SDK/客户端/运行证据再设输入。回调只注入实现期待的枚举、自己比较自己或只断言无异常，不能证明真实链路；至少观察本次相关的保存调用、错误、返回/关闭或刷新结果。
4. **修正并复核**：授权内做最小产品/测试修改，按[测试策略](references/test-strategy.md)复用已有用例。先定 `task-local`/`formal` 归属，再生成资产；针对性检查通过后，只有共享影响、残余缺口或项目规则要求才扩大回归，不隐藏既有失败。
5. **执行对应运行验证**：仅在任务范围和模式要求时做真实入口/数据核对；用户保留的验收不代做。模拟、静态、目标编译、运行和用户验收各留各的证据。
6. **交付并清理**：按[交付证据](references/delivery-evidence.md)核对包、部署与临时资产。环境恢复不等于业务通过，完成当前授权的验证点后交付。

## 测试质量

- 拒绝假断言、自比较、吞异常、未达到断言的测试、Mockito 通配导入和泄漏的 `MockedStatic`；保留常量/枚举，不用字符串伪造缺失平台符号。
- 目标版本沿用任务，测试实际类路径必须匹配；7.0 不能以 8.0 索引、桩或异版编译证明兼容。不为通过测试升级依赖；实际 JAR 足够时不重复索要补丁，冲突只阻塞相关结论。
- `test NO-SOURCE` 表示未执行测试；编译成功不能证明事件映射、权限、事务或保存生效。部署请求返回也不等于服务恢复或页面验收。
- `formal` 仅限用户要求交付测试源码，或产品修复确需长期回归且项目策略允许；一次性探测、harness、夹具属于 `task-local`。交付前按本轮创建记录精确清理，不凭 Test/Probe 文件名删除已有资产。
- Git 提交、推送和在线变更沿用主任务授权。已授权的 DEV 平台配置或导入由对应开发 Skill 确认对象、输入和回退方式，直接调用本 Skill 的命令执行并回读，保持原业务写入范围。证据去除凭据、会话、租户/人员标识、内网地址、连接串、SQL 参数和业务样本。

## 按需资料与工具

- 单元测试：`references/unit-test-generation.md`；覆盖映射：`testcase-completeness.md`；策略/批量补测：`test-strategy.md`；回归：`regression-playbook.md`（均在 references/ 下）。
- 运行：`references/execution-contract.md`、`cosmic-runtime-harness.md`、`dev-runtime-verification.md`；元数据：`references/metadata-driven-testing.md`；API/跨模块：`references/deprecated-api-blacklist.md`、`cross-module-allowed.json`。
- `scripts/run_gradle_tests.py` 跑明确模块任务，解析不明先 `--dry-run`；`scripts/run_dev_probe.py --dry-run` 校验运行合同；`collect_runtime_evidence.py`、`create_test_harness.py` 只写明确输出目录（均在 scripts/ 下）。

## 输出

用中文报告验证结论、必要诊断/改动、实际检查及其来源、既有失败和剩余缺口。用户验收通过按其确认记录，不冒称代理亲自操作；未经运行的场景明确未验证，不以检查数量代替质量。
