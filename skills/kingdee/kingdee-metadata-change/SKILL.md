---
name: kingdee-metadata-change
description: "编辑或恢复苍穹元数据候选包、原生规则和设计器节点，迁移字段与控件，调整挂载与继承，成组预检、保留回滚包和刷新同环境标准模板。仅取包或回导用 kingdee-platform。"
license: MIT
metadata:
  author: "anfeng"
  version: "2.5.1"
  tags: "kingdee, cosmic, metadata, authoring, field, control, layout, style, inheritance, rollback"
---

# 苍穹元数据变更

> Cross-platform Agent Skill

## 变更路由与输入

只读查字段、挂载或包外引用用 `kingdee-metadata-analyzer`。Java、页面 JS/CSS、KDApi 控件分别交 `kingdee-cosmic`、`kingdee-frontend-script`、`kingdee-custom-control`。DDL、数据迁移和回填交 `kingdee-sql-and-data`。在线编辑、导入、发布和数据库写入各按授权执行。

## 导入范围与整包恢复

按环境、对象和版本复用已核准原包，普通页面与独立 PC 布局分别取证。缺包或获准回导时走 [平台元数据操作](../kingdee-platform/SKILL.md#元数据操作)，优先纯 CLI。要求验收设计器时在开发者平台打开目标页面。

只改包时交付候选、恢复原件与变更差异。先看目标节点、上层继承与引用，摘要列出修改、保留和风险。导入前仍须按整批对照最终包。复用同版的只读取证，插件挂载证据的 `source` 固定写 `kingdee-metadata-analyzer`，并提供可追溯的 `reference`。

同批按对象比对原件和候选的规则与挂载，标出变更和应保留项。逐包列出已证实的阻断原因、尚缺的证据和可继续的步骤。技术检查结果与执行授权分开记录。

- 项目自有类核目标分支和运行包，外部依赖核实际来源、版本和部署。新增或既有挂载缺类、缺目标运行证据都拦截。
- 未见显式挂载仍要核实间接依赖、目标环境和业务兼容性。复用同版本已通过的检查，仅补缺项。只将检查通过且已核准的包列为可直接导入。

整包恢复先核实环境、对象与当前内容。仅按授权清单原样恢复可信原件，不改节点、审计属性或重新打包。按授权范围回读本批，指定项比对原件，其余项确认未变。平台重导出若重排 ZIP，再核对成员、XML 和实际挂载。

## 节点编辑流程

编码规则、表单配置和运行版本分别核实。只对要求预览与正式编号一致的对象，逐一改变影响编号的组织、类型等条件，验证旧号失效与同组复用。用两个会话交错取号、逆序保存，按记录键比对预览、暂存或保存结果和列表或数据库中的实值。

先回读人工修改，核对环境、入口和消费者。字段、操作或控件能就地复用时只改相关属性。先看平台业务规则、界面规则与角色权限，保留需求仍需要的原生操作。设计器保存后回读，避免重复新增。标准模板刷新见[同环境知识库](references/knowledge-base.md)。

用 [inspect](scripts/metadata_author.py) 定位包内节点或表单 XML 的设计单元。按[血缘规则](references/provenance-and-authoring.md)选可信原件。沿用已验收版本仍向原件核对累计差异。

| 变更 | 操作与验证 |
| --- | --- |
| 已有节点 | 按[变更合同](references/authoring-contract.md)运行 `plan`，仅 `ready` 可直接 `apply` 生成候选及回滚包，再用 `validate` 核对。 |
| 新增节点 | `candidate-required` 时按[本地新增](references/local-addition.md)构造候选，`verify-candidate` 检查身份、父容器和绑定。混合包或新文件逐成员对账。 |

每次修订核对[修改人、时间和版本](references/provenance-and-authoring.md#修改审计属性)。用户自行导入时交候选与回滚原包。导入后逐页回读，`needs_runtime_check` 表示仍待运行验证。设计器有差异时做[原生对照](references/native-designer-check.md)。

实体与派生 PC 布局共同变更时，字段定义只加在实体，基础表单绑定控件，布局继承并调整原控件。用 [review-group 成组预检](references/field-change-rules.md#实体与派生布局成组预检)核对祖先、字段和两种过渡顺序。要求全部字段在默认设计画布可维护时加 `--all-fields`，再逐项实测。

## 整页检查

页面元数据的布局、样式或交互有变更时，默认先用随本 Skill 提供的[本地设计器](assets/designer/README.md)打开原包和候选副本，保存本地草稿后检查设计与预览。用 `python3 assets/designer/runtime/local-ui/serve.py --no-open` 启动，在可用的浏览器会话打开输出地址。缺本机厂商资源或运行依赖时说明阻碍，不能声称已验证；平台权限、插件、真实业务和落库仍须按授权在目标环境验收。

普通页面先跑 `review-page`，按[本地候选整页检查](references/native-designer-check.md#本地候选整页检查)核对绑定、属性、布局、规则和待核项。预览缺控件要追到首次差异。

原生预览按[保存与版本核对](references/native-designer-check.md#预览改动)执行。已导入且要求实测时，交 [整页验收](../kingdee-testing/references/ui-testing.md#元数据整页验收)从目标业务菜单核实本轮版本。

## 对象核对门禁

- [字段](references/field-change-rules.md)、[控件布局](references/control-change-rules.md)和[样式](references/frontend-style-change-rules.md)按目标模型核对。字段绑定查同业务对象的字段类型，`OperationKey` 查实体操作或同模型同节点的标准动作。
- 跨接口、弹窗或分录见[字段联动](references/field-integration.md)。必录、锁定、显隐和允许复制按[属性适用性](references/property-applicability.md)对照同布局的正常同类控件，复核实际打开状态。
- [插件挂载](references/plugin-change-rules.md)先取证对象、页面或操作和插件身份。按涉及的对象查[继承](references/inheritance-reference.md)、[多语言与术语](references/localization-term-reference.md)或[主实体](references/mainentity-reference.md)。

## 变更输出与交接

用简体中文交代业务改动、目标与血缘、修改人和时间、结构与绑定依据、候选及回滚位置。分别说明静态检查、在线保存、导入、部署和入口验收的实际结果与缺口，保留用户已确认的验收结论。
