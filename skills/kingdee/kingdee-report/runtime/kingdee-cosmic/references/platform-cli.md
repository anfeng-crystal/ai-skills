# 苍穹平台命令索引

## 运行与取证

从业务工程运行，入口参数 `--env dev` 或 `--env prod` 放在子命令前。站点、数据中心和库路由读取工程内的 `ok-cosmic.<环境>.json` 和 `config/kingdee-cli.<环境>.json`。首次登录需要的凭据读取工程私有 `.env` 或进程环境；已有会话可直接复用。

DEV 与生产共用命令、参数、平台权限、预检与回读。按 `--env` 使用各自的私有配置及会话，核对站点、数据中心、账号和库路由。写入、发布、刷新及清理均须有该环境和对象的授权。

1. 用项目已有的平台 CLI 操作资源，用菜单命令定位菜单。原生表单命令由 CLI 复用目标数据中心的登录会话，调用方直接读取命令结果。
2. 先按要完成的开发操作或验收点选择命令，从同环境回读唯一业务编码、表单、菜单或实例。普通应用用菜单脚本的位置参数 `表单标识`；有歧义时补充 `--app`、`--parent`、`--name`。在线执行前核对任务许可、数据源指向、目标对象和原状态。
3. 解析 stdout 的 JSON 和进程退出码。按编码、内码、发布版本、任务号或实例回读终态。指定预期时要检查断言字段；纯查询成功仍需比对业务预期。原生步骤的 `step` 和 `traceIds` 可用于关联查询。

## 写入与超时恢复

按实际数据源区分读、写、发布和清理授权，本机连接生产仍按生产范围。执行前核对环境、对象、输入、数量上限、预期、原值与恢复方式。记录本次生成的编码、版本、任务号或 TraceId。

| 查到的状态 | 接续动作 |
| --- | --- |
| 超时、断连、执行中或结果不明 | 在原环境按对象和请求标识回读原任务及实际状态。只有任务查询权限时，交代下一步要核的版本、对象和判断依据。不要另发写入 |
| 完成且符合目标 | 复用回执和回读，继续未完成的步骤。发布、页面与业务结果分别验收 |
| 完成版本冲突、部分生效或疑似并发覆盖 | 停写，对照原基线查实际生效版本、影响范围和恢复权限。仅凭回执不能认定已回退 |
| 已确认未生效 | 核对失败原因、当前条件和原授权，仍在范围内才重试 |

只清理本次创建且获准清理的资产。本地清理不删除在线单据。约定保留的样本按交接范围留存。

## 命令索引

| 命令族 | 操作与子命令 |
| --- | --- |
| `api-inspect` | 按完整路径核对 HTTP 动词、登记方法名、自定义分类与分组，见[参数与断言](platform-cli-manual.md#openapi-登记核对) |
| `metadata` | `review-formulas` 离线批量核对表达式、编号与模板，再按授权使用 `inspect`、`session`、`import`、`export`。`export`、`session` 和 `import` 默认纯 CLI，支持普通页面及独立 PC 布局 ZIP。已登录本任务空间时可直接指定 `--task-space` 复用会话。`session` 只核对导入窗口。`import` 核对文件汇总、设计态及运行主记录，实际入口按验收要求复核。 |
| `portal`、`menu`、`script` | 应用、分组、首页、菜单和脚本 |
| `numbering`、`record` | [标准编号](native-numbering.md)和资料单据 ，新增样本审查用 `record review-samples` |
| `reconcile` | 多表独立复算，核对报表实际值 |
| `bill`、`template` | 单据 `check`、`session`、`import`、`export`、`preview`。默认原生 CLI。`check --expect present` 或 `--expect absent` 为每个编码断言一条或零条，返回 `counts`、`passed` 与相应退出码。模板 `list`、`show`、`configure`、`download`、`copy-print`、`export-print` |
| `integration-menu`、`platform-menu disp` | 原生菜单路径、表单标识、设计参数及页面加载 |
| `resource`、`test-fixture` | 只读取样，或创建与回读隔离单据和附件 |
| `conversion-check`、`workflow-check` | 核对指定字段映射、流程设计与发布定义 |
| `schedule-program`、`schedule-detect` | 核对计划、作业和执行程序，触发原生试运行 |
| `integration-object` | `show-table`、`show-entity`、`ensure-entity`、`sync-entity` |
| `value-rule` | `create-script`、`create-sql`、`create-constant`、`create-composite`、`create-java`、`create-mapping`、`create-candidate`、`show`、`test`、`export`、`usages`、`cache-show`、`cache-delete`、`mapping-sync`、`mapping-add`、`mapping-auto` |
| `data-integration` | `wizard-check`、`create`、`wizard-create`、`show`、`export`、`import-dts`、`import-results`。启动方案用 `trigger-create-manual`、`trigger-create-auto`、`trigger-create-event`、`trigger-show`、`trigger-enable`、`trigger-disable`、`trigger-run`、`trigger-wait`、`trigger-executions`、`trigger-export`。结果用 `trigger-batches`、`execution-attachments`、`execution-relations`、`execution-oid-mapping` |
| `service-flow` | `create`、`show`、`link-start-end`、`update`、`copy`、`release`、`enable`、`disable`、`run`、`wait`、`instances`、`export`、`resources`、`resource-add`、`resource-insert`、`resource-update`、`resource-delete`、`import-dts`、`import-results` |
| `integration-tool convert-code` | Curl 与集成云脚本互转，按需输出文件或准备原生测试页 |
| `webapi` | `create-native`、`update`、`show`、`enable`、`disable`、`copy`、`classify`、`category-create`、`category-show`、`export`、`export-zip`、`import-curl`、`import-swagger`、`import-dts`、`import-results`、`history`、`history-compare`、`history-restore` |
| `custom-api` | `create`、`show`、`enable`、`disable`、`export`、`document` |
| `mservice-api`、`external-api`、`flow-api` | 共同有 `create`、`show`、`enable`、`disable`、`document`、`export`、`export-zip`、`import-dts`、`import-results`、`history`、`history-compare`。微服务和外部系统另有 `history-restore`，外部系统另有 `copy`、`classify` |
| `logs` | `query`、`watch` 通过 Monitor 查询或监听指定 TraceId，两端均需 `--scope` 和 `--approval-ref` |
