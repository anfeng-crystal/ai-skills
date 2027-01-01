---
name: kingdee-testing
description: "设计和运行苍穹插件、服务、接口、页面及报表测试，核对取号、回写、发布依赖、回退和超时恢复。涵盖离线运行、Gradle、启动、部署交接、清理和真实菜单验收。仅操作平台时使用内置平台命令。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, java, testing, gradle, runtime"
---

# 苍穹测试与业务验收
> Cross-platform Agent Skill · 脚本路径相对本 Skill，运行与部署沿用目标工程入口。

## 触发条件与验收输入

核对预期、版本、身份、入口与初态。只执行平台命令或查回执用[平台指南](runtime/kingdee-platform/guide.md)，服务操作按[KCS 服务核验](references/delivery-evidence.md#kcs-服务核验)执行。按已知入口直接验，只查缺参。已有项目启动与构建命令就沿用。按当前步骤查控件或脚本说明，同页一次读所需字段，复用定位和结果。原始回执本地过滤，仅返回差异与证据。

## 页面与业务验收

指定浏览器和会话优先，否则用独立 ego-browser 空间。保护原页与未保存内容。遇编辑锁先核占用，允许查看时可用原生查看态，注明未验写入。

- 菜单、角色、穿透及整页从实际入口验 PC 或移动端，核对目标表单和可见内容。用 `scripts/kingdee-menu.py --env dev 表单标识` 或 `--lookup "完整菜单名"` 定位，唯一且获准导航时加 `--open --task-space 空间编号`。直达页不能证明菜单可达。
- 有权独立验流转时，即使未挂菜单也可用原生列表或平台操作。普通 PC 列表按当前站点的 `/ierp/?formId=bos_list&billFormId=表单标识&type=list` 打开，先核对实际列表类型、身份、组织和对象。菜单缺失单列。指定唯一入口、无权或身份不符时不改道。

按绝对路径导入 `scripts/pc-controls.mjs`。用 `pcForm(page,formId)` 的 `describe()` 找控件、`read(键数组)` 读值、`assertState(断言)` 验显隐、可编辑性、原文和占位符。原页与重开分别取证。单页小报表用 `readReport(page,formId,列键数组)` 取 total、rows、headers、fields，含滚动和纵向合并。实测报表下载用 `exportReport(page,formId,新文件绝对路径)`，仅验实际下载非空可传 `null`。同范围和快照复用原件。整应用按[应用取包](references/ui-controls.md#应用取包)从回执取件，超时查原任务。工具回归用离线样本，不向用户浏览器下载测试文件。

[整页、设计器、F7、分录和跨端](references/ui-layout.md)按任务分验 UI、交互、样式与逻辑。缺控件参数查[脚本用法](references/ui-controls.md)，进错页或打不开查[入口排障](references/ui-testing.md)。反馈按原编号关联截图、实际逻辑、预期和证据，分列保留、取消、暂缓和未验。按[回归范围](references/backend-checks.md#回归范围)用 `requiredCases` 查漏。缺角色或样本只标受影响项。

## 分场景测试流程

| 任务 | 入口与验收 |
| --- | --- |
| 评审、盘点 | 按同版需求、设计、实现分列差异、冲突、未说明和缺证。沿映射核实际表列，盘点止于缺口。已有记录按业务键核写入、事件、实例和对端回读 |
| 上线审核 | 有 bindings.json 用 `python3 scripts/kingdee-accept.py --workflow release 证据目录`，核整批 ZIP、指定提交和运行 JAR。按 issues 和 dependency_links 暂缓阻断项及依赖，单核字段兼容和剩余项。见[发布与回退](references/backend-checks.md#发布依赖与局部回退) |
| 插件、服务、集成 | 沿工程入口复现，复用断言补分支，独立算预期，仅模拟外部依赖。以实际 SDK 或实测为准。见[单测与离线](references/unit-test-generation.md)、[隔离运行](references/cosmic-runtime-harness.md)或[回归](references/regression-playbook.md)。本地复现无需平台清单 |
| Gradle | 核[目标模块](references/test-strategy.md#gradle-验证)本次报告。Java 改动复用同版源码检查和弃用诊断，缓存或跳过单列。缺项目入口用 `scripts/run_gradle_tests.py` |
| 平台、HTTP、日志 | 用[平台命令](runtime/kingdee-platform/references/platform-cli.md#命令索引)取包、导入、查实例或临时登记并恢复。直接 HTTP 依[请求范围](references/execution-contract.md)做[运行验证](references/dev-runtime-verification.md)。服务器、容器和 Monitor 用[日志指南](runtime/kingdee-observability/guide.md) |
| 打包、部署、启动、清理 | 按[交付证据](references/delivery-evidence.md)核对。要求启动则启动或复用匹配实例并验就绪。用户自测时保留地址、版本和样本至约定时点 |

## 后端验收

定义查元数据库。已知路由复用[只读查询](runtime/kingdee-platform/references/platform-cli-manual.md#只读查询)，避免重写连接。核业务库用 `python3 scripts/resolve-business-db.py --config ok-cosmic.dev.json --environment dev 实体甲 实体乙`，环境与配置配套。核实 verified 后在本地读 results 的 entity、database、schema、table，勿输出连接信息。按[后端流程](references/backend-checks.md)用 `python3 scripts/kingdee-accept.py --workflow 流程名 证据目录`，只证明已验断言。按业务键复算上下游，快照用 `delta`，脱敏实值加 `--values`。按约定分计首开、复查和导出。条件和版本不变时复用回执。

HTTP 与平台 Python 客户端仅对直连内网默认跳过证书校验，公网、代理和未知地址默认校验。用 `KINGDEE_TLS_VERIFY=1` 或 `KINGDEE_CA_FILE` 指定的可信 PEM 强制校验。

## 写入门禁与清理

按[样本与编号](references/preparation.md#业务样本与编号)核实必填、引用、权限和初态。仅取主键不启动苍穹或建草稿。验新建取号用独立会话和新样本，自动编号省略单号和主键。区分取号初值、正式编号与持久主键。

按头行主键分验保存、提交、审核、下游、撤销、库存、账表和反写。拒绝时核原因及无局部写入，锁超时不等于无权限。依[平台写入与超时恢复](runtime/kingdee-platform/references/platform-cli.md#写入与超时恢复)核原请求和持久终态。短时读到旧值不能重放，版本冲突停写。临时权限与业务状态分别记原值，按授权恢复并回读。仅清本次临时副本，保留原件、交付、回滚和验收证据。

删除按原映射核设计、运行、实际表列和保留数据。只删界面须保留字段和数据。空表、空值或页面消失不能证明物理删除。残留、缺证标未完成并说明原因。

## 失败处理与验收输出

按原 Trace、实例、版本和回读区分产品、测试与环境故障。修后回读新版本，沿原入口、输入和判据复跑失败项及同类正反例。分列类型检查、原生引擎或 JVM 复现、模拟和实测。脱敏交接主责、环境、版本、已验、恢复和缺口。任务或版本变化时复核影响。
