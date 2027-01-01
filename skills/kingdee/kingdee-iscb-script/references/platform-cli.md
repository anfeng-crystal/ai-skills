# 集成云平台命令索引

示例列出平台 CLI 的参数。仅在项目已配置该工具时，按授权从业务工程传入相应参数。入口参数 `--env dev` 或 `--env prod` 放在子命令前。按子命令的 `--help` 核实参数。仅查状态不取包。

DEV 与生产共用命令、参数、平台权限、预检与回读。按 `--env` 使用各自的私有配置及会话，核对站点、数据中心、账号和库路由。写入、发布、刷新及清理均须有该环境和对象的授权。

解析 stdout 的 JSON 和进程退出码。按编码、内码、发布版本、任务号或实例回读终态。指定预期时要检查断言字段；纯查询成功仍需比对业务预期。原生步骤的 `step` 和 `traceIds` 可用于关联查询。

`--parse-only` 会上传并建立解析任务。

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
| 值转换 | `test --expect` 比对实际返回值，映射、缓存和引用管理按相关编码回读 |
| 数据集成 | 根据启动方案和执行内码核对成功数量或分批结果，并读回目标单据及关系。定时触发核对对应作业 |
| 服务流程 | `release` 核对新的发布版本，`run` 或 `wait` 核对实例归属与终态。需要输出值时提供 `--expect-values`，并确认 `service-flow-output-verified`。资源写入回读 `service-flow-resources` 中的顺序、类别、别名、引用内码和来源 |
| 集成云 API 文件导入 | `--parse-only` 应到 `READY/PARSED`，覆盖导入核对任务终态和主资源状态，再回读登记并重导出比较。对已有编码按需显式传 `--replace` |

## 命令索引

| 命令族 | 操作与子命令 |
| --- | --- |
| `integration-menu`、`platform-menu disp` | 原生菜单路径、表单标识、设计参数及页面加载 |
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

