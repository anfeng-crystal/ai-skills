---
name: kingdee-metadata-change
description: "修订金蝶苍穹元数据包或设计器节点，新增、迁移、删除字段和控件，调整插件挂载、恢复继承、验证候选与回滚包，或刷新同环境标准模板知识。"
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

## 从需求到交付

核对环境、入口和消费者，先回读人工修改。在线设计器保存后核对结果，避免本地重复新增。标准模板刷新见[同环境知识库](references/knowledge-base.md)。

本地改包或单份原始表单 XML 用 [inspect](scripts/metadata_author.py) 定位单元。按[血缘规则](references/provenance-and-authoring.md)选可信原件，沿用已验收版本时仍向原件核对累计差异。

| 变更 | 操作与验证 |
| --- | --- |
| 已有节点 | 按[变更合同](references/authoring-contract.md)运行 `plan`，仅 `ready` 可直接 `apply` 生成候选及回滚包，再用 `validate` 核对。 |
| 新增节点 | `candidate-required` 时按[本地新增](references/local-addition.md)构造候选，`verify-candidate` 检查身份、父容器和绑定。混合包或新文件逐成员对账。 |

每次修订核对[修改人、时间和版本](references/provenance-and-authoring.md#修改审计属性)。用户自行导入时交候选与回滚原包。获准导入普通页面 ZIP 时用 `kingdee-testing` 的平台 CLI 检查、导入、逐页回读。`needs_runtime_check` 时验实际入口，分录列验表头与行值。设计器有差异时做[原生对照](references/native-designer-check.md)。

## 对象核对流程与交付门禁

- [字段](references/field-change-rules.md)、[控件布局](references/control-change-rules.md)和[样式](references/frontend-style-change-rules.md)按目标模型核对。字段绑定查同业务对象的字段类型，`OperationKey` 查实体操作或同模型同节点的标准动作。
- 跨接口、弹窗或分录见[字段联动](references/field-integration.md)。必录、锁定、显隐和允许复制按[属性适用性](references/property-applicability.md)对照同布局的正常同类控件，复核实际打开状态。
- [插件挂载](references/plugin-change-rules.md)先取证对象、页面或操作和插件身份。按涉及的对象查[继承](references/inheritance-reference.md)、[多语言与术语](references/localization-term-reference.md)或[主实体](references/mainentity-reference.md)。

## 变更输出与交接

用简体中文交代业务改动、目标与血缘、修改人和时间、结构与绑定依据、候选及回滚位置。分别说明静态检查、在线保存、导入、部署和入口验收的实际结果与缺口，保留用户已确认的验收结论。
