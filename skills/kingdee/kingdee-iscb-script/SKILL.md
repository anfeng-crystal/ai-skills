---
name: kingdee-iscb-script
description: "排查集成云同步、触发条件、分支和映射，编写或校验 ISCB 脚本、值转换及嵌入 SQL，解析服务流程 DTS/ZIP，绘制或核对画布、转移线和评审副本。在线传输、启用和查实例用 kingdee-platform。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.3.3"
  tags: "kingdee, ISCB, integration, DSL, script"
---

# 集成云 ISCB 与 DTS
> Cross-platform Agent Skill

## 按脚本位置选择路由与模式

联调前逐向核对环境、映射、授权和恢复条件。已有定义先按环境、版本和摘要逐份核对，只补缺失或不符项。字段变更沿表列、元数据、集成对象追到流程及发布版本，保留各环境数据源。只读准备不触发测试。叫停后保留未发布草稿，按已有证据交接条件原文和未核项，分别核实业务消息是否投递、交接材料是否送达。

查同步先区分源端写库、事件发出与订阅命中。按同一业务键和方向追到原实例，核实实际分支和最终状态，再逐字段回读两端库值。连接成功、创建实例、执行到写入节点都不足以证明同步完成。查实例及获准执行用 `kingdee-platform`，逐笔核值用 `kingdee-sql-and-data`。

同一流程兼有写入和删除时，核对转移线能否分别进入写入、删除或跳过分支。区分进入节点、收到的主键和实际影响行数。事件驱动的删除要同时确认删除事件、源端确已删除和目标键属于本次对象。查询异常或映射不清时停止删除。

数据归属要以节点实际操作的表、关联键和引用关系为依据。只知共享对象数量时，各节点归属仍待核，不能按名称、排列顺序或数量指定哪些属于共享对象。先清理已确认的专属关联，最后处理主记录。共享对象只解除引用。

沿用已有变量、对象结构和上下游标识。仅解释时不运行或写入。生成或修复时给一种最小写法，按位置和任务要求校验，说明验证层级、发现和缺口。运行日志与 Trace 用 `kingdee-observability`，服务端脚本插件用 `kingdee-kingscript`，外部调用用 `kingdee-openapi-client`。

## 流程画布

有原包且要求绘图或重排预览时，先用本 Skill 的现成命令生成完整离线图。命令路径相对本文件所在目录，输入、输出可传绝对路径。优先复用结果，按要求修正具体差异。

```sh
python3 scripts/analyze_service_flow.py "原包.dts" --flow "流程编码" --format html --output "预览.html"
```

