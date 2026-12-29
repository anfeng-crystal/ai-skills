# 实体与字段变更规则

删除子树引用与继承字段的复核依据见[云端知识](https://chatgpt.com/space/page_39a9515828b88191a49edd3efba88b2a)；关键变更门禁继续按本文执行。

## 输入和保存

- 必录、唯一性和数值边界要核对目标保存操作。提交阶段才执行的规则不能证明草稿保存也会拦截。分别验证重复新增和原记录原编码修改。
- 数值控件要对照实际键入、失焦显示、保存响应和回读值。测试空值、零、负数、小数和边界。范围配置可能把越界值改为最小值，整数框可能移除小数点。服务端校验只能看到转换后的值。

## 是否需要存储

先按字段用途核对实体、取值来源和更新时点。能从当前引用或明细取得的实时展示值优先用现有属性、汇总或页面计算。需要冻结选用时的值、保存人工维护结果或定期更新时，按约定落库并核实实际保存事件。设计器是否可见和是否存储分别判断。

同义字段核对类型、长度和精度。只有各维度需独立维护或保留历史时才据此新增分录。只要求总数就按目标范围汇总。出站合同需要的编码和名称可在映射时展开，不据此给来源表增加同名副本。

## 自动定位

字段必须在目标 `EntityMetadata` 中按唯一 `Key/Id/oid` 定位。继承差量的 `oid` 由实际实体祖先链还原；字段类型、XML 父节点、属性和值形态来自 `entity-types.json`，不按名称猜标签。

页面上的标题、顺序、宽度、显隐和锁定不是实体字段属性，转到实际 `FormMetadata` 控件。一个需求同时新增字段和列表列时，合同包含两个独立节点，执行器自动验证绑定关系。

## 新增与换型的类型选择

新增或明确要求换型时，先确认业务含义、单值/多值、存储内容和交互需求，再从目标包、同版本声明或精确 profile 确认类型。下表用于定位候选，不是跨版本字段白名单；仅改标签或布局时保留既有类型，不据中文名称批量换型。

| 业务需要 | 候选与核对重点 |
|---|---|
| 单行、多行、长文本或富文本 | 分别核对 `TextField`、`TextAreaField`、`LargeTextField` 及目标支持的富文本类型/编辑器。长度、换行和富文本格式分别判断，不因长度超过某个经验阈值就选大文本，也不把富文本静默改成普通文本。 |
| 整数计数或普通小数 | 计数与计量数量分开；按实际数值范围和小数需求核对 `IntegerField`、`BigIntField` 或 `DecimalField`，不能仅凭名称“数量”选择类型。 |
| 业务金额或每单位价格 | 分别核对 `AmountField`、`PriceField` 及币种、计算口径；金额不限于多行求和，“报价”也不必然是单价。 |
| 带单位的计量数量 | 核对 `QtyField` 与实际单位字段的绑定及精度来源；已有或继承的 `UnitField` 能满足时复用，不为补齐模板自动新增单位、物料或换算功能。 |
| 普通比率或平台汇率联动 | 普通录入/展示比率可核对 `DecimalField`；需要汇率联动时核对 `ExchangeRateField` 的源/目标币种、汇率类型、日期、牌价关联。名称“汇率”不能代替这些语义，已有依赖可从目标元数据取证。 |
| 日期、日期时间或区间 | 分别核对 `DateField`、`DateTimeField`、`TimeField` 等目标类型及时间信息保留；区间按完整复合结构处理，例如 `DateRangeField` 的起止字段与列映射，不能只改一个显示控件便宣称存储合同完整。 |
| 单选/多选引用、单据引用或引用属性 | 核对 `BasedataField`/`MulBasedataField` 的实际引用对象与基数；组织、用户、辅助资料、关联单据及属性携带分别查对应合同。“员工/负责人”不直接等同用户；`RefBillField` 不因外观相似换成基础资料或文本，`BasedataPropField` 要定位所跟随字段及真实属性路径。 |

长度与精度须分清实体存储、控件显示及单位/币种策略，合法范围和可写属性按[属性适用性](property-applicability.md)核对；不把其他类型的属性、一个样本的数值或资料包预设当作通用默认，也不把有 `Precision/Scale` 属性解释为任意组合均合法。

选定类型后核对其实际必需的选项、单位/币种、引用目标、多选关系表或伴随节点，保留完整关联；缺项先从可信目标材料补证，不能为通过本地检查而静默退成普通文本/小数或删掉依赖。选择控件与实体选项存储分别定位；`RadioField`/`RadioGroupField` 等组合按目标完整节点核对，不把资料包的禁用标记套到必需的伴随节点。资料包 CLI 参数和命名约定不能直接当作元数据属性或当前执行器能力。

## 修改已有字段

- `modify` 只改已存在标量属性；字段 `Id/PkId/Key/MasterId/ParentId` 不变。
- 新属性先核对精确“字段节点类型 + ModelType + XML 父节点”的适用性；样本出现不等于本次应配置，规则见 [属性适用性](property-applicability.md)。目标类型不支持必录时不添加 `MustInput`，也不从接口必填推导实体必录。
- 布尔、数值、颜色和尺寸遵守实际值形态；复杂子树不能通过 scalar set 拼装。
- 类型、引用对象、集合/分录归属、物理列或默认值语义变化前，调用 `kingdee-metadata-analyzer` 盘点表单、列表、移动布局、报表、插件和数据消费者。

## 选择项的显示与存储

下拉等选择字段分别核对显示标签、实际存储值、顺序和默认值，按目标字段的真实结构修改。只改标签时保留原存储值及未涉及项；截图当前选中值不能证明默认值或完整候选集，不据此补造选项或编码。

更改存储值或移除正在使用的选项前，核对既有数据、规则/过滤条件及接口消费者；数据迁移交 `kingdee-sql-and-data` 按授权处理。删除影响当前默认值时先解决该冲突，不擅自选第一项作为新默认；未涉及的默认值和顺序保持原状。

## 新增字段

默认按 [本地新增](local-addition.md) 构造字段及新身份；本地候选用 `verify-candidate` 检查，平台导出候选可用 `verify-platform-candidate`：

- 基线不存在、候选恰有一个完整字段节点；
- 节点类型、模型和父节点有标准完整实例；
- 精确身份合同的共有身份属性齐全；
- 若同时新增控件，控件绑定值解析到该字段，字段类型—控件类型组合已观察；
- 移除批准新增节点后无其他结构差异。

不要求先在平台创建字段或证明平台内部身份算法。基于实际格式生成的新身份仍须检查冲突、引用，并在已授权目标环境导入验证。

## 实体与派生布局成组预检

一组包含一个实体及其基础表单、直接派生的 PC 布局。新增字段在实体定义，基础表单的 `FieldAp` 或 `EntryFieldAp` 用 `FieldId` 绑定。派生布局按父控件 ID 用 `action="edit" oid="…"` 继承位置和属性，避免另建独立编辑控件。保留布局自有按钮、容器和有效列表列。

```sh
python3 scripts/metadata_package_guard.py review-group new-base.zip \
  --layout new-layout.zip --previous-base current-base.zip --previous-layout current-layout.zip \
  --template ancestor-entity.xml --template ancestor-form.xml --all-fields
```

- 只读。每个布局或同版本祖先 XML、原生 ZIP 各传一次对应选项。祖先按设计类型和 `ParentId` 逐级匹配，缺失或不唯一时补齐证据。已有环境用目标当前包，布局按表单 ID 成对传入，未改的布局两侧可传同一包。新环境省略两类 `--previous-*` 参数，此时 `not-checked` 表示未检查导入顺序。
- 检查最终绑定、分录归属、列表字段根路径和覆盖目标。提供旧基础包时额外检查新增字段有基础控件。要求全量维护时加 `--all-fields`，查逐字段遗漏、重复、父链和设计隐藏，`emptyRuntimeVisible` 单列显式空 `Visible`，不等同于 `Invisible` 或 `action="reset"`。样式仅识别常见直接隐藏写法，引用对象下钻、移动端、权限和规则另验。
- `final.ok` 为真后核对 `newBaseOldLayout` 和 `oldBaseNewLayout`。`base-first` 或 `layout-first` 指明通过引用检查的先导对象，`either` 表示两种组合都通过。`skippedLegacyAdds` 提示过渡期旧布局与新父控件同 ID 同绑定，须核实实际位置。输入不完整、最终不通过或两条路径均受阻时退出 2。遇到 `blocked` 先查具体引用，按授权解除旧依赖或设计兼容过渡，再复检。静态通过仍需平台回读。

## 删除、移动和存储

- 删除前检查整个待删 XML 子树的身份与剩余节点引用；执行器覆盖包内标量引用及已观察的规则 `Fields/FieldId/Id`，随子树一起删除的内部引用不阻断。表达式、其它复合引用及包外消费者继续由 analyzer 取证，不能把扫描通过当作引用全集已清空。
- 继承字段差量用 `restore`，不删除或复制父字段。
- 改分录/父实体必须用 `move`，新父节点可解析且不成环；涉及存储或物理 DDL 时另交 `kingdee-sql-and-data`。
- `mainentityinfo` 只验证主实体映射和能力，不代替普通字段定义与物理列证据。

## 物理存储核对

删除元数据不会保证同步删除业务库的表或列。以下步骤适用于业务变更、应用撤销、回滚和测试清理。

1. 变更前留存目标环境当前原包、版本和摘要。用同环境运行映射和实际库目录核定数据中心、业务库路由、库、模式、主表、分录及子分录表、多语言表、拆分表、关系表和附属表。字段按实体、分录归属和字段 ID 查全实际列，包括复合字段和语言列。记录共享方、行数、有效数据、索引、约束、视图、触发器与外部消费者，保存可恢复的结构和必要的数据。不能按表名前缀、字段 Key 或后缀猜测。
2. 只删布局、列表列或控件时保留实体存储。恢复继承差量时核对祖先及最终有效定义。改名、换型、改归属、复用或替换 ID 时核实新旧映射、数据迁移和仍在使用的对象。共享表上只清本对象独占且不再使用的列。单独核对报告字段、引用属性、计算字段是否落库。
3. 按原包与最终候选执行下述只读核对。整应用按原实体逐一核对，另将变更前物理清单与全批结果对账。先补齐遗漏，未决依赖先处理。通过平台标准操作变更并独立回读设计态、运行态和剩余引用。切勿直接写元数据系统表。
4. 按同一对象清单在业务库复查。若实体已撤销而专属表仍存在，或字段已删除而原列仍存在，在既有授权范围内由 `kingdee-sql-and-data` 复核并完成物理清理。不得连带删除共享对象或级联丢弃未知依赖。超出授权、备份不足或发现应保留数据时停止受影响项。清理后重新查询库目录，核对保留对象、父表、数据和业务入口。操作返回成功、表为空或查不到元数据均不足以证明物理清理完成。回退要同时恢复结构、数据和元数据。

### 只读命令

在本 Skill 目录运行。输入为原生 ZIP 或独立 DYM、XML。一次核一个实体，原包与候选身份必须相同。撤销整个实体显式传原实体 ID。命令只核对提供的材料，不连接数据库或执行 DDL。

```sh
python3 scripts/metadata_package_guard.py review-storage old.zip --candidate new.zip
python3 scripts/metadata_package_guard.py review-storage old.zip --candidate new.zip --mapping map.json
python3 scripts/metadata_package_guard.py review-storage old.zip --candidate new.zip --mapping map.json --readback after.json
python3 scripts/metadata_package_guard.py review-storage old.zip --retire E --mapping tables.json --readback retired.json
```

首条先按 ID 列出 `removed`。删除项缺证据、仅完成映射的 `awaiting-readback`、残留或未通过均退出 2。无本地实体删除时 `no-local-removal` 退出 0，只说明本次未识别到删除。只有 `verified` 表示已提供的删除清单与两端回读相符。继承差量变化、同 ID 的存储属性变化、缺实体或不支持的嵌套结构需单独解析有效模型并核对迁移，不能当成已清理。

### 证据格式

以下为示意数据。将 `reference`、`catalog` 换成可追溯的脱敏取证位置。两份清单使用相同环境、库、实体和准确的模式、表、列。清单来自原始映射及独立回读，命令无法验证证据来源或发现清单和 XML 中均缺失的关联对象。

`map.json` 记录字段 F 对应的原列。多列逐条列出。删除多语言字段时在实际语言表的列记录加 `"role":"language"`。

```json
{"environment":"dev","database":"db","entity":"E","reference":"before/mapping",
 "objects":[{"owner":"F","schema":"public","table":"t_main","column":"f_old"}]}
```

`after.json` 的 `platform.absent` 列出原包中已经移除的本地定义 ID。库目录按原物理对象逐条显式记录存在性、依赖和使用方，不能以缺行代替不存在。删列时还要确认原表存在。

```json
{"environment":"dev","database":"db","entity":"E",
 "platform":{"reference":"after/platform","entityPresent":true,"absent":["F"]},
 "catalog":"after/catalog",
 "objects":[{"schema":"public","table":"t_main","column":"f_old","tableExists":true,
             "exists":false,"dependencies":[],"consumers":[]}]}
```

- 整实体撤销时将 `platform.entityPresent` 设为 `false`，`absent` 为空数组。原表记录如 `{"owner":"E","schema":"public","table":"t_main","role":"main"}`。主表用实体 ID，分录表用分录 ID 和 `entry`，相应的多语言表、附属表用所属 ID 和 `language`、`auxiliary`。表级回读省略 `column` 与 `tableExists`。已清理整表覆盖其所属列。保留表时仍要逐列核实。
- 经核实的共享或复用项在原映射记录加 `retain` 并写明依据。回读须存在且列明仍使用它的 `consumers`。已确认无持久化的对象在原映射顶层 `nonStored` 列 ID 并在原证据中说明，不能借此跳过 XML 明确的物理表列。纯非落库对象的两份 `objects` 均为空数组，也要提供平台及库回读。
