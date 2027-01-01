---
name: kingdee-cosmic
description: "开发、审查或排查苍穹 Java 插件、扩展点、工作流、服务端 OpenAPI、单据过滤、F7 性能与批量读写。报表口径、接口登记与外部调用除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.5.2"
  tags: "kingdee, cosmic, java, plugin, BOS, SDK"
---

# Kingdee Java Extensions

> Cross-platform Agent Skill

只问现有逻辑时，按业务键核挂载和入口方法，区分显示、编辑和落库。证据齐即答。方案或评审说明影响，不改代码。开发沿用项目命令与已核实的同版结果。资料只读当前小节，日志和源码先筛到关联调用。

改共享条件分验新增限制、解除限制和原有独立校验。附件分阶段处理只延后归属已核实的下游内容，用混合模板回归有效、无效和无关项。

先查同类调用、平台能力和现有实现。规则只维护一份。新增静态方法、内部类或工具类要能指出实际调用者、现有缺口和状态归属。调用处应能看出取数、锁和写入来源。显式导入，用短类名。

字段按目标页与实际菜单核对表单、布局、控件绑定。新对象比对同环境同类对象，区分业务云、应用、实体和菜单。指标核业务定义、接口契约与实际取数。漏数沿原请求、父子键、源记录、过滤和返回值查首次差异。

按角色、状态和动作查现有入口，依[原生设计顺序](references/native-design.md)核对界面与业务规则、操作校验、模板编号及关联反写。仅补缺口，局部修复沿原挂载。签名与事件语义查目标 SDK。

[标准自动编号](references/native-numbering.md)沿用同版原生表单和操作插件。不得在扩展中自行发号、保号、回填或写死编号格式。

状态操作分别核对库中原状态、事件内存状态和落库目标。用库中原状态判断能否执行，按实测识别平台已切换的目标状态，仍须拒绝过期原单、越权、夹带改动和重复记账。可在事务前判定的拒绝先于库存锁，事务内复核持久记录。

新增、复制、审批或 F7 变化查[默认值、状态与授权](references/query-dataset.md#默认值状态与授权)。列表列核对运行实体和字段属性。表单与列表共用筛选时分查控件、权限和保存时机，避免选值触发列表写入。区分暂存、发布、撤销后的打开模式和持久状态。沿用原生 F7、界面规则和锁定。允许暂存缺值时查操作开关，排除重复判空，保留发布及独立业务校验。SCENE-013 至 016 仅提示复核配置。

删除、撤销分已引用和未引用，核实本端动作、同步通知及两端保留内容。未定行为交业务确认。

排查多入口行为、漏行或规则差异时，从同一对象的等价初态查[首次差异](references/diagnostics/issue-analysis.md#多入口与配置差异)。

关系能独立创建、变更和终止且现有入口、权限和载体无法满足时再评估建单。建档、匹配或关联变更核[业务键与依赖](references/requirements-review.md#建档与依赖关系)，区分条件不全、未命中和已有记录。

## 任务路由与开发流程

排障有疑点时查[同类案例与反例](references/issue-analysis/examples.md)。

扩展点、表单元数据和基础资料直连内网时默认跳过 HTTPS 证书校验，按实际连接地址判断。需校验时设置对应节的 `skipSslVerify: false`、`KINGDEE_TLS_VERIFY=1` 或 `KINGDEE_CA_FILE`。基础资料未指定时先继承 `meta`。

处理引入、批量校验与 F7 时查[入口和回调](references/operation-import-f7.md)。新建一个类可用[单文件骨架](references/java-scaffold.md)。离线审查和脱敏结果见[安全审阅](references/security-review.md)。

| 任务 | 资料 |
| --- | --- |
| 需求与扩展点 | [方案评审](references/requirements-review.md)、[配置覆盖](rules/intent-routing.md)。已知类型查[插件矩阵](rules/decision-matrix.md) |
| 开发或修改插件 | [开发流程](references/rules/plugin-dev-flow.md)。仅服务端接口查 [OpenAPI 映射](references/openapi-metadata-contract.md) |
| 单据读写、列表或 F7 过滤 | [实体读写](references/query-dataset.md)用原生事件、`QFilter` 和原保存操作。大集合按单条核 KSQL 输入、最终 SQL、绑定数与单值长度上限。漏行或越权查[过滤链](references/diagnostics/issue-analysis.md) |
| 回调与监听 | [事件生命周期](references/event-lifecycle.md)。跨入口校验先说明现有挂载覆盖和漏掉哪些入口，再找共用的服务端操作。[字段准备](references/base/plugin/plugin-operation.md#字段准备取决于操作输入)区分按主键加载和直接传包 |
| 字段类型、F7 或父子页回填 | [过滤与类型复核](references/error-review-patterns.md)、[弹窗与分录](references/dialog-entry-contract.md) |
| BOTP、工作流、Cache/MQ、水印或专用工具 | [专题索引](references/index.md) |
| 在线查平台 API、知识库或扩展点 | [配置与取证](references/rules/workflow.md) |

字段与挂载用 `kingdee-metadata-analyzer`，改包用 `kingdee-metadata-change`。仅在声明或版本不确定时用 `kingdee-sdk-helper`。报表口径用 `kingdee-report`，登记与授权用 `kingdee-platform`，外部调用用 `kingdee-openapi-client`，日志用 `kingdee-observability`。

合法提交应成功，越权和夹带改动应拒绝。可选来源为空或失效时不索引、不插空行。按唯一起点重建先核数量，缺失或重复保留原明细。业务提示与异常分开，后者保留原 Trace。

## 契约

`author` 限本地开发与验证。`diagnose-readonly` 只读授权目标。`execute-approved` 仅执行已授权环境、对象和动作，保留回滚条件，凭据脱敏。用户自行导入或测试时按约定交接。

## 交付门禁与输出

Java 改动跑 `python3 scripts/cosmic-post-lint.py 文件 --strict`，按[差异验收](rules/post-check.md#差异验收)核对代码和原行为。用项目构建验证受影响模块。需要合跑时用 `scripts/cosmic-post-check.py`，强制 Gradle 时加 `--require-gradle`。操作插件查[事务动作](rules/post-check.md#事务动作核对)。

按原 Trace、实例和发布回读定位异常前状态与源码。用目标 SDK 和实际运行 JDK 复现。JDK 8 核进程版本与受影响类，构建 JVM 和字节码按[构建环境](rules/post-check.md)另核。修后复跑原操作及共用路径。

单据或报表取数、过滤、写入变更须核[读写性能](rules/post-check.md#读写性能)。区分源码推断、SDK 依据、环境回读和业务实测。涉及导入或部署时，分开核实部署状态、服务就绪和业务结果，指标含义未明时只记录原值。提交、推送及发布依授权，交接查[交付证据](references/delivery-evidence.md)。

设计文档从原版另存，保留字体、样式和修订历史。按确认范围核对挂载、实现与验收，仅展开目标对象的触发、取数、判断和结果。分清原生规则与插件职责，关联模块只写必要的数据关系。部署、测试与未验项按受众另列。