两端都可用 `service-flow show 流程编码 --isolated-browser` 在临时 Chromium 中只读核对详情。按 `--env` 选用对应环境的账号，禁止接管其他设备。登录配置与核对步骤见[服务编排和调试](#服务编排和调试)。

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

## 数据集成和值转换

先确认平台已有的数据源、连接和对象。当前账套数据源 `示例系统编码`、`dqzt` 已核对。通过 `integration-object show-entity` 回读业务对象。DEV 和生产均可用 `show-table` 按数据源编码、物理表名和路由查 TABLE 类型的对象。实体指向同名表也不能代替表对象。属性断言按实际字段名区分大小写。结果列出主键。自定义表对象（Z）须有全名、字段和主键才能通过配置检查。仍须单独核对实际表结构及写入结果。如需为已授权的验收场景同步实体，使用 `integration-object ensure-entity`，随后复查属性。

```text
--env prod integration-object show-table TK_EXAMPLE@SECD --system 数据源编码 --expect-property FID
integration-object show-entity isc_unittest_demo_base --system 示例系统编码
value-rule show 值转换规则编码
value-rule test 值转换规则编码 --input '01' --expect '甲'
value-rule usages 值转换规则编码 --kind plan
data-integration wizard-check --source-system 示例系统编码 --source-entity isc_unittest_demo_base --target-system 示例系统编码 --target-entity isc_unittest_demo_bill
data-integration wizard-create 新方案编码 方案.json
--env prod data-integration show 方案编码
--env prod data-integration export 方案编码 --output 生产方案.dts
integration-object sync-entity 实体编码 --system 连接编码 --expect-property 属性名
data-integration import-dts 方案编码 文件.dts --parse-only
data-integration import-results 方案编码 --task 任务单号
data-integration show 新方案编码
data-integration trigger-create-manual 新启动编码 '验收启动方案' --plan 新方案编码
data-integration trigger-enable 新启动编码
data-integration trigger-run 新启动编码 --expect-count 1
data-integration trigger-disable 新启动编码
```

规则支持脚本、SQL、常量、组合、Java 或微服务、人工映射及候选键配置。按规则选择 `create-*` 子命令，并用 `test --expect` 核对实际转换值。配置文件用 UTF-8。

定时使用 `trigger-create-auto`，`--start` 和 `--end` 均用带时区的 ISO 8601，数字频率表示每小时次数，`--interval 0` 配合 `--cron`。事件使用 `trigger-create-event`，每个实际登记的操作编码各传一次 `--event`。定时或事件触发后用 `trigger-wait` 和 `trigger-executions` 回读，按需用 `--scheduler` 核对任务注册及作业状态。用 `trigger-batches`、`execution-attachments`、`execution-relations` 和 `execution-oid-mapping` 核对分批、附件、关联单据和 ID 映射。验收同时回读目标数据，隔离启动方案测试后停用。

## 服务编排和调试

```text
service-flow show 流程编码
--env prod service-flow show 流程编码 --db-only
--env dev service-flow show 流程编码 --isolated-browser
--env prod service-flow show 流程编码 --isolated-browser
service-flow resources 流程编码
--env prod service-flow export 流程编码 --output 生产原包.dts
--env prod service-flow export 流程编码 --expect-dts 已核实的生产原包.dts --output 生产回读.dts
--env dev service-flow import-dts 流程编码 候选.dts --parse-only
--env dev service-flow import-dts 流程编码 候选.dts --replace
--env dev service-flow import-results 流程编码 --task 导入批号
--env prod service-flow import-dts 流程编码 候选.dts --parse-only
--env prod service-flow import-dts 流程编码 候选.dts --replace
--env prod service-flow import-results 流程编码 --task 导入批号
service-flow copy 源流程编码 --target 新流程编码 --name '隔离流程'
service-flow resource-add 新流程编码 --resources 资源.json
service-flow update 新流程编码 --properties 属性.json
service-flow instances 指定流程编码
--env prod service-flow instances 指定流程编码 --db-only
--env prod service-flow wait 指定流程编码 --instance 实例内码 --expect-event
service-flow wait 指定流程编码 --instance 已有实例内码 --expect-values 预期变量.json
integration-tool convert-code --from curl --to isc --input 请求.curl --output 转换.isc
```

`show` 默认使用 ego-browser。任务空间的默认标签若被扩展接管，在同一空间用 `task.newPage()` 取得空白页，保留原页和登录身份。macOS 受限进程无法启动桌面 Chrome 时停止该启动路径，不能自行改用其他身份或取消隔离。需要隔离只读详情时，加 `--isolated-browser`。按 `--env` 选择站点、数据中心和账号。DEV 使用 `KINGDEE_DEV_USERNAME` 和 `KINGDEE_DEV_PASSWORD`，生产使用 `KINGDEE_PROD_USERNAME` 和 `KINGDEE_PROD_PASSWORD`。临时登录必须与该账号已绑定的身份一致，不允许接管其他设备。退出时清理临时 Chromium 和专用会话文件。核对 `service-flow-loaded` 中的流程编码、`numberMatch=true`、正数 `items` 和最终的 `service-flow-readback`。此选项不执行流程。

隔离模式需要 Node.js、Playwright 和无头 Chromium。先在执行脚本的目录检查 `node -p "require.resolve('playwright')"`。缺包时按工程的依赖管理方式安装 Playwright，缺浏览器时运行 `npx playwright install chromium --only-shell`。浏览器启动失败时不会切换到用户的浏览器。

原生复制生成独立停用草稿。资源追加、在指定别名前插入、替换，以及按别名单条或批量删除均已实测。使用 `resources` 按顺序回读引用。对于准备发布的隔离流程，先核对图、入参和资源。已发布且启用的人工流程可用 `run --input` 传 JSON 标量或数组。原生表达式使用 `--expressions`，同一个变量只用其中一种。用 `--expect-values` 校验实际实例快照。已有实例选 `wait`。

事件验收先记录现有实例，再从业务页面操作。用 `instances --db-only` 只读最近实例的启动方式、发布版本、时间和状态，用 `wait --instance <实例内码> --expect-event` 核对本次实例属于 EVENT 发布版本且状态为 Complete。两条命令均不启动流程。还需按业务键核实目标数据和修改时间。

DEV 和生产均支持服务流程原生 DTS 的命令行导出、解析、导入和任务回读。生产必须显式指定 `--env prod`。原生入口是“服务流程列表 → 导出流程右侧下拉 → 导入流程”。生产站点缺少 `meta.auth.accountId` 时，可在本次命令的进程环境中传入已核实的 `KINGDEE_PROD_ACCOUNT_ID`。两者同时配置时必须一致。

`--parse-only` 会上传并创建解析批次。正式导入会重新解析，覆盖已有流程须指定 `--replace`。超时先用原批号查询 `import-results`，核对任务和主资源的状态。导入、发布、执行及业务验证分别记录。

先按目标环境配置 `KINGDEE_DEV_USERNAME` 或 `KINGDEE_PROD_USERNAME`，命令核对并优先复用同站点、数据中心和账号的已有 CLI 会话。没有可用会话时，从对应的 `KINGDEE_DEV_PASSWORD` 或 `KINGDEE_PROD_PASSWORD` 读取平台密码。图形验证码沿用 Monitor OCR，可用 `KINGDEE_CAPTCHA_PYTHON` 指定解释器。已有设备会话被服务端提示冲突时，只有明确获准才为当次命令设置对应的 `KINGDEE_DEV_ALLOW_SESSION_TAKEOVER=1` 或 `KINGDEE_PROD_ALLOW_SESSION_TAKEOVER=1`。会话材料放在 Git 忽略的私有目录。导出核对平台中的指定编码、内码和配置数据库中的设计态，再保留原包。若数据库与在线设计态不一致，可通过 `--expect-dts` 指定已核实的同环境原包。命令逐项比对主资源和全部引用，主流程的版本与修改时间除外。输出 `database_design_match` 和 `expected_dts_match` 记录两项校验，数据库不一致仍须排查。覆盖时先留存目标环境原包。导入确认核对唯一主流程和关联引用，平台按关联规则新增缺少的引用并保留已有配置。成功后回读设计定义，发布另走 `release`。

代码转换支持 Curl 与集成云脚本互转，`--prepare-test` 会打开原生脚本执行页并检查带入的脚本。

## 集成云 API 登记

```text
webapi create-native 新登记编码 webapi.json
webapi show 新登记编码
webapi export 新登记编码 --output 原登记.dts
webapi import-dts 新登记编码 修改后.dts --parse-only
webapi import-dts 新登记编码 修改后.dts --replace
webapi import-results 新登记编码 --task 任务单号
webapi history 新登记编码
webapi history-compare 新登记编码 1 2
```

`--parse-only` 用于检查文件和资源识别结果。需要覆盖同编码登记时，先留存原生 DTS，再用 `--replace`，检查终态并重导出核对。WebAPI 还支持停用登记的修改、复制、批量分类、历史还原、ZIP 导出、cURL 和 Swagger 导入。导入多操作 Swagger 时显式选路径和方法。POST 登记按原生要求填写常量 Content-Type。

自定义 API、苍穹微服务、外部系统 API、服务流程转 API 分别使用 `custom-api`、`mservice-api`、`external-api`、`flow-api`。原生登记保存后用 `show --platform` 回读配置。使用 `document` 导出文档，使用 `export` 导出 DTS。
