---
name: kingdee-iscb-script
description: "编写、解释和校验金蝶集成云 ISCB 脚本、值转换、字段映射与嵌入式 SQL，解析服务流程 DTS/ZIP 并制作评审副本。运行日志、审批流程和 KingScript 插件另有入口。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.3.3"
  tags: "kingdee, ISCB, integration, DSL, script"
---

# 集成云 ISCB 与 DTS
> Cross-platform Agent Skill

## 按脚本位置选择路由与模式

按脚本所在位置选校验方式。沿用现有变量、对象结构和上下游标识。只解释或预览时不编译、运行或落盘。生成、修复时给一种最小写法，依据脚本类型和任务要求安排静态检查和编译，报告实际层级、发现和未验证项。运行日志与 Trace 用 `kingdee-observability`，服务端脚本插件用 `kingdee-kingscript`，外部客户端调用用 `kingdee-openapi-client`。

## 脚本与映射

在本 Skill 目录运行下列命令。脚本或表达式经标准输入传入，也可把 `--stdin` 换成文件路径。

| 位置 | 本地入口与证据 |
| --- | --- |
| 普通脚本，未确认平台上下文时的默认选择 | `python3 scripts/iscb_skill_validator.py check-script --mode engine --stdin --runtime` 做静态检查和 JAR 编译，不执行脚本。只查静态时去掉 `--runtime`。仅在明确要求或已有运行授权时用 `run-script` 取实际返回值或错误 |
| 数据集成、值转换、服务流程节点、自定义 API、WebAPI | `python3 scripts/iscb_skill_validator.py check-script --mode platform --stdin` 仅做弱预检。按[上下文表](references/context-routing.md)确认入参、节点变量和连接别名，缺项只给参考脚本，列出需在目标平台补齐并验证的内容 |
| 直接赋值宏、聚合链和分录选择器 | `python3 scripts/iscb_skill_validator.py check-script --mode mapping --stdin`。只交付表达式，不加 return、分号或 JAR 编译。生成 ID 的字段不能兼作候选键 |
| 直接赋值或固定比较值中的 `<%...%>` | 按[映射语法与版本](references/data-mapping-expressions.md)保留容器，按真实上下文单独预检内层。完整映射须在目标编辑器验证，不能用内层结果或工具拒绝推断平台支持情况 |

## 上下文核对与校验门禁

`src`、`tar`、`param` 等名称也可能是局部变量或属性。服务流程按已知 `$process` 和实际资源别名写，不能默认连接叫 `cn`。平台实现沿用已确认版本，核对目标依赖、导出或适用的官方声明。主版本不能证明后续补丁可用。冲突或缺证据时只暂停依赖该接口的实现，保留独立校验和说明。

- 普通脚本查[写法](references/patterns.md)、[类型与集合](references/conventions.md)或[语法细节](references/syntax-complete.md)。[引擎函数](references/functions-engine.md)按 `scripts/engine_api_manifest.json` 核实大小写、全局函数和命名空间。编译或运行以 `scripts/script_runtime_real.py` 和 `assets/isc-iscb-util.jar` 为准。
- 平台名称查[官方目录](references/functions-platform-official.md)与 `scripts/platform_api_manifest.json`。按调用对象查[函数](references/functions-platform.md)、[服务](references/functions-platform-services.md)和[资源](references/resources.md)。本地 JAR 不能证明平台或映射兼容性。
- `bizQuery` 首参用已确认的连接对象，不能传字符串别名。SQL、路由、缓存和 DataLoader 见[数据库规则](references/database-platform-rules.md)，参数化读写见[DML 合同](references/database-dml-contract.md)。实体、字段和 dbRoute 用 `kingdee-metadata-analyzer` 核实。外发报文字段和样本来源见[外发合同](references/outbound-field-contract.md)。

## DTS 解析流程与输出

用 `python3 scripts/analyze_service_flow.py <flow.dts-or-zip> --flow <exact-number> --format json` 只读解析，按真实 links 还原拓扑。同号多条、定义损坏或断链时保留诊断，不猜目标。按[流程合同](references/service-flow-runtime.md)处理分页、摘要、脱敏输出与改包。优化或生成评审副本再查[版本经验](references/service-flow-experience.md)。改包按 snapshot、inspect、generate 核对哈希，只生成独立评审副本，绝不覆盖原包。结构通过不能证明已导入、发布或执行。

## 保存与执行门禁

- 指定修改普通脚本时保留无关改动。要求本地交付或已有写入授权和路径时才保存，只有目录时用 `generated-script.iscb`。新文件避开同名目标。详见[保存和校验边界](references/context-routing.md)。
- `offline` 不外调，`validate` 按上表。线上只读 `run-readonly` 核对授权、环境、资源、对象、过滤和上限。写入 `run-approved` 还要核对范围、最大影响行数、预检和恢复方案。复用完整授权，缺项标记 `contract_incomplete`，只阻塞相关动作。日志、文件和答复隐去凭据、内部地址与连接串。
- 在线操作查[平台命令索引](../kingdee-testing/references/platform-cli.md#命令索引)，按对象选择导出和回导命令。超时先按任务或实例回读，避免重复执行。维护或分发本 Skill 才读[回归与 Java 基线](references/maintenance.md)。
