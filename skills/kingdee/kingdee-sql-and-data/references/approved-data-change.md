# 已批准数据变更契约

各环境均按目标对象和授权范围执行。计划阶段只读。写入前核实目标库、记录、动作和恢复边界。报告不含凭据或业务敏感值。

## 元数据与范围

1. 按 [只读查询](db-query.md) 确认目标环境的 entity、field、entry、物理列、可空性和业务库，再窄查变更范围。同一物理表上的不同实体、阶段或布局必须分别确认业务入口和字段语义。
2. 把目标拆成独立赋值规则。外键、展示字符串、阶段字段分别列适用范围，不能因一列共表而扩大另一列范围。
3. stage 中保留业务键、目标值、映射证据和拒绝原因，对键和映射检查唯一性。已有行保留旧值；新增行记录预期缺行，并在执行时补齐实际主键映射。
4. 已有行的不可空列缺少映射时可 `preserve_old` 或 `stop`。新增没有旧值，需要赋值的不可空列缺少映射时用 `stop`；由已核实的数据库默认值生成的列按 DDL 省略。写入 `NULL` 须符合列约束、业务语义和批准范围。

### 多表关联范围

对每张参与查询或变更的表，记录目标环境、所属实体/主分录/子分录、dbRoute、实际实例/数据库/schema、物理列类型和证据。由已确认映射定位结构，不能用主表同名列代替分录列；映射未知时先补对应元数据，仍无法确认再列缺项，不跨库扫描碰运气。

不同路由可能指向同一物理库，同名库也可能分属不同实例。以目标连接和数据库合同确认能否在一个连接、一个事务内完成；不能把单库 stage/事务描述当跨库原子性证明。缺证据时继续独立取证和标注缺口的计划，不自行创建 dblink/FDW、导入中间数据或扩大数据库访问范围。

实际环境、可写目标或复制时点冲突须在写入前解决。PostgreSQL 在实际写入连接核对 `current_database()`、`pg_is_in_recovery()` 和 `transaction_read_only`。若配置指向备库或只读事务，沿同环境已授权配置核实主库与集群归属，再从写库重算候选。不要靠关闭只读保护、猜地址或换环境继续。提交后先从写库独立回读，备库有复制延迟时不重复写入。

影响范围 COUNT、预览 SELECT 和实际 DML 使用同一组已核对的关联与过滤条件，或同一份已验证 stage。新增以候选业务键和目标缺行为范围。分别识别一对多连接、未匹配和跨阶段行，并核对目标主键集合；数量相同不能证明集合相同。

### 关系重建

- 区分权威外键、旧目标值和业务编码。正在被修复/重建的目标列不能作为唯一关联键，除非目标环境已证明它与权威关系双射。
- 预检至少输出源记录数、唯一目标数、冲突组数、未映射数和源/目标 ID 集合差集；业务验收使用目标 ID 集合相等，不以“看起来接近”的计数代替。

### 实体迁移

- 枚举完整存储拓扑：主表、多语言 `_L`、分录/子分录、关系/多选表，以及引用基础资料是复用还是迁移。
- 每类表使用 `present` 或 `confirmed_absent`，并给非占位的 `evidence_ref`；空数组本身不能证明该类表不存在，主表必须至少一张。
- 为每张已确认表分别记录父键、旧新 ID 映射、结构化导入顺序、迁移前后行数检查和孤儿检查。未完成显式枚举时，不得称迁移范围完整。

### 症状修复

- 批量 SET 前建立因果目标：异常与正常样本、真实页面/formId、字段读取/布局路由链、活动流程实例、每个 SET 列如何影响症状，以及业务级后置断言。
- 只有分组相关性、状态分布或字段名猜测时保持只读；用户补充业务状态矩阵不自动授权把历史数据全量归一化。

## 事务执行

