---
name: kingdee-sql-and-data
description: "设计苍穹表结构和物理列，查询对账、索引、数据变更、造数与主键取号、KSQL 解释校验、预置脚本、DDL、导入模板和配置泄露检查。业务编码预览及保存验收用 kingdee-testing。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.3.0"
  tags: "kingdee, cosmic, ksql, data, database"
---

# 苍穹 SQL 与数据

> Cross-platform Agent Skill

## 任务路由与操作模式

按任务选设计、只读或写入流程。写入方式与底层主键来源分别确认，直接 SQL 也须核实平台取号约定。业务编码预览、保存和展示由实现方配合 `kingdee-testing` 验收。流程内的变量和连接上下文交 `kingdee-iscb-script`。

设计表结构时先明确一条记录代表什么、由谁维护、何时更新。已有引用能满足实时展示时直接取值，明确要求快照、人工修订或定期持久化时保存并验证。分别说明统计对象、汇总范围和可见范围。按已确认口径和数据权限取数，现有权限不足以核实总体时说明缺口。总量不拆成无需求的维度分录。同一业务字段对齐类型和长度。对端报文要编码和名称时可从引用展开，不强制本端再存一份。面向业务方的目标表说明只呈现采用的结构和字段含义。已排除的方案、技术字段取舍和内部验证过程不写进正文。

已有离线库时按对应引擎只读打开，先查结构，无需连接平台。同步核值按[逐笔同步对账](references/db-query.md#逐笔同步对账)关联原实例与两端快照，区分原动作与补写。已有脱敏清单可运行 `python3 scripts/reconcile_sync.py events.json` 检查漏回执、实例复用和字段差异。

报表取数和性能用苍穹报表（`kingdee-report`），单据过滤、保存用[实体读写](references/query-dataset.md)。脚本相对本 Skill。

| 任务 | 入口与边界 |
|---|---|
| 联机查询、对账、索引 | 按[只读查询](references/db-query.md)核环境和路由。PostgreSQL 示例为 `scripts/kingdee-readonly-query.py --env dev --entity 实体 --table 模式.表 --sql-file 文件`。按目标选环境。映射不全时指定已核实的 `--business-db`。有绑定才传 `--params` 的 JSON 数组或对象。`--limit` 只限制输出。 |
| 造数或取号 | 按[前置数据与临时键](references/test-fixtures.md)只补缺失条件，不预写被测结果。独立新建时只复用引用，保留原单。取号不启动苍穹、不建草稿。另有启动要求时仍需交接[就绪实例](references/delivery-evidence.md) |
| 增删改或迁移 | 核对[变更契约](references/approved-data-change.md)，新增主表或分录查[键来源](references/insert-with-platform-id.md) |
| KSQL 校验 | `scripts/validate_ksql.py` 做[本地方言预检](references/ksql-spec.md)。ISCB 服务流程转 `kingdee-iscb-script` |
| 预置数据与配置 | 按[配置定位和 Git 泄露检查](references/config-management.md)核对来源，用[生成器](references/preset-data-script.md)限范围读取，输出审阅稿 |
| 元数据转 DDL | 按[物理列契约](references/metadata-ddl-contract.md)用 `scripts/metadata_to_ddl.py` 生成建表和索引。既有列变更核对来源、历史及语言列，导入后按实建差异处理 |
| 删除应用、实体或存储字段 | 按[同步删除表与列](references/metadata-ddl-contract.md#同步删除表与列)核对原映射、实际库和依赖，授权内备份并清理，独立查库确认。仅删除模板或控件不删列 |
| 导入模板 | 按[回填规则](references/import-workbook.md)保留模板结构并预检，按[平台命令范围](references/platform-cli.md)下载、导入和回读 |

## 数据核对流程

复用同环境已核实的路由和映射。查菜单挂载时，从节点沿功能标识核到目标表单和布局，避免把同名菜单当作同一入口。字典核对引用实体、编码与转换结果。未证实标 `contract_incomplete`，继续独立步骤。

## 写入门禁与失败处理

计划只读。写入须获目标和动作授权。数据行增删改先运行 `scripts/validate_change_contract.py --contract <文件>` 离线校验，该工具不校验 DDL。迁移或回填先核来源、真实关联键和目标集合。保存变更前值，按同一键限定写入并逐条回读，核实范围外保持原状。目标变化后重算范围。失败先核对事务、回滚与并发条件。

## 执行结果与输出

报告模式、环境、影响范围、回读结果和缺口。只生成未执行标 `generated_not_executed`。隐去凭据、连接串、内部地址与敏感样本。
