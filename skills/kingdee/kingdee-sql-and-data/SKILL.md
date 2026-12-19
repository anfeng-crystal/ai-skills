---
name: kingdee-sql-and-data
description: "苍穹查库对账、索引、数据变更、造数取号、KSQL 解释与校验、预置脚本、DDL、导入模板及配置泄露检查。ISCB 打包用 kingdee-iscb-script。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.3.0"
  tags: "kingdee, cosmic, ksql, data, database"
---

# 苍穹 SQL 与数据

> Cross-platform Agent Skill

## 任务路由与操作模式

已给离线库时用对应引擎只读打开，先查表结构，无需连接平台。同步对账按动作关联实例终态与两端快照，逐笔核值和各自修改时间。保留缺失值，重试、补写和最终现状分开说明。

报表取数和性能用[苍穹报表](../kingdee-report/SKILL.md)，单据过滤、保存用[实体读写](../kingdee-cosmic/references/query-dataset.md)。脚本相对本 Skill。

| 任务 | 入口与边界 |
|---|---|
| 联机查询、对账、索引 | 按[只读查询](references/db-query.md)核对环境和路由。PostgreSQL 用 `scripts/kingdee-readonly-query.py` |
| 造数或取号 | 按[前置数据与临时键](references/test-fixtures.md)只补缺失条件，不预写被测结果。独立新建时只复用引用，保留原单。取号不启动苍穹、不建草稿。另有启动要求时仍需交接[就绪实例](../kingdee-testing/references/delivery-evidence.md#本地就绪与用户验收) |
| 增删改或迁移 | 核对[变更契约](references/approved-data-change.md)，新增主表或分录查[键来源](references/insert-with-platform-id.md) |
| KSQL 校验 | `scripts/validate_ksql.py` 做[本地方言预检](references/ksql-spec.md)。ISCB 服务流程转 `kingdee-iscb-script` |
| 预置数据与配置 | 按[配置定位和 Git 泄露检查](references/config-management.md)核对来源，用[生成器](references/preset-data-script.md)限范围读取，输出审阅稿 |
| 元数据转 DDL | 按[物理列契约](references/metadata-ddl-contract.md)用 `scripts/metadata_to_ddl.py` 生成建表和索引，未知类型不猜 |
| 导入模板 | 按[回填规则](references/import-workbook.md)保留模板结构并预检，按[平台命令范围](../kingdee-testing/references/platform-cli.md)下载、导入和回读 |

## 数据核对流程

复用同环境已核实的路由和映射。字典核对引用实体、编码与转换结果。未证实标 `contract_incomplete`，继续独立步骤。

## 写入门禁与失败处理

计划只读。写入须获目标和动作授权，先运行 `scripts/validate_change_contract.py --contract <文件>` 离线校验。目标变化后重算范围。失败先核对事务、回滚与并发条件。

## 执行结果与输出

报告模式、环境、影响范围、回读结果和缺口。只生成未执行标 `generated_not_executed`。隐去凭据、连接串、内部地址与敏感样本。
