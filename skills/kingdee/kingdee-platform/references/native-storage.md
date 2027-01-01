# 元数据删除后的物理表列清理

由平台原生操作撤销实体或删除存储字段，并重导或回读设计态及运行态。保留删除前原包、运行时存储映射、平台回读、独立目录检查结果和引用核查。只移除界面控件、布局或模板时保留表列。实体保留的字段清理以同版回导候选和实际字段标识为准。

## 只读计划

从目标业务工程运行。`--env` 与契约、历史映射和平台回读环境一致。`route` 必须在该工程环境中映射到同一物理库。`form` 填表单编码，`entityCode` 填实体编码。整实体撤销用 `retire` 填原实体 ID，保留实体只删字段时用 `candidate` 指定同实体回导包。`mapping`/`readback` 使用 [review-storage 合同](../runtime/kingdee-metadata-change/references/field-change-rules.md#物理存储核对)。文件路径相对契约，引用记录可审计。示例编码及路径为占位。

```json
{
  "env":"dev",
  "route":"business",
  "database":"business_dev",
  "form":"example_form",
  "entityCode":"example_entity",
  "before":"original.zip",
  "candidate":"exported-after-platform-removal.zip",
  "mapping":"storage-before.json",
  "readback":"independent-readback.json",
  "ownershipReference":"reviewed entity and downstream consumer receipt",
  "targets":[{"schema":"public","table":"example_table","column":"old_value","exclusive":true}]
}
```

```sh
python3 scripts/kingdee-platform.py --env dev storage-cleanup plan --contract storage.json > plan.json
```

计划复用 `review-storage` 推导实际被移除的本地定义和归属，平台回读和 DB 当前状态分开复核。目标精确到 schema、表、列、OID 与结构摘要。清理适用于普通非分区表和可独立恢复的空存储字段。整表须零行，待删列须全部为 NULL，空字符串和零值仍是数据。存在共享、平台消费者、外部数据库依赖、未确认归属、非空数据或无法安全还原的复杂存储特征时返回阻断。结构内生对象如原表 TOAST 和本表所建索引随本表一并处理，受限 DDL 保持 PostgreSQL 的依赖拦截。

## 获准后执行与独立回读

```sh
python3 scripts/kingdee-platform.py --env dev storage-cleanup apply --contract storage.json \
  --plan plan.json --approval-ref '获准的清理记录编号' --write-service approved_service \
  --backup-dir local-private-backup
```

`--write-service` 使用已核实的 libpq 服务名及既有写连接，CLI 不接收明文凭据。待清理实例、只读规划实例、物理库和活跃主库状态须匹配。`pg_dump` 和 `pg_restore` 应为本机可执行且匹配目标 PostgreSQL 版本。命令按只读计划复核批准范围，绑定与源事务一致的导出快照，保全结构备份及 SHA-256，逐表核对备份目录。写事务先取得目标表的排他锁，锁内按结构摘要、依赖和数据实况重新检查。执行 `RESTRICT`，提交前按表及列核查，提交后再新建只读连接复查。备份后出现变化会退出，保留备份。结果未知时先独立回读，不重放已提交的删除。

恢复整表须经授权，先在隔离 PostgreSQL 验证同一个结构备份能恢复原名称、列、主键和索引。恢复保留表的一列时，用 `backup.json` 中的原类型和注释在经过重新复核的表上增补该空列。结构备份同时保留原全表定义用于对照，不能整表覆盖现存数据。局部回滚按同一备份摘要和当前 OID 判断范围。跨实例、分区关联、依赖、共享或已有数据的恢复另行设计。

## 本地验收

本机指定隔离 PostgreSQL 可执行文件目录后，可执行 `python3 -m unittest discover -s tests -p 'test_storage_cleanup.py' -v`，并设置 `KINGDEE_STORAGE_TEST_POSTGRES_BIN`。真实数据库测试只启动临时 Unix socket 实例，实例停止后自动清除。平台回读源在该测试中使用离线证据。正式 DEV 或生产 DDL 及真实平台删除后的联动由目标环境授权验收。
