---
name: kingdee-metadata-change
description: "修改或恢复苍穹元数据包和设计器节点，增删迁移字段与控件，调整挂载与继承，核对候选及回滚包，刷新同环境标准模板。"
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

同批按对象比对原件和候选挂载，区分新增与既有引用。限字交接按结论分组，逐包只写差异和风险，共同的阻断条件、修正和验收步骤各写一次。

- 项目自有类核目标分支和运行包，外部依赖核实际来源、版本和部署。新增或既有挂载缺类、缺目标运行证据都拦截。
- 未见显式挂载或未被脚本排除的包仍待复核。核实间接依赖、目标环境和业务兼容性，仅已核准的包可列入直接导入清单。

整包恢复先核实环境、对象与当前内容。仅按授权清单原样恢复可信原件，不改节点、审计属性或重新打包。按授权范围回读本批，指定项比对原件，其余项确认未变。平台重导出若重排 ZIP，再核对成员、XML 和实际挂载。

## 节点编辑流程

先回读人工修改，核对环境、入口和消费者。设计器保存后回读，避免重复新增。标准模板刷新见[同环境知识库](references/knowledge-base.md)。

用 [inspect](scripts/metadata_author.py) 定位包内节点或表单 XML 的设计单元。按[血缘规则](references/provenance-and-authoring.md)选可信原件。沿用已验收版本仍向原件核对累计差异。

| 变更 | 操作与验证 |
| --- | --- |
| 已有节点 | 按[变更合同](references/authoring-contract.md)运行 `plan`，仅 `ready` 可直接 `apply` 生成候选及回滚包，再用 `validate` 核对。 |
| 新增节点 | `candidate-required` 时按[本地新增](references/local-addition.md)构造候选，`verify-candidate` 检查身份、父容器和绑定。混合包或新文件逐成员对账。 |

每次修订核对[修改人、时间和版本](references/provenance-and-authoring.md#修改审计属性)。用户自行导入时交候选与回滚原包。获准导入普通页面 ZIP 时用 `kingdee-testing` 的平台 CLI 检查、导入、逐页回读。`needs_runtime_check` 表示仍待运行验证。设计器有差异时做[原生对照](references/native-designer-check.md)。

## 整页检查

页面元数据的布局、样式或交互有变更时，默认先用随本 Skill 提供的[本地设计器](assets/designer/README.md)打开原包和候选副本，保存本地草稿后检查设计与预览。启动：`python3 assets/designer/runtime/local-ui/serve.py`。缺本机厂商资源或运行依赖时说明阻碍，不能声称已验证；平台权限、插件、真实业务和落库仍须按授权在目标环境验收。

检查原包到当前候选的全部差异。核对普通页面 ZIP 时先用 `python3 scripts/metadata_package_guard.py review-page "<包.zip>"`，有对应版本时加 `--sdk-jar "<本地元数据 JAR>"`。按模型、控件和绑定复核显式 `Lock`、`Visible`。查 `unlistedCount` 和 `pendingCount`，已选标签可能包含无效值，退出码 0 也可能仍有待核项。

按[整页验收](../kingdee-testing/references/ui-testing.md)检查 UI、交互、样式和业务逻辑。导入前可在本地验证布局和交互，逐控件标出模拟与未测项。苍穹原生预览须在获准的隔离对象保存后再开。若已导入，重开真实入口并分项报告结果和缺口。

## 对象核对门禁

- [字段](references/field-change-rules.md)、[控件布局](references/control-change-rules.md)和[样式](references/frontend-style-change-rules.md)按目标模型核对。字段绑定查同业务对象的字段类型，`OperationKey` 查实体操作或同模型同节点的标准动作。
- 跨接口、弹窗或分录见[字段联动](references/field-integration.md)。必录、锁定、显隐和允许复制按[属性适用性](references/property-applicability.md)对照同布局的正常同类控件，复核实际打开状态。
- [插件挂载](references/plugin-change-rules.md)先取证对象、页面或操作和插件身份。按涉及的对象查[继承](references/inheritance-reference.md)、[多语言与术语](references/localization-term-reference.md)或[主实体](references/mainentity-reference.md)。

## 变更输出与交接

用简体中文交代业务改动、目标与血缘、修改人和时间、结构与绑定依据、候选及回滚位置。分别说明静态检查、在线保存、导入、部署和入口验收的实际结果与缺口，保留用户已确认的验收结论。
