# 实际元数据知识库

日常修改离线使用同环境 `knowledge/<environment>-current`。执行器和 `verify-knowledge` 共用固化知识校验，检查版本、计数、载荷和标准记录哈希。

## 换机和独立安装

知识库参数可传目录、`@dev` 或 `@prod`。两种简写分别选择 `dev-current`、`prod-current`。设置 `KINGDEE_KNOWLEDGE_HOME` 时只查指定的父目录，未设置时依次查本入口的 `knowledge` 和用户目录的 `.kingdee-dev/knowledge`。找到的清单无效或环境不符就停止，不切换其他来源。不同项目分别指定目录。

用 `python3 scripts/metadata_knowledge.py verify-knowledge @dev` 校验，生产改用 `@prod`。缺资料时仍可做包内检查。不要把其他环境的资料当成本环境证据。

在本 Skill 根目录运行 `python3 scripts/metadata_knowledge.py copy-knowledge 原目录 --environment dev --output 新目录`。生产用 `--environment prod` 并另选目录。命令只复制指定环境的清单、结构和标准记录，在复制前后校验环境及内容，拒绝覆盖已有目录。无须登录或访问数据库。

新机用 `python3 scripts/metadata_knowledge.py verify-knowledge 新目录` 复查。将该目录作为 `metadata_author.py` 所需的知识库参数。放在插件缓存和版本库外的私有位置，下次升级继续使用。校验通过只说明副本完整，变更前另核目标版本。公开安装包不含项目快照。

## 可用性决策

1. 同环境 current 有效：离线继续，不探测数据库。
2. current 缺失但有已验证同环境快照：从快照本地重新固化，不连接数据库。
3. 两者都没有：仍可 inspect、比较和收集包内证据；可据可信目标包制作本地候选，标明模型、父容器或绑定等待验证项；知识库验证器仍要求完整知识，不伪填其通过状态。
4. 只有在知识确需刷新且已获得只读访问授权时才连接元数据库。不得用其他环境知识替代。

## 刷新来源

按[快照合同](snapshot-contract.md)在目标环境的只读事务中采集以下内容。

- `t_meta_entitydesign`、`t_meta_formdesign` 的全部 `fistemplate='1'` 记录及可解析祖先闭包；
- `t_meta_mainentityinfo` 的全部模板行；
- 实体/表单 `_l` 和 `_term` 侧表；
- 设计引用登记、应用上下文和数据库结构发现结果。

范围由数据库字段和 `fistemplate='1'` 决定，不用 `bos_` 前缀、名称或开发平台分页结果猜模板。连接强制 `transaction_read_only=on`，采集后回滚并关闭连接。

## 固化文件

`knowledge/<environment>-current/` 包含：

| 文件 | 执行时用途 |
|---|---|
| `manifest.json` | 环境、快照时间、来源哈希、全部 payload/标准记录哈希和计数 |
| `entity-types.json` | 实体节点、模型、XML 父节点、属性、值形态、子节点顺序和实例 |
| `form-types.json` | 表单/列表/布局结构节点的同类合同 |
| `control-types.json` | 实际控件类型、功能族、宿主模型、页面模型、语义父容器、属性和值形态 |
| `model-matrix.json` | 每种 `ModelType` 实际出现的实体/表单节点集合 |
| `binding-matrix.json` | 实体字段—控件绑定、实体操作—表单节点绑定，以及无实体操作定义但实际存在的标准表单动作 |
| `identity-contracts.json` | 每类节点在各模型/父节点下的实际身份属性；身份生成状态单独记录 |
| `mainentity-contract.json` | 主实体实际列、值形态和各模型非空列 |
| `localization-term-contracts.json` | 四个 `_l/_term` 侧表的实际列、locale 和行形态 |
| `standard-entity/form*.jsonl.gz` | 精确祖先 XML、侧表和哈希，用于解析继承差量 |
| `standard-reference-registry.jsonl.gz` | 只有登记、没有定义内容的祖先；命中时阻塞写入 |

类型目录不是手写白名单。平台升级、模板变化或目标环境改变后必须重采；不能把另一环境的目录当当前环境合同。

## 自动判定顺序

