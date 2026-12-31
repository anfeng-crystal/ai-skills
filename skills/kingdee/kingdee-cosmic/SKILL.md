---
name: kingdee-cosmic
description: "开发、审查或排查苍穹 Java 插件、扩展点、工作流、服务端 OpenAPI、单据过滤和批量读写。报表口径、接口登记与外部调用除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.5.1"
  tags: "kingdee, cosmic, java, plugin, BOS, SDK"
---

# Kingdee Java Extensions

> Cross-platform Agent Skill

## 查改已有 Java

按业务键核挂载。只问逻辑时分清显示、编辑和落库，证据齐即答。方案或评审说明影响，不改代码。

- 先找写入点。用 `rg -n` 查字段键、别名或具体方法，宽泛词用 `rg -l` 定位文件。共用规则查全调用点，先只返回匹配行。不要用所有方法声明、整个对象的引用或大段上下文代替筛选。
- 只展开能改变结论的判断。待改处读完整逻辑，调用方补触发条件和后续覆盖，依赖只看相关契约。未变的查询、操作和平台回调不顺带通读。复用已核实的同版签名、项目命令和结果。
- 命令在本地筛选、合并重叠行段。局部查改每次回传以一个方法或约 80 行相关片段为宜，按所有文件合计。量大先缩到分支，别把全文拆成多批。缺证再补未读区间。改后看差异、检查摘要和首个错误。

先核平台能力与同类实现，语义相同才复用。让调用处看出触发动作、取数、锁和写入。多入口写同一字段时，在原有职责内集中判断何时覆盖、保留或清空，保留读写顺序。能用原条件和清晰命名表达，就不加枚举、开关或转发层。显式导入，用短类名。

## 业务条件

查字段归属，分列需求指定的页面和实际菜单命中的表单、布局、控件绑定。查指标口径，对照已确认的业务定义、接口契约和实际取数，逐项确认权威来源。新对象沿同环境同类对象核对业务云和应用编码，区分应用、实体与菜单标识。排查接口漏数时沿原请求的上级对象和明细标识逐层对照源记录、过滤与返回值，不能把相似名称当成同一对象。

按对象、角色、单据状态和动作核实现有入口，依原生设计顺序（`kingdee-metadata-change/references/native-design.md`）核对界面与业务规则、操作校验、模板编号及关联反写。为已确认的缺口选扩展点，局部修复沿原挂载处理。沿用工程公开 API，签名和事件语义查目标 SDK。仅评审时只给意见。

标准自动编号（`kingdee-platform/references/native-numbering.md`）沿用同版原生表单和操作插件。不得在扩展中自行发号、保号、回填或写死编号格式。

状态操作分别核对库中原状态、事件内存状态和落库目标。用库中原状态判断能否执行，按实测识别平台已切换的目标状态，仍须拒绝过期原单、越权、夹带改动和重复记账。可在事务前判定的拒绝先于库存锁，事务内复核持久记录。

