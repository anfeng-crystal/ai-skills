# 苍穹平台命令索引

## 运行与取证

脚本在本 Skill 的 `scripts/`，从业务工程运行，入口参数 `--env dev` 或 `--env prod` 放在子命令前。老项目中的 `kingdee-dev.py`、`kingdee-dev-menu.py` 保留为兼容入口。站点、数据中心和库路由读取工程内的 `ok-cosmic.<环境>.json` 和 `config/kingdee-cli.<环境>.json`。首次登录需要的凭据读取工程私有 `.env` 或进程环境；已有会话可直接复用。

DEV 与生产共用命令、参数、平台权限、预检与回读。按 `--env` 使用各自的私有配置及会话，核对站点、数据中心、账号和库路由。写入、发布、刷新及清理均须有该环境和对象的授权。

1. `kingdee-platform.py` 操作资源，`kingdee-menu.py` 定位菜单。原生表单命令由 CLI 复用目标数据中心的登录会话，调用方直接读取命令结果。
2. 先按要完成的开发操作或验收点选择命令，从同环境回读唯一业务编码、表单、菜单或实例。普通应用用菜单脚本的位置参数 `表单标识`；有歧义时补充 `--app`、`--parent`、`--name`。集成、调度用下表的菜单命令。在线执行前核对任务许可、数据源指向、目标对象和原状态。
3. 解析 stdout 的 JSON 和进程退出码。按编码、内码、发布版本、任务号或实例回读终态。指定预期时要检查断言字段；纯查询成功仍需比对业务预期。原生步骤的 `step` 和 `traceIds` 可用于关联查询。
4. 状态未明时按[写入与超时恢复](#写入与超时恢复)续办。`logs query` 按 TraceId、带时区的时间段及行数查 Monitor。需按类名筛选或直连服务器时，按[日志来源](../runtime/kingdee-observability/guide.md)选择入口，证据脱敏。

`junit` 和 `schedule-detect` 会执行作业，菜单 `--preview` 会填表，`--parse-only` 会上传并建立解析任务。`test-fixture` 只覆盖内置示例。复用已有授权，越出范围才停。

## 步骤输入与产出

开始时在本地记本轮环境、应用或对象、目标版本、授权范围和验收点。每步只取表中输入，原件与完整回执留本地。给下一步传证据路径、覆盖数量、版本或摘要、差异和待补项。需要解释某条异常时只取对应位置，交付原件时用文件。

| 步骤 | 输入与本地处理 | 下一步用的证据 |
| --- | --- | --- |
| 取基线 | 以环境、对象、包型和版本查现有证据。`metadata export --output` 只补缺失或失效的基线，每个所需包型取一次。原包、授权模板和运行回读各存一份。 | 原包路径、对象、版本、SHA-256，缺失的必要包型 |
| 改动和预检 | 由变更清单决定受影响的实体、布局、脚本和同类路径。用 CLI 批量解包、比较和检查，复用未变项的结果。共享逻辑变动时重编引用它的入口。 | 变更对象和依赖、首个阻塞项及位置、各检查的结果数和差量产物路径 |
| 写入和回读 | 只提交获准的差量产物。记录原请求并独立回读设计、运行和挂载。遇超时先查原请求。业务验收需要重导时，只取本次变更和回读缺口。 | 请求或任务号、回执、实际生效版本和差异 |
| 验收和排障 | 先复用该版本的原场景、入口和基线。失败用原动作的 Trace、实例和生效版本定位，只补能区分候选原因的最小证据。 | 失败位置和依据、已核结果、相关正反例及未验项 |

每次追加查询或重试前，先指出它要关闭哪个缺口以及输入、版本、观察窗口或状态有什么变化。证据足以判定、已知条件无法满足，或同一输入无法提供新证据时，结束该项的重复调用，保留可接续的缺口并继续独立步骤。已获准的异步等待按原任务号与约定期限核状态。

## 导出与复用

元数据、单据、报表、模板、脚本附件、集成资源和 API 文档都先查本次清单与已有目录。

- 只要内容时，核对工程、环境、数据中心、身份权限、组织、对象、版本及数据时点、筛选、模板和格式。用原回执和摘要确认有效后直接读同一份文件，各阶段传路径。名称或修改时间不足以判定。批量只补缺项。快照不明时先查当前版本，不能确定就保留缺口或按授权取新件。
- 跨命令取件用任务私有的[导出清单或回执](platform-cli-manual.md#导出回执)，同一已核快照传同一清单，使用返回的原路径。只留一份清单和必要原件，任务结束清理本次临时清单。只核状态用对应的查询。用户要求重导、验证导出动作、冷启动计时、导入后比对平台产物或取得指定时点备份时，按要求实做。若响应丢失，先查原任务、下载和落盘结果。
- 取件用原生 CLI 或同次回执的同站链接。不要同时点击下载、打开新窗口和再次请求文件。仅在验真实下载动作时走相应入口。只验可用性时可用命令支持的验证后丢弃方式。工具回归用离线样本，不触发用户浏览器下载。
- 分开计制作次数、取件次数和多余文件。ZIP 外层摘要不同仍可核对内层清单与内容，不自动合并不同范围的原包。中转用任务私有临时目录。浏览器取件后核实下载对象已释放、系统下载目录及浏览器托管目录的本次增量。仅清理核实归属且无需保留的副本。保留原包、交付及回退件，不批量清理目录或共享缓存。

## 写入与超时恢复

按实际数据源区分读、写、发布和清理授权，本机连接生产仍按生产范围。执行前核对环境、对象、输入、数量上限、预期、原值与恢复方式。记录本次生成的编码、版本、任务号或 TraceId。

| 查到的状态 | 接续动作 |
| --- | --- |
| 超时、断连、执行中或结果不明 | 在原环境按对象和请求标识回读原任务及实际状态。只有任务查询权限时，交代下一步要核的版本、对象和判断依据。不要另发写入 |
| 完成且符合目标 | 复用回执和回读，继续未完成的步骤。发布、页面与业务结果分别验收 |
| 完成版本冲突、部分生效或疑似并发覆盖 | 停写，对照原基线查实际生效版本、影响范围和恢复权限。仅凭回执不能认定已回退 |
| 已确认未生效 | 核对失败原因、当前条件和原授权，仍在范围内才重试 |

只清理本次创建且获准清理的资产。本地清理不删除在线单据。约定保留的样本按交接范围留存。

## 结果判断

| 动作 | 可核对的结果 |
| --- | --- |
| 元数据导出、回导 | ZIP 内部的应用、分组、定义、语言和校验值。导入汇总、设计态和运行态回读。需比对平台产物时重导。原包用来回退 |
| 单据导入、导出与 PDF | 原生工作簿技术列、业务编码和内码，导出文件的格式与内容。PDF 核对选中的模板、页数及内容 |
| 值转换 | `test --expect` 比对实际返回值，映射、缓存和引用管理按相关编码回读 |
| 数据集成 | 根据启动方案和执行内码核对成功数量或分批结果，并读回目标单据及关系。定时触发核对对应作业 |
| 服务流程 | `release` 核对新的发布版本，`run` 或 `wait` 核对实例归属与终态。需要输出值时提供 `--expect-values`，并确认 `service-flow-output-verified`。资源写入回读 `service-flow-resources` 中的顺序、类别、别名、引用内码和来源 |
| 集成云 API 文件导入 | `--parse-only` 应到 `READY/PARSED`，覆盖导入核对任务终态和主资源状态，再回读登记并重导出比较。对已有编码按需显式传 `--replace` |
| 清单接口验证 | `api-catalog verify` 核对 OpenAPI 登记和第三方应用的单项授权，验证清单自查及另一条独立登记，再核对原有授权和登记是否恢复 |
| 调度试运行 | 隔离计划和作业的新运行记录，终态为 `COMPLETED`。并发产生多条新运行时须唯一关联本次 TraceId |

新导出使用已有目录下的新文件名。一般下载省略 `--output` 时只验证产物。元数据导出在 `--output` 与 `--discard` 中选择一项。

## 输入文件

### 数据集成方案

以下示例将验收用基础资料同步为验收单据。先确认两个对象已初始化、源记录存在，且目标样本在本次授权范围内。方案使用新的编码。

```json
{
  "name": "基础资料同步验收",
  "source_system": "示例系统编码",
  "target_system": "示例系统编码",
  "source_entity": "isc_unittest_demo_base",
  "target_entity": "isc_unittest_demo_bill",
  "mode": "BreakOnError",
  "mappings": [
    {"source": "number", "target": "billno", "candidate": true},
    {"target": "billstatus", "fixed": "A"}
  ],
  "filters": [
    {"field": "number", "comparison": "=", "value": "DEVCLI-EXAMPLE-BASE"}
  ]
}
```

示例的 `BreakOnError` 模式已用于基础资料到单据的同步验收。目标操作参数值为字符串。定时频率数值表示每小时次数。事件参数可重复提供，使用源对象登记的事件编码。启用增量同步后核对目标单据实际更新。

### 服务流程

只核状态用 `service-flow show 流程编码 --db-only`，兼容 `service-flow-check 流程编码 --db-only`。分看 `enabled`、`released`（`null` 表示未知）和当前版本的 `releaseMatch`。仅 `unique` 返回发布记录 ID，`missing` 或 `ambiguous` 不证明已发布。资源别名属于设计态，查实际引用用 `service-flow resources 流程编码`，查运行记录用 `service-flow instances 流程编码 --db-only`。核对结果无需重复导出 DTS。

编码无匹配或不唯一时先核目标站点、数据中心及 `eip` 实际库和集群。同名库分属不同节点时，查工程 `dbRoutesWithHosts` 中的路由和私有 `.env` 对应的 `KINGDEE_DEV_EIP_DB_HOSTS` 或 `KINGDEE_PROD_EIP_DB_HOSTS`。多个主机用逗号分隔。标为独立的路由缺配置或连接失败时不回退到元数据库节点。

两端都可用 `service-flow show 流程编码 --isolated-browser` 在临时 Chromium 中只读核对详情。按 `--env` 选用对应环境的账号，禁止接管其他设备。登录配置与核对步骤见[操作手册](platform-cli-manual.md)。

创建流程的 `--parameters` 读取有序 JSON 数组。每行提供 `name` 与平台简单类型 `type`，可加字符串 `description`、`default` 以及布尔 `input`、`output`、`array`。

```json
[
  {"name": "fixtureText", "type": "string", "default": "测试", "input": true},
  {"name": "fixtureDone", "type": "boolean", "output": true}
]
```

`--properties` 是对象，每次只提供要替换的字段。现有属性为 `name`、`comment`、`proc_digest`、`priority`、`auto_save_time` 和 `classification`。分类使用已启用目录编码。运行的 `--input`、`--expressions`、`--expect-values` 分别是按变量名索引的 JSON 对象。表达式的值为原生表达式字符串。变量名和多值属性须匹配发布定义。

资源文件由 `category`、`code` 和 `alias` 组成，例如

```json
[
  {"category": "isc_data_source", "code": "示例系统编码", "alias": "currentDev"}
]
```

`resource-add` 顺序追加。`resource-insert --before` 在唯一已有别名前插入。`resource-update --alias` 只接受一条替换配置。`resource-delete` 支持重复传入 `--alias`。别名与类别加引用内码的组合均须唯一。用 `resources` 回读结果。

### API 配置

| 登记命令 | 配置要点及字段依据 |
| --- | --- |
| `webapi create-native`、`update` | 源编码 `source`、`name`、`url`、`method`、`timeout`、字符集、开关及 `query`、`headers`、`body`、`response`、`assertions`。更新只提交要改的字段，分录按名称更新或追加 |
| `custom-api create` | 名称、脚本、输入输出分录、引用资源、分类与发布设置 |
| `mservice-api create` | 服务类别、云和应用定位、服务名、方法名以及有序的参数分录 |
| `external-api create` | 已有数据源编码、外部服务标识、入参和出参、REST 或 Web 服务相关选项 |
| `flow-api create` | `flow` 使用已发布的服务流程编码，填写名称、版本及登记设置，保存后回读流程引用、版本和摘要 |

## 命令索引

下表省略本目录的脚本入口。同一单元格以逗号列出可选子命令。参数拼写、必填、默认值、互斥关系和枚举以该子命令的 `--help` 为准。菜单巡检和读配置命令适合发现入口和取样。

| 命令族 | 操作与子命令 |
| --- | --- |
| `api-app` | 按编码 `show`、不保存的 `preview`、缺失时才创建的 `ensure`，见[增强型 Token 测试应用](platform-cli-manual.md#增强型-token-测试应用) |
| `api-catalog` | `verify` 可按需临时导入指定的 `queryOpenApi` 定义、添加单项授权并在验证后恢复。见[清单接口验证](platform-cli-manual.md#清单接口验证)。仅查询已授权登记用 [catalog-check](../runtime/kingdee-openapi-client/references/query-and-probe.md#核对-queryopenapi-清单) |
| `api-inspect` | 按完整路径核对 HTTP 动词、登记方法名、自定义分类与分组，见[参数与断言](platform-cli-manual.md#openapi-登记核对) |
| `metadata` | `review-formulas` 离线批量核对表达式、编号与模板，再按授权使用 `inspect`、`session`、`import`、`export`。`export`、`session` 和 `import` 默认纯 CLI，支持普通页面及独立 PC 布局 ZIP。已登录本任务空间时可直接指定 `--task-space` 复用会话，见[浏览器兜底](platform-cli-manual.md#浏览器兜底)。`session` 只核对导入窗口。`import` 核对文件汇总、设计态及运行主记录，实际入口按验收要求复核。 |
| `portal`、`menu`、`script` | [应用、分组、首页、菜单和脚本](native-portal.md) |
| `numbering`、`record` | [标准编号](native-numbering.md)和[资料单据](native-records.md) ，新增样本审查用 `record review-samples` |
| `reconcile` | [多表独立复算](native-reconcile.md)，核对报表实际值 |
| `storage-cleanup` | [物理表列清理](native-storage.md)，核对计划与实际目录 |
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

### 数据集成方案传输

导出单个方案用 `data-integration export <方案编码> --output <文件.dts>`。

DEV 元数据新增映射字段后，用 `integration-object sync-entity <实体编码> --system <连接编码> --expect-property <新增属性>` 刷新已存在的集成对象，回读目标属性后再导入方案。导入用 `data-integration import-dts <方案编码> <文件.dts>`。覆盖已有方案须加 `--replace`，编码和内码均需匹配。用 `--parse-only` 预览平台识别的主资源和引用，超时用 `data-integration import-results <方案编码> --task <批号>` 查原任务。方案导入和启动方案执行分别验证。

### DEV 和生产服务流程 DTS 导入

`service-flow import-dts <流程编码> <原生包.dts>` 只允许一个同编码的主流程。覆盖须带 `--replace`，且编码和内码必须相同。通过所选环境的服务流程列表打开原生导入向导（页面入口为“导出流程”右侧下拉中的“导入流程”），先核对解析批号、主资源和引用清单，再提交。关联引用沿用平台处理规则。DTS 导入、导出使用当前环境的独立 CLI 认证，优先验证并复用已有 CLI 会话。若在线原包与配置数据库的设计态不同，导出须用 `--expect-dts` 提供已经核实的同环境 DTS 基线，逐项比对主资源和引用。用 `--parse-only` 只解析，或用 `service-flow import-results <流程编码> --task <批号>` 查任务结果。导入成功后回读设计态节点、连线、变量及资源别名。导入和发布分别执行。