按[画布核对](references/flow-canvas.md)逐条比对真实 `links`、去向与线上标题。并行或连续取数不能擅自改成互斥。节点名含“结束”不代表流程终点。按[预览核验](references/flow-canvas.md#预览核验)用现有浏览器查看文字、走线、汇合和跳转。受限进程只做本地结构核对，交宿主打开成品。只要预览就交预览。仅调布局时用 `scripts/check_flow_layout.py` 核实非布局字段未变，按环境分别核实修改前后的草稿、发布版本和启用状态。导入、发布、启用和执行分别按授权处理。

## 脚本与映射

涉及同步或联调时，按[事件与回写](references/outbound-field-contract.md#事件与回写)核对受影响整单、反向允许字段、回触与恢复条件。

在本 Skill 目录运行。脚本或表达式由标准输入传入，或将 `--stdin` 换成文件路径。退出码 0 也可能含警告，核对发现和编译状态。

| 位置 | 本地入口与证据 |
| --- | --- |
| 普通脚本，未确认平台上下文时默认 | `python3 scripts/iscb_skill_validator.py check-script --mode engine --stdin --runtime` 静态检查并用 JAR 编译，不执行。仅静态检查时去掉 `--runtime`。仅明确要求或已授权运行时用 `run-script` 取实际返回值或错误 |
| 数据集成、值转换、服务流程节点、自定义 API、WebAPI | `python3 scripts/iscb_skill_validator.py check-script --mode platform --stdin` 仅弱预检。按[上下文表](references/context-routing.md)核对入参、节点变量和连接别名。缺项只给参考脚本，列出待补齐和平台验证项 |
| 直接赋值宏、聚合链和分录选择器 | `python3 scripts/iscb_skill_validator.py check-script --mode mapping --stdin`。只交付表达式，不加 return、分号或 JAR 编译。生成 ID 的字段不能兼作候选键 |
| 直接赋值或固定比较值中的 `<%...%>` | 按[映射语法与版本](references/data-mapping-expressions.md)保留容器，依上下文预检内层。完整映射在目标编辑器验证，不凭内层结果或工具拒绝推断平台支持情况 |

## 上下文核对与校验门禁

`src`、`tar`、`param` 可能是局部变量或属性。服务流程按已知 `$process` 和实际别名写，不预设连接为 `cn`。按目标版本核对依赖、导出或官方声明，主版本不证明后续补丁可用。证据不足或冲突只暂停相关实现，继续独立校验和说明。

- 普通脚本查[写法](references/patterns.md)、[类型与集合](references/conventions.md)或[语法](references/syntax-complete.md)。[引擎函数](references/functions-engine.md)按 `scripts/engine_api_manifest.json` 核实大小写、全局函数和命名空间。编译或运行以 `scripts/script_runtime_real.py` 和 `assets/isc-iscb-util.jar` 为准。
- 平台名称查[官方目录](references/functions-platform-official.md)和 `scripts/platform_api_manifest.json`。按对象查[函数](references/functions-platform.md)、[服务](references/functions-platform-services.md)和[资源](references/resources.md)。本地 JAR 不证明平台或映射兼容。
- `bizQuery` 首参用已确认的连接对象，不能传字符串别名。SQL、路由、缓存和 DataLoader 见[数据库规则](references/database-platform-rules.md)，参数化读写见[DML 合同](references/database-dml-contract.md)。实体、字段和 dbRoute 用 `kingdee-metadata-analyzer` 核实。外发报文字段和样本来源见[外发合同](references/outbound-field-contract.md)。

## DTS 解析流程与输出

用 `python3 scripts/analyze_service_flow.py <flow.dts-or-zip> --flow <exact-number> --format json` 只读解析，按真实 links 还原拓扑。同号多条、定义损坏或断链时保留诊断，不猜目标。分页、摘要、脱敏与改包查[流程合同](references/service-flow-runtime.md)，优化及评审副本再查[版本经验](references/service-flow-experience.md)。

自动改包只接收每行一个对象的纯 DTS。按节点对象 ID 定位作用域和脚本，保留版本原类型。用 `snapshot` 固定原件。用 `inspect` 对照清单的对象路径、节点 ID、版本和原件、脚本、替换件摘要，一致才可 `generate`，漂移即停并重新核验。只生成独立评审副本，不覆盖原包。结构通过不能证明已导入、发布或执行。

## 保存与执行门禁

- 修改普通脚本保留无关改动。仅在要求本地交付或已有写入授权和路径时保存。只给目录用 `generated-script.iscb`，新文件避开同名目标。见[保存和校验边界](references/context-routing.md)。
- `offline` 不外调，`validate` 按上表。线上只读 `run-readonly` 核对授权、环境、资源、对象、过滤和上限。写入 `run-approved` 还要核对范围、最大影响行数、预检和恢复方案。复用完整授权，缺项标记 `contract_incomplete`，只阻塞相关动作。日志、文件和答复隐去凭据、内部地址与连接串。
- 在线操作查[平台命令索引](references/platform-cli.md)，核对启停或发布状态用 `service-flow show 流程编码 --db-only`。仅查状态不取包。超时先核原任务或实例。维护或分发本 Skill 才读[回归与 Java 基线](references/maintenance.md)。
