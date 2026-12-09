---
name: kingdee-sql-and-data
description: "查改苍穹数据库、准备测试数据及取号、校验 KSQL、生成预置数据、DDL 和导入模板。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.3.0"
  tags: "kingdee, cosmic, ksql, data, database"
---

# Kingdee SQL & Data
> Cross-platform Agent Skill: use host-neutral paths and current project commands.

## 选择入口

| 任务 | 按需读取或执行 |
|---|---|
| 找样本、对账 | [只读查询](references/db-query.md)。PostgreSQL 用 `scripts/kingdee-readonly-query.py`，按目标键回读 |
| 准备前置数据 | [前置数据与临时键](references/test-fixtures.md)。只补缺失条件，不预填被测结果。取号不启动苍穹、不存草稿。用户明确要求本地启动测试时按[本地就绪](../kingdee-testing/references/delivery-evidence.md#本地就绪与用户验收)执行 |
| 修改数据 | [数据变更](references/approved-data-change.md)。新增主表或分录核对[键来源](references/insert-with-platform-id.md) |
| 校验 KSQL | [语法和方言](references/ksql-spec.md)，`scripts/validate_ksql.py` 只做本地检查。ISCB 流程用 `kingdee-iscb-script` |
| 生成预置数据 | [生成器](references/preset-data-script.md)和[配置](references/config-management.md)。用 `scripts/config_resolver.py --cwd <项目根> --print` 定位配置，限范围读取源数据，生成审阅稿 |
| 元数据转 DDL | [DDL 契约](references/metadata-ddl-contract.md)，`scripts/metadata_to_ddl.py inspect` 或 `generate`。只生成建表和索引，未知类型不猜 |
| 导入模板 | [回填规则](references/import-workbook.md)。保留系统结构，按[平台命令范围](../kingdee-testing/references/platform-cli.md)下载、导入和回读 |

## 执行边界

- 复用同环境已核实的路由和表列，只补查所缺映射。字典按引用实体、编码和转换结果核对，目标变更后重算范围。无法核实时标 `contract_incomplete`，继续不依赖缺项的步骤。
- 计划只读，生成不执行。实际写入须有覆盖目标和动作的授权，先运行 `scripts/validate_change_contract.py --contract <文件>`。验证器不连接数据库。失败先核对事务和回滚状态，再重算范围与并发条件。
- 报告实际模式、环境、影响范围、回读结果和缺口。只生成未执行的产物标 `generated_not_executed`。凭据、连接串、内部地址和敏感样本不回显。按需用 `scripts/git_secret_guard.py --repo <项目根> --json` 只读检查。
- 路径相对本 Skill 根目录。脚本改动运行相关测试，共用逻辑变更跑 `python -m unittest discover -s scripts/tests`。
