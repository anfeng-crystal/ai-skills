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

查询按业务键核挂载和入口，区分显示、编辑与落库。方案和评审只说明影响。开发沿用项目命令和同版证据，只读相关小节、日志与调用。

改共享条件分验新增限制、解除限制和原有独立校验。附件分阶段处理只延后归属已核实的下游内容，用混合模板回归有效、无效和无关项。

先查平台能力和同类实现。显式导入，用短类名。规则只维护一份，新增静态方法、内部类或工具类须有调用者和独立职责。取数、加锁、写入来源可追溯。

按目标页和实际菜单核表单、布局与控件绑定。新对象对照同环境的云、应用、实体和菜单。指标核定义、契约和取数。漏数按原请求追父子键、源记录、过滤与返回值。

按角色、状态和动作查[原生规则与操作](references/native-design.md)，含界面、校验、模板编号及反写。沿原挂载补缺口，签名与事件语义查目标 SDK。

[标准自动编号](references/native-numbering.md)沿用同版原生表单和操作插件。不得在扩展中自行发号、保号、回填或写死编号格式。

操作资格看库中原状态，区分事件状态和落库目标。拒绝过期原单、越权、夹带改动和重复记账。可提前判定的拒绝先于库存锁，事务内复核持久记录。

新增、复制、审批或 F7 变化查[默认值、状态与授权](references/query-dataset.md#默认值状态与授权)。按运行实体核列属性。共用筛选分查控件、权限和保存时机，避免选值误写。区分暂存、发布、撤销后的打开模式和持久状态。沿用原生 F7、界面规则和锁定。暂存允许缺值时排查操作开关和重复判空，保留发布及独立校验。SCENE-013 至 016 仅提示复核。

删除、撤销分已引用和未引用，核实本端动作、同步通知及两端保留内容。未定行为交业务确认。

排查多入口行为、漏行或规则差异时，从同一对象的等价初态查[首次差异](references/diagnostics/issue-analysis.md#多入口与配置差异)。

关系可独立增改和终止，且现有入口、权限和载体不适用时再评估建单。建档和关联查[业务键与依赖](references/requirements-review.md#建档与依赖关系)，区分条件缺失、未命中和已有记录。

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

新业务在旧方法内也须合规。历史业务默认保留，仅按用户明确要求重构。常量和成员变量逐项声明，上方各写用途，项间空行。非空方法体、结束花括号和独立语句分行。

在工程根按模块只列本轮插件，运行 `python3 <SKILL_ROOT>/scripts/cosmic-post-check.py A.java [B.java ...] --strict --check-deprecation`。有存量问题时用[改前基线](rules/post-check.md#默认入口)。另见[差异验收](rules/post-check.md#差异验收)和[事务动作](rules/post-check.md#事务动作核对)。

故障按原 Trace、实例和发布回读定位。用项目 SDK 与目标 JDK 复现，修后复跑原操作及共用路径。

单据或报表读写变更核[性能](rules/post-check.md#读写性能)。区分源码推断、SDK 依据、环境回读和实测。分报部署、服务就绪和业务结果，指标含义未明只记原值。按授权提交、推送和发布，交接查[交付证据](references/delivery-evidence.md)。

设计文档从原版另存，保留字体、样式和修订历史。只展开约定对象的挂载、触发、取数、判断和结果。区分原生与插件职责，关联模块仅写必要关系。按受众列部署、测试和未验项。