- 在单一事务中重算 stage 和待写入数，要求 `expected_rows <= max_rows` 且实际命中等于批准计数。
- 更新前保存 before image；UPDATE 的 WHERE 同时比较主键与旧值，防止覆盖并发变化。
- SQL 只从已验证 stage 取目标值；stage 中存在重复 key、未映射、冲突或越界行时停止，不做部分提交。
- 检查精确影响行数、目标一致性、残留异常和备份完整性后才提交。任何门禁失败都回滚。
- 更新后撤销时，只有当前值仍等于本次目标值才恢复旧值。新增按[新增取号与写入](insert-with-platform-id.md)记录写前缺行和实际插入结果，撤销时按本次主键、行快照和后续引用核对。

## 失败恢复

数据库报错或执行回滚后，先确认事务状态和 DDL 副作用。然后重新读取当前目标数据、映射和约束，重新生成 stage、冲突清单、`expected_rows` 和备份计划；不沿用失败前的计数或旧 stage。

若出现 `NOT NULL` 违规，直接追查哪个赋值表达式或连接把目标列变成 `NULL`；不能只根据失败行里其它空字段推断。修订计划必须补齐未映射策略和不可空列断言。

## 可验证 contract

```json
{
  "version": 1,
  "mode": "plan-only",
  "change_kind": "direct",
  "environment": "prod",
  "target": {
    "database": "target_db",
    "schema": "public",
    "table": "target_table",
    "key_columns": ["fid"]
  },
  "scope": {
    "where_sql": "bounded predicate",
    "expected_rows": 10,
    "max_rows": 10
  },
  "stage": {
    "enabled": true,
    "unique_key": ["fid"],
    "rejects_unmapped": true
  },
  "assignments": [
    {
      "column": "fk_target_org",
      "nullable": false,
      "mapping_missing": "preserve_old"
    }
  ],
  "transaction": true,
  "before_image": {"enabled": true},
  "concurrency": {"compare_old_values": true},
  "rollback": {"compare_before_restore": true},
  "verification": {"exact_affected_rows": true, "postcheck": true},
  "failure_recovery": {"rollback": true, "recompute_scope": true}
}
```

`mode=execute-approved` 时额外要求非空 `approval_ref`。新契约按物理动作设置 `operation` 为 `insert`、`update` 或 `delete`；旧版省略时沿用原有旧值比较。新增使用[完整契约示例](insert-with-platform-id.md#新增契约示例)。同批混合动作按表和动作列契约，共享已核实的事务边界。`change_kind` 仍表示业务场景，可为 `direct`、`relationship-remap`、`entity-migration` 或 `symptom-repair`；后三种分别提供 `relationship`、`storage_topology` 或 `causal_target` 证据对象。

`entity-migration` 的 `storage_topology` 使用以下结构；`unknown`、`tbd`、`n/a` 等占位值不能通过：

```json
{
  "enumerated": true,
  "classes": {
    "main": {"status": "present", "tables": ["t_main"], "evidence_ref": "metadata mapping ref"},
    "multilingual": {"status": "confirmed_absent", "tables": [], "evidence_ref": "field storage audit ref"},
    "entries": {"status": "confirmed_absent", "tables": [], "evidence_ref": "entry metadata audit ref"},
    "relations": {"status": "confirmed_absent", "tables": [], "evidence_ref": "relation metadata audit ref"}
  },
  "reference_strategy": "reuse verified target references",
  "import_order": ["t_main"],
  "parent_keys": {"t_main": "root table; primary key fid"},
  "id_mapping": {"t_main": "old fid to new fid mapping"},
  "row_count_checks": {"t_main": {"before": "bounded source count", "after": "exact target count"}},
  "orphan_check": true
}
```

```text
python3 scripts/validate_change_contract.py --contract change-contract.json
```

退出码 `0` 表示契约门禁齐全，`1` 表示安全门禁缺失，`2` 表示输入格式错误；它不连接数据库，也不代表 SQL 已执行。
