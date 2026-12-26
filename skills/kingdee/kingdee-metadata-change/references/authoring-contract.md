# 执行器内部变更描述

本文件只供 agent 调用执行器时读取。根据用户目标和真实包生成 JSON，不让用户填写、选择类型或确认格式版本；不保存数据库凭据。

加载器自动补入当前内部版本；旧文件若显式声明不兼容版本则拒绝。业务字段如下：

```json
{
  "environment": "prod",
  "baseline_sha256": "<64位哈希>",
  "baseline_provenance": {
    "classification": "platform-exported",
    "evidence": "目标环境、导出时间、导出操作或版本库证据"
  },
  "changes": [
    {
      "action": "modify",
      "target": {
        "kind": "form",
        "number": "业务对象编码",
        "document": "ZIP 内成员路径（仅多成员歧义时）",
        "page_key": "页面 Key（仅多页面歧义时）",
        "node_type": "BarItemAp",
        "locator": {"key": "bar_submit"}
      },
      "set": {"Visible": "init,edit"},
      "unset": []
    }
  ]
}
```

`target.kind` 由实际单元自动决定，可为 `entity/form/entity_l/form_l/entity_term/form_term`。`locator` 只能选一个：`key/id/oid/operation_key/class_name`。`class_name` 只用于插件节点，且仍要求 analyzer 取证；继承差量节点可用 `oid`，但引擎必须在实际祖先链中解析出 Key、属性和父容器；不能人工猜测。

## 已有节点的本地命令

在 Skill 根目录执行，Windows 将 `python3` 换为 `py -3`。以下以 DEV 普通页面包为例，知识、原包与变更描述必须来自同一环境。

```bash
python3 scripts/metadata_author.py inspect original.zip
python3 scripts/metadata_author.py plan knowledge/dev-current original.zip --contract change.json
python3 scripts/metadata_author.py apply knowledge/dev-current original.zip --contract change.json --output candidate.zip
python3 scripts/metadata_author.py validate knowledge/dev-current original.zip candidate.zip --contract change.json
```

原始 `FormMetadata` 或 `EntityMetadata` 单文件可将上面的输入和候选分别换成 `original.xml`、`candidate.xml`，合同绑定原件哈希。单文件省略 `document`。先按页面、父容器、节点类型和身份核对目标，仅给出设计 XML 未授权修改时只做检查。保留原件的声明、命名空间、签名和未涉及节点，无需为粘贴场景统一重排或剥除 BOM。

字节补丁仅支持无 DTD 的 UTF-8 文档，`apply` 定位字节时检查。标量属性须唯一且无子元素。自闭合属性保留原名、前缀和标签属性。目标身份字段重复、同一属性重复写入、一个属性同时 `set/unset` 或 ZIP 重名成员都会阻断。除 `validate` 外，独立读取候选中的目标值，确认控件仍在原页面、身份与父容器符合合同，其他字节没有意外变化。

`plan` 退出 0 也可能返回 `candidate-required`，此时转到[新增候选输入](#新增候选输入)。`blocked` 先处理列出的具体问题。没有同环境知识时见[可用性决策](knowledge-base.md#可用性决策)。

`apply` 默认同时生成 `candidate.zip.rollback.zip`，可用 `--rollback-output` 指定位置。需要恢复时，将匹配的候选和回滚包还原到单独文件，核对原包 SHA-256。该命令只恢复本地文件。

```bash
python3 scripts/metadata_author.py rollback candidate.zip candidate.zip.rollback.zip --output restored.zip
```

## 血缘分类

分类及可信来源见[血缘规则](provenance-and-authoring.md)。`evidence` 记录可核实的导出或版本依据，不凭文件位置或外观判断。

## action 语义

| action | 输入 | 允许的结果 |
|---|---|---|
| `modify` | `set/unset` | 只改现有节点标量属性；身份和 ParentId 不变 |
| `move` | `new_parent_id` | 只改 ParentId；新父容器有精确实际 profile 且不成环 |
| `delete` | 无属性变化 | 只移除业务层完整节点；无外部引用 |
| `restore` | 无属性变化 | 只移除 `action=edit/reset/delete` 业务覆盖，使其继续继承 |
| `add` | 本地或平台候选中的唯一目标定位 | 本地构造后用 `verify-candidate`；平台导出也可用 `verify-platform-candidate` |

`modify` 不能携带 `Id/PkId/Key/MasterId/oid/ParentId`。多语言和术语层还须保留 `Number/LocaleId`。已有节点需要改 Key 或身份时，按完整迁移处理所有引用，不能伪装成普通属性修改；新节点的身份按 [本地新增](local-addition.md) 生成。

插件相关节点（`Plugin`、`Plugins`、`JsPlugins`，或其直接子节点）必须附带：

```json
{
  "plugin_evidence": {
    "source": "kingdee-metadata-analyzer",
    "reference": "目标业务对象、页面/操作和插件身份的只读取证标识"
  }
}
```

`source` 固定表示取证来源 `kingdee-metadata-analyzer`，即使安装名为 `kingdee-metadata` 也保留原值。先核实同一业务对象、页面或操作及插件身份，再填入非空、可追溯的 `reference`。

对新增控件上的非空 `Lock` 或现有控件的非空 `Lock` 写入，在对应 `changes[]` 记录原生允许值及证据：

```json
"lock_value_evidence": {
  "reference": "目标环境和版本、宿主/页面模型、控件及原生选项或导出路径",
  "allowed_states": ["new", "edit", "submit", "audit"]
}
```

示例列表对应已验证的 DEV 单据字段，不是通用默认值。执行器同时检查形态和选项成员；观察样本不能替代实际枚举证据。空值与未修改的历史值无需此证据。手工生成混合候选时按同样合同逐项对账。

## 新增候选输入

在基础字段之外再记录：

```json
{
  "candidate_sha256": "<候选哈希>",
  "candidate_provenance": {
    "classification": "local-authored",
    "evidence": "本次可信模板、身份格式和引用映射的实际记录"
  }
}
```

本地候选使用 `verify-candidate`，来源为 `local-authored`；确为平台导出的候选使用 `platform-exported`，可继续用 `verify-platform-candidate`，不得伪填血缘。`plan` 对具备结构依据的新增返回 `candidate-required`；`apply` 不构造新节点，改用任务内本地生成再校验。两个候选入口目前仅支持已有单元内新增，混合修改和新文件须单独对账。

每个 `changes[]` 都是 `add`，目标 locator 指向候选中新节点。验证器要求基线不存在该节点、候选存在且唯一、节点为完整定义、精确模型/父容器/字段绑定/操作绑定已观察；移除所有批准新增节点后，其他结构和非元数据成员必须与基线相同。

## 输出和复核

变更描述与候选同属派生产物。保存其 SHA-256、基线/候选 SHA-256、知识库 manifest SHA-256、每个节点的标准祖先链和匹配 profile。任何目标匹配数不是 1、任何属性或绑定无法解析、任何额外结构差异都必须停止。
