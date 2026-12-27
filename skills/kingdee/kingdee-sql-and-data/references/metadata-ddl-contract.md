# 元数据到 DDL 契约

## 输入证据

DDL 生成前先用 `kingdee-metadata-analyzer`、当前项目元数据文件或目标环境只读查询确认：物理表、字段列名、字段类型、长度/精度、可空性、主键、索引和 `dbRoute`。表单字段标识不能直接当物理列名。

生成器只接受归一化 JSON：

- 根字段：`table`（或 `table_name`）、可选 `db_route`、`columns`（或 `fields`）、可选 `indexes`。
- 列字段：`name`（或 `column_name`）、`type`（或 `data_type`）、`nullable`；字符串必须给 `length`，decimal 必须给 `precision` 和 `scale`，主键用 `primary_key=true`。
- 索引字段：`name`、`columns`、可选 `unique`。

未知类型、缺失长度/精度、非法标识、重复列/索引、索引引用未知列或 `default`/`default_sql` 都必须失败；不得静默回退为 `VARCHAR(255)`。

## 存量列与原生导入

沿实际写入链核对来源、快照、历史分录及多语言列的容量，结合现有数据长度、索引、约束和组合字段独立上限判断影响。区分存储容量和业务限长，不能按同名批量改列。

导入前记录结构与数据基线。原生导入后逐列核对实体 `MaxLength`、类型、可空性、默认值和实际建列，注意平台可能已同步部分列。按授权仅修正仍有差异的列，遇到非预期类型或缩容风险先复核。按目标方言的事务能力核实变更前后数据、索引和约束，保留原执行稿。导入失败也先回读，不直接重跑删表、删列等破坏性 DDL。

## 同步删除表与列

平台删除元数据后可能保留物理表或列。删除实体或存储字段时，同次处理对应的专用表或列。仅移除模板、布局、控件或非存储字段时不执行删表删列。

已安装的元数据修改入口支持 `review-storage` 时，可用它只读核对原包与候选包的差异或整对象删除范围，并对照独立查库清单。该命令不生成或执行 DDL。未安装时按以下步骤逐项核实。

1. 删除前用原元数据核实环境、数据中心、`dbRoute`、实际实例、库和 schema，逐项比对主表、分录、关系及多语言表中的真实映射。已删除时从原包或备份追溯，禁止按标识或命名规律猜表列。
2. 核查设计态和运行态引用、共用存储、外键、索引、视图、触发器等依赖，以及表内记录和目标列存量值。按[执行契约](#执行契约)备份结构和受影响数据，核实可恢复性。映射不明、缺对应 DDL 授权、仍有共享或引用、存量数据处置未核清或其他条件不满足时保留该项，列明未完成原因。
3. 确认对应元数据已删除且没有新增依赖或数据变化后，按目标方言和依赖顺序仅处理批准清单内仍存在的表或列，禁止级联强删。提交后从目标写库独立查询系统目录，逐项确认已删除，核对保留表列、约束及数据与基线一致。部分生效时先回读差异再续办。

## 确定性生成器

```text
python3 scripts/metadata_to_ddl.py inspect --metadata <schema.json> --dialect postgresql
python3 scripts/metadata_to_ddl.py generate --metadata <schema.json> --dialect postgresql --output <schema.sql>
```

支持 `postgresql`、`mysql`、`oracle` 的共同基础类型：`string`、`text`、`integer`、`bigint`、`decimal`、`boolean`、`date`、`datetime`、`binary`。生成器只生成 `CREATE TABLE` 和显式索引，不生成连接配置、不读取数据库凭据、不执行 DDL、不生成 DROP/ALTER。

这些是本地生成器的目标方言，不代表已生成符合二开安装包要求的 KSQL。用于二开安装包时还需单独确认 KSQL 兼容性；不能把某数据库方言生成通过写成安装包可移植性验证通过。依据：[二开安装包制作](https://vip.kingdee.com/knowledge/specialDetail/218022218066869248?category=475348205593507584&id=43334364940533760&type=Knowledge&productLineId=29&lang=zh-CN)的 SQL 上传说明（更新于 2026-07-30，未标最低版本）。

输出已存在时必须显式传 `--overwrite`。路径使用 UTF-8，支持空格和当前平台分隔符；POSIX 上也兼容相对 Windows `\` 分隔符。

## 执行契约

- `inspect` / `generate` 是本地只读或本地文件生成，不代表数据库应用成功。
- 执行 DDL 前核实环境、数据库路由、schema、对象清单、变更窗口、影响评估、备份与回滚、授权引用和执行工具。契约完整后按批准范围执行，不重复确认。
- 生产只读元数据核对在目标、范围、授权、分页/超时已知时可以直接执行。
- 数据库执行工具不可用时输出 `generated_not_executed`；不得用本 skill 的生成器假装已部署。
