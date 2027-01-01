---
name: kingdee-metadata-change
description: "编辑或恢复苍穹元数据包、原生规则和设计器节点，迁移字段与控件，核对挂载、继承、批次依赖及删除后的物理表列，刷新同环境模板。仅取包或回导用 kingdee-platform。"
license: MIT
metadata:
  author: "anfeng"
  version: "2.5.1"
  tags: "kingdee, cosmic, metadata, authoring, field, control, layout, style, inheritance, rollback"
---

# 苍穹元数据变更

> Cross-platform Agent Skill

## 变更路由与输入

只核暂存、发布和必录，直接读一个或多个原包。DEV 示例为 `python3 scripts/metadata_package_guard.py inspect-required 原包.zip 布局.zip --knowledge @dev`。按[同环境知识库](references/knowledge-base.md#换机和独立安装)选 `@dev`、`@prod` 或已核目录，缺资料时省略该参数，只查包内。无需复制原件、制作候选或另存报告。

核对摘要、模板采集时间与版本。按父子标识、按钮绑定和操作 ID 对照实际入口、本层和祖先。空 `localChecks` 只表示本层未列必录。旧模板仅作线索，单列继承规则和待验项。

只读查字段、挂载或包外引用用 `kingdee-metadata-analyzer`。Java、页面 JS/CSS、KDApi 控件分别交 `kingdee-cosmic`、`kingdee-frontend-script`、`kingdee-custom-control`。DDL、数据迁移和回填交 `kingdee-sql-and-data`。在线编辑、导入、发布和数据库写入各按授权执行。

## 导入范围与整包恢复

按环境、对象和版本复用已核准原包，各阶段传原路径。普通页面与独立 PC 布局分别取证。仅核包内设计态用 `metadata inspect 原包.zip --compare-design`。只补缺包，取包或获准回导走平台元数据操作（`kingdee-platform`），优先纯 CLI。普通变更在本地副本编辑 XML，按原目录和成员打包。

先查目标节点、继承与引用。只改包时交候选、原件和差异。导入前逐对象对照整批原件与最终候选的规则和挂载，列明变更、保留项、风险、阻断依据、缺证和可继续步骤。技术检查与授权分列。挂载证据的 `source` 固定写 `kingdee-metadata-analyzer`，附可追溯的 `reference`。

- 项目自有类核目标分支与已部署运行包，外部依赖核来源、版本和部署。新增或既有挂载缺类、缺运行证据，连同依赖它的布局一起暂缓。
- 从实际菜单、F7 和弹窗核对父布局、共享实体及其他调用方。只导入已核准且检查通过的包，同版本仅补缺证项。

整包恢复先核实环境、对象与当前内容。仅按授权清单原样恢复可信原件，不改节点、审计属性或重新打包。按授权范围回读本批，指定项比对原件，其余项确认未变。平台重导出若重排 ZIP，再核对成员、XML 和实际挂载。

## 本地批量差量检查

从本 Skill 目录运行 `python3 scripts/metadata_package_guard.py review-batch 原件目录 候选目录 --report 本轮证据目录/差量.json`。按需要追加 `--template 同版模板.zip`、`--review-layout` 和 `--function-registry 注册依据.json`。遇到单据引用多级路径，按实体重复加 `--runtime-entity 运行实体.json`，加 `--brief` 先看前十项异常和未解析引用，超出时从报告按对象取其余项。两套快照和报告分别存放。命令以包内设计 `Number` 配对，比较 ZIP 成员内容，列出需改、无需改、候选缺包、受影响的包内引用及失败数量。只回传一次摘要和报告路径，后续只改差量，只查影响范围。

核对按钮、分录或字段时可重复加 `--control-key 控件键`，按对象和精确的 `Key` 比对声明，分列同键的列表与表单。`--brief` 返回前十组，完整结果见报告的 `payload.rows` 下各对象的 `controls`。空侧或 `unmatchedControlKeys` 只说明本层未匹配，另查继承、界面规则和实际页面。

比较暂存或发布必录时加 `--review-required`，看[字段、按钮和操作](references/native-design.md#从标准对象开始)三处声明。先核原生操作开关，保留要求显示的必录标识。

用同一报告路径续跑。本地成功回执按原件、候选、关联内容、运行实体、模板、规则和检查代码的摘要核验。先核语言包所属对象、主包 ID 和版本。快照新增不代表现场不存在，导入前仍按目标环境原件回读确定新增或更新。失败和损坏回执重新检查，需要强制复测时加 `--force`。每轮重算整批包内关联，包外和动态引用沿原核对流程。实体与派生布局仍执行 `review-group`，导入前整批验证和实际业务验收仍按各自入口执行。

## 删除实体、分录或字段

苍穹删除元数据后，业务库可能仍保留对应表和列。删除应用、实体、分录或字段前，留存原包、实际表列映射、依赖和恢复材料。用 [review-storage 核对物理存储](references/field-change-rules.md#物理存储核对) 比对候选或明确撤销的原实体。只移除页面控件不能触发删列。

变更后分别回读平台设计态、运行态及目标业务库。按授权通过平台 [storage-cleanup](references/native-storage.md) 清理已确认独占的空表或无值列，再查数据库目录。其他数据迁移和 DDL 交 `kingdee-sql-and-data`。共享、复用和非落库项须有保留或豁免依据。残留、映射不全、未授权清理或尚未回读时，列明未完成项。恢复时还须核实物理结构及原数据。

## 节点编辑流程

联动规则须区分手工更正、改选和解除引用。只清理已经失效的关联值，保留用户在当前业务范围内的有效输入。

按[原生设计顺序](references/native-design.md)先核字段类型、引用属性、F7、权限和界面与业务规则，再核操作校验、模板编号及转换反写。列出可复现的缺口再补代码。导入前按同版模板用 `review-formulas` 核整批页面包，纯实体包另审。

新建或改造低代码单据先核同版本标准模板、项目规范和同类在用单据。列清继承的编号、必录、唯一性、引用、状态与保存操作。优先保留原生机制，逐项说明确需扩展的业务差异。样本标签不能填作系统单号。

自动编号先核业务控制开关、规则作用对象、分段、启用状态、预览与手改策略，对照[同版标准单据](references/first-save.md)，按继承结果核新增表单及各操作实际启用的编码插件。组合操作不能重复挂载。不用脚本或 Java 自行占号、保号或校验固定格式。若编码规则的业务对象选不到该单，先查当前版本 F7 过滤和运行态。苍穹 7.0 可对照实体的 `BusinessControl/BusinessControl/CodeNumber` 和 `t_meta_mainentityinfo.fcodenumber`。在本地 XML 改源配置，回导、重导核对后走标准编码规则菜单。不要直接改运行表、流水表或手工模拟取号。

已启用新增预览时，真实菜单新增未填即须见号。普通首次保存后按主键核对保存、列表、重开和库值。失败重试单列。分组复用、条件切换和并发逆序按业务要求另验。

先回读人工修改，核对环境、入口和消费者。原有字段、操作或控件能复用时只改相关属性，保留仍需的原生操作。设计器保存后回读，避免重复新增。标准模板刷新见[同环境知识库](references/knowledge-base.md)。

用 [inspect](scripts/metadata_author.py) 定位包内节点或表单 XML 的设计单元。按[血缘规则](references/provenance-and-authoring.md)选可信原件。沿用已验收版本仍向原件核对累计差异。

| 变更 | 操作与验证 |
| --- | --- |
| 已有节点 | 按[变更合同](references/authoring-contract.md)运行 `plan`，仅 `ready` 可直接 `apply` 生成候选及回滚包，再用 `validate` 核对。 |
| 新增节点 | `candidate-required` 时按[本地新增](references/local-addition.md)构造候选，`verify-candidate` 检查身份、父容器和绑定。混合包或新文件逐成员对账。 |

每次修订核对[修改人、时间和版本](references/provenance-and-authoring.md#修改审计属性)。用户自行导入时交候选与回滚原包。导入后逐页回读，`needs_runtime_check` 表示仍待运行验证。设计器有差异时做[原生对照](references/native-designer-check.md)。

实体与派生 PC 布局共同变更时，字段定义只加在实体，基础表单绑定控件，布局继承并调整原控件。用 [review-group 成组预检](references/field-change-rules.md#实体与派生布局成组预检)核对祖先、字段和两种过渡顺序。要求全部字段在默认设计画布可维护时加 `--all-fields`，再逐项实测。

## 导入前检查

用[本地设计器](assets/designer/README.md)对照原包和最终候选的可见样式。同条件核对位置、尺寸、背景、边距及相邻控件。优先运行本机 `compare.py`，只读取相关差异。没有页面变更时复用已有对照。常规回导无需在线设计器。

本地未还原或未配对的部分只说明测量范围。不能据此判定 XML 错误、要求改包或宣布通过。包身份、绑定和实际改动按[整页检查](references/native-designer-check.md#本地候选整页检查)独立核对。导入后按授权从业务菜单验证保存、重开及实际结果。

## 对象核对门禁

- [字段](references/field-change-rules.md)、[控件布局](references/control-change-rules.md)和[样式](references/frontend-style-change-rules.md)按目标模型核对。字段绑定查同业务对象的字段类型，`OperationKey` 查实体操作或同模型同节点的标准动作。
- 跨接口、弹窗或分录见[字段联动](references/field-integration.md)。必录、锁定、显隐和允许复制按[属性适用性](references/property-applicability.md)对照同布局的正常同类控件，复核实际打开状态。
- [插件挂载](references/plugin-change-rules.md)先取证对象、页面或操作和插件身份。按涉及的对象查[继承](references/inheritance-reference.md)、[多语言与术语](references/localization-term-reference.md)或[主实体](references/mainentity-reference.md)。

## 变更输出与交接

用简体中文交代业务改动、目标与血缘、修改人和时间、结构与绑定依据、候选及回滚位置。分别说明静态检查、在线保存、导入、部署和入口验收的实际结果与缺口，保留用户已确认的验收结论。