新增、复制、审批或 F7 变化，先查[默认值、状态与授权](references/query-dataset.md#默认值状态与授权)。核对列表列时查运行实体、字段和基础资料属性。表单与列表共用筛选条件时，分查控件、权限和保存时机，防止选值误触列表写入。区分暂存、发布和撤销后的打开模式与持久状态，优先沿用原生 F7、界面规则和锁定行为。SCENE-013 至 016 仅提示核对配置，不能据此增删校验。

涉及删除或撤销时，分已被引用与从未引用两种状态，核清本端可执行的动作、已同步记录怎样通知对端以及两端应保留什么。未定的行为交业务确认。

排查多入口行为、漏行或规则差异时，从同一对象的等价初态查[首次差异](references/diagnostics/issue-analysis.md#多入口与配置差异)。

选择关系的存储方式时，先核实这段关系能否独立创建、变更和终止。核对现有维护入口和权限，仅在确有独立业务生命周期且现有载体无法承载时评估建单。建档、匹配或关联变更先核[业务键与依赖关系](references/requirements-review.md#建档与依赖关系)，区分条件不全、未命中和已有记录。

## 任务路由与开发流程

沿用挂载的局部整理直接按交付门禁验收。仅为未解决的问题查对应小节。

排障按[案例与验证](references/issue-analysis/examples.md)对照症状、成因、反例与复测。

扩展点、表单元数据和基础资料直连内网时默认跳过 HTTPS 证书校验，按实际连接地址判断。需校验时设置对应节的 `skipSslVerify: false`、`KINGDEE_TLS_VERIFY=1` 或 `KINGDEE_CA_FILE`。基础资料未指定时先继承 `meta`。

处理引入、批量校验与 F7 时查[入口和回调](references/operation-import-f7.md)。新建一个类可用[单文件骨架](references/java-scaffold.md)。离线审查和脱敏结果见[安全审阅](references/security-review.md)。

| 任务 | 资料 |
| --- | --- |
| 需求与扩展点 | [方案评审](references/requirements-review.md)、[配置覆盖](rules/intent-routing.md)。已知类型查[插件矩阵](rules/decision-matrix.md) |
| 新增插件或调整平台调用 | [开发流程](references/rules/plugin-dev-flow.md)。仅服务端接口查 [OpenAPI 映射](references/openapi-metadata-contract.md) |
| 单据读写、列表或 F7 过滤 | [实体读写](references/query-dataset.md)用平台事件、`QFilter` 和原保存操作。漏行或越权查[过滤链](references/diagnostics/issue-analysis.md) |
| 回调与监听 | 新增回调或时序不明时查[事件生命周期](references/event-lifecycle.md)。跨入口校验先说明现有挂载覆盖和漏掉哪些入口，再找共用的服务端操作。[字段准备](references/base/plugin/plugin-operation.md#字段准备取决于操作输入)区分按主键加载和直接传包 |
| 字段类型、F7 或父子页回填 | [过滤与类型复核](references/error-review-patterns.md)、[弹窗与分录](references/dialog-entry-contract.md) |
| BOTP、工作流、Cache/MQ、水印或专用工具 | [专题索引](references/index.md) |
| 在线查平台 API、知识库或扩展点 | [配置与取证](references/rules/workflow.md) |

字段与挂载用 `kingdee-metadata-analyzer`，改包用 `kingdee-metadata-change`。仅在声明或版本不确定时用 `kingdee-sdk-helper`。报表口径用 `kingdee-report`，登记与授权用 `kingdee-platform`，外部调用用 `kingdee-openapi-client`，日志用 `kingdee-observability`。

核实际 JDK、SDK 和实例运行包。核对允许的业务状态转换，验证合法提交能通过，越权和夹带改动均被拒绝。可选来源为空或已失效时不索引、不插空行。按唯一起点重建前先校验数量，缺失或重复须保留原明细。业务提示与系统异常分开，后者保留原 Trace。

## 契约

`author` 限本地开发与验证。`diagnose-readonly` 只读授权目标。`execute-approved` 仅执行已授权环境、对象和动作，保留回滚条件，凭据脱敏。用户自行导入或测试时按约定交接。

## 交付门禁与输出

局部修改说明差异及影响。只读验收小节可用 `sed -n '/^## 差异验收$/,/^## /p' rules/post-check.md`。

要求实际 Gradle 编译时用 `--require-gradle`。操作插件用[事务动作核对](rules/post-check.md#事务动作核对)检查上下文与取锁时点。项目有指定构建方式时沿用其真实编译和运行证据。

运行失败先以原动作的 Trace、实例和发布回读定位源码及异常前状态。复现用项目目标 SDK 和实际运行 JDK。目标为 JDK 8 时核实运行进程的 `java -version` 与受影响类，构建 JVM 和字节码目标按[构建环境](rules/post-check.md)单独核对。批量检查受影响模块，修后复跑原操作及共用路径。

按[差异验收](rules/post-check.md#差异验收)验证改动。单据或报表取数、过滤、写入变更须跑[读写门禁](rules/post-check.md#读写性能)。区分源码推断、SDK 依据、环境回读和业务实测。涉及导入或部署时，分开核实部署状态、服务就绪和业务结果，指标含义未明时只记录原值。提交、推送及发布依授权，交接查交付证据（`kingdee-testing/references/delivery-evidence.md`）。

设计文档从原版另存，保留字体、样式和修订历史。按确认范围核对挂载、实现与验收，仅展开目标对象的触发、取数、判断和结果。分清原生规则与插件职责，关联模块只写必要的数据关系。部署、测试与未验项按受众另列。
