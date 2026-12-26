# 苍穹资料导航

## 按任务选择
- 插件类型见[速查](plugin-types-cheatsheet.md)和[场景矩阵](../rules/decision-matrix.md)。API 候选见[速查表](../rules/cheat-sheet.md)，同类 Java 模板在 `assets/`。
- 开发红线：`references/rules/constraints.md`、`references/rules/anti-patterns.md`
- 平台基线：`references/rules/platform-baseline.md`
- 关键事实停问与离线兜底：`references/rules/fact-confirmation.md`
- 注释规范：`references/governance/comment-policy.md`

## 插件资料
- 表单/单据/列表：`references/base/plugin/plugin-form.md`、`references/base/plugin/plugin-bill.md`、`references/base/plugin/plugin-list.md`
- 操作/BOTP/回写：`references/base/plugin/plugin-operation.md`、`references/base/plugin/plugin-botp.md`、`references/base/plugin/plugin-writeback.md`
- 报表/工作流/任务/OpenAPI：`references/base/plugin/plugin-report-data.md`、`references/base/plugin/plugin-workflow.md`、`references/base/plugin/plugin-task.md`、`references/base/plugin/plugin-openapi.md`

## SDK 与高级主题
- DynamicObject / ORM：`references/adv/dynamic-object.md`、`references/base/sdk/sdk-orm-access.md`
- 基础资料查询：`references/adv/basedata-query.md`
- 事件和事务：`references/adv/event-lifecycle.md`、`references/adv/operate-chain.md`、`references/base/sdk/sdk-tx.md`
- 元数据和视图：`references/adv/entity-metadata.md`、`references/adv/view-handler.md`
- 报表查询与表头交互见[报表入口](report-development.md)。项目封装见[QueryUtils / AlgoUtils](adv/query-dataset.md)。

## 质量与审查
- 苍穹 Java 自检规则：`references/quality/ai-code-review-patterns.md`
- 苍穹 Java 扫描规则：`references/quality/cosmic-java-scan.md`

## 工具入口
- 表单元数据：`scripts/cosmic-form-metadata.py`
- 基础资料查询：`scripts/cosmic-basedata-query.py`
- API 查询：`scripts/cosmic-api-knowledge.py`
- 配置检查：`scripts/cosmic-config-check.py`。扩展点查询用 `scripts/cosmic-extpoints-query.py`，静态检查与历史扫描在 `scripts/lint/`、`scripts/scan/`。
- 交付前检查：`$KINGDEE_COSMIC_SKILL_ROOT/scripts/cosmic-post-check.py`
- 实体元数据、绑定插件和上下游关系全景分析：使用 `kingdee-metadata-analyzer`

## 业务专题与其他 Skill

- BOTP、数据对象、查询与消息分别见[转换](botp-convert.md)、[DynamicObject](dynamic-object.md)、[查询与 DataSet](query-dataset.md)、[Cache/MQ](cache-mq-runtime.md)。
- [元数据改动](workflow-metadata-change.md)、[扩展点盘点](extension-inventory.md)、[导出](list-export-format.md)、[OpenAPI 字段合同](openapi-metadata-contract.md)。
- 工作流按[主题](workflow-task-subject.md)、[提交审核](workflow-submit-audit.md)或[参与人](workflow-participant-behavior.md)选择。单据水印见[表单插件](base/plugin/plugin-form.md#按单据内容生成水印)。
- 元数据查有效继承和移动、派生页面挂载，复用同环境 inventory。工程与 COSMIC_HOME 用 `kingdee-kddt`；页面脚本、独立控件、服务端脚本、ISCB 各用对应 Skill。登录、外部 OpenAPI、KSQL 分别用 `kingdee-cosmic-login`、`kingdee-openapi-client`、`kingdee-sql-and-data`。[平台命令](../../kingdee-platform/references/platform-cli.md)用 `kingdee-platform`。启动和[页面测试](../../kingdee-testing/references/ui-testing.md)用 `kingdee-testing`。