1. 按业务单元 `kind + number + document` 唯一定位。
2. 从实际 `InheritPath/ParentId` 按 `fid` 加载实体链或表单链；近祖先覆盖远祖先。
3. 用 `Key/Id/oid/OperationKey` 唯一定位节点并还原有效属性。
4. 实体/普通结构查“kind + ModelType + XML 父节点” profile。
5. 控件再查“控件类型 + 宿主 ModelType + 页面 ModelType + 语义父容器” profile；基础资料、单据、列表、移动端和报表互不默认兼容。
6. 控件字段绑定查同业务对象字段类型及 `binding-matrix`，不能只验证字段名存在。
7. `OperationKey` 先查表单 `EntityId` 对应实体及其继承链中的 `Operations/Operation/Key`；找不到实体操作时，只接受 `binding-matrix` 中同模型、同节点类型、同操作键的实际标准表单动作。
8. 修改值检查属性适用性、值形态和目标实际枚举；插入新属性按实际子节点顺序定位。`observed_common_properties` 仅为样本交集，不是必填合同；`examples` 不是默认值或完整枚举，不能据此补必录或锁定配置。
9. 新增候选检查精确身份合同、格式和引用；`generation.status=unverified` 仅表示平台算法未知，不作为本地候选的前置禁令。旧快照中要求 DEV 创建的 reason 不覆盖 [本地新增](local-addition.md) 流程；无需改写已签哈希的知识文件。

## 内部查询命令

在 Skill 根目录运行，Windows 将 `python3` 换为 `py -3`。用实际知识目录替换 `<knowledge-dir>`。下方模型、父节点和控件取自内置 DEV 示例，其他版本按目标包选取。

```bash
python3 scripts/metadata_knowledge.py verify-knowledge <knowledge-dir>
python3 scripts/metadata_knowledge.py model-show <knowledge-dir> BillFormModel
python3 scripts/metadata_knowledge.py schema-show <knowledge-dir> \
  --kind entity --node-type TextField --model-type BillFormModel --parent-type Items
python3 scripts/metadata_knowledge.py schema-show <knowledge-dir> \
  --kind control --node-type BarItemAp --model-type BillFormModel \
  --page-model-type BillFormModel --parent-type ToolbarAp
python3 scripts/metadata_knowledge.py binding-show <knowledge-dir> \
  --model-type BillFormModel --field-type TextField \
  --control-type ListColumnAp --binding-property ListFieldId
python3 scripts/metadata_knowledge.py operation-show <knowledge-dir> \
  --model-type BillFormModel --operation-type Operation \
  --control-type BarItemAp --operation-key submit
python3 scripts/metadata_knowledge.py side-show <knowledge-dir> form_l
python3 scripts/metadata_knowledge.py mainentity-show <knowledge-dir> --model-type BillFormModel
```

`status=observed` 只表示目标环境标准模板中有实际完整实例；业务需求、基线血缘、平台身份、权限和运行结果仍分别验证。`unsupported` 表示当前知识/执行器没有覆盖该结构，须补查目标包或同版本依据，不等于平台禁止本地生成；已在可信业务包中合法存在的自定义节点可保留，但新增属性或移动仍需精确证据。

## 只读刷新

只有获准在线采集 `snapshot` 才需要驱动。缺件时在用户缓存或 `KINGDEE_METADATA_CHANGE_VENV` 指定的虚拟环境中安装 `psycopg2-binary` 并继续原命令。非空目录无可用虚拟环境时使用其 `.metadata-recovery` 子目录。可用 `KINGDEE_METADATA_CHANGE_PIP_INDEX_URL` 指定安装源。

```bash
python3 scripts/metadata_knowledge.py snapshot \
  --config <environment-config.json> --environment <environment>
python3 scripts/metadata_knowledge.py verify <snapshot-dir>
python3 scripts/metadata_knowledge.py materialize-knowledge <snapshot-dir> \
  --output knowledge/<environment>-current --overwrite
python3 scripts/metadata_knowledge.py verify-knowledge \
  knowledge/<environment>-current
```

刷新只允许目标环境只读数据库访问。`materialize-knowledge` 是本地生成文件更新，不是数据库写入。快照有重复编码、无效 XML、未解析祖先、未知模板表、缺失应用上下文或哈希错误时不得固化。
