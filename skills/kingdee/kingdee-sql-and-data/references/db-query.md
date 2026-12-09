# 只读查询

1. 复用本次同环境已验证的映射与连接；缺少数据中心、路由或库表信息时使用 [业务库定位](../../kingdee-metadata-analyzer/references/database-routing.md)。仅补齐本次查询需要的字段、分录和关联实体映射。CLI 缺少路由时，从同一环境的项目配置和实体绑定核实目标库后直接只读查询，不借用其他环境的配置。
2. 以用户指定编号、主键或范围参数化查询，使用 schema 限定表名、只读事务、超时和结果上限。跨库按限定关联 ID 分步读；达到上限时分页或标未完整，结束后关闭连接。
3. 按实际问题解释字段，区分无记录、NULL、0、日期缺失与页面显示为空。报表期次先确认是业务期号还是排序序号，截图列只作线索。
4. 分开说明源数据、报表处理与页面显示；本地源码不证明生产运行版本。失败按路由入口返回的阶段和错误类别处理，只补缺失证据。

只读调查不改配置、权限或数据。写入另按 [数据变更契约](approved-data-change.md)。

## PostgreSQL 回读

使用 `scripts/kingdee-readonly-query.py`，通过 `--env` 选目标环境，或传入与该环境匹配的 `--config`。连接在只读事务内执行。

- `--entity 实体 --metadata-only` 核对元数据和映射。需要另行指定映射时用 `--mapping`。
- 查询时加 `--sql-file 文件 --params JSON数组 --limit 行数 --timeout-ms 毫秒`。已知业务库可传 `--business-db` 和 `--table`。映射不足时先补证，按同一单据或实例核对字段值。
- PostgreSQL 驱动为 `psycopg2`。若当前解释器缺包，使用已有安装该依赖的解释器或元数据分析 Skill 的 Python 引导器。

## 旧工具资产

旧 `db-query/libs` 的 JDBC/PowerShell、class 和 DTS 运行时未随 Skill 迁移。普通查询复用已有工具；若另行迁移，核对以下资产、JDK、连接模板及 OpenAPI scope/凭据合同。这些指纹不代表工具已安装。

| Source file | sha256 |
|---|---|
| `db-query/libs/ojdbc8-21.1.0.0.jar` | `0ffdd8cf8b5012ef3b3c810ddbbaafc7c14bdcf93324d2cab45b0de79b2bde19` |
| `db-query/libs/postgresql-42.7.5.jar` | `69020b3bd20984543e817393f2e6c01a890ef2e37a77dd11d6d8508181d079ab` |
| `db-query/libs/DbQuery$ConnInfo.class` | `b30b4a23528118812ec2468d3fad1896cc9d304d2518f3400cecb2b48d8585ab` |
| `db-query/libs/DbQuery.class` | `7ccaa17ac776000014fa4808587c8a8fc239044864e03551ff2e86fc9bc2289b` |
