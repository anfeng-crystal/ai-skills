# 苍穹平台 CLI 操作手册

## 安装与启动

使用 Python 3.10 或更新版本。下文的脚本路径相对本 Skill，业务文件路径相对命令的工作目录。

可直接查看帮助。平台和菜单命令优先使用当前 Python 环境，首次缺包时按 `scripts/kingdee_dev/requirements.txt` 中的版本范围，用 pip 将所需依赖安装到用户缓存并继续当前命令。可用 `KINGDEE_TESTING_CACHE_DIR` 指定缓存目录。离线环境可在已有虚拟环境中预装依赖，或配置 pip 的本地包源。

```sh
python scripts/kingdee-platform.py --help
python scripts/kingdee-menu.py --help
```

- 用 `--env dev` 或 `--env prod` 选择环境。两端共用命令、预检和回读，在线操作使用该环境的私有配置、身份和权限。
- 原生 CLI 使用已验证的目标环境平台会话。浏览器传输和真实页面验收从 `PATH` 查找 `ego-browser`，或用 `KINGDEE_CLI_BROWSER` 指定可执行文件。空间、身份须匹配目标站点及数据中心。冲突时保留原登录。
- 环境凭据默认分别使用 `KINGDEE_DEV_`、`KINGDEE_PROD_` 前缀，按需读取 `USERNAME`、`PASSWORD`、`ACCOUNT_ID` 或 `OPENAPI_ACCESS_TOKEN` 后缀。OpenAPI 认证配置可用 `accessTokenEnv` 指定本环境的变量名。缺访问令牌或收到 HTTP 401 时才重新获取。权限错误直接回报。

用 `python scripts/kingdee-platform.py 命令 子命令 --help` 查看参数。下文的业务编码、时间和文件名均为示例，执行前替换成任务授权的对象。新下载使用已有目录下的新文件名。元数据导出在 `--output` 和 `--discard` 中选择一项。

## 导出回执

浏览器取单页原包异常退出时，先看错误信息。提示“原包已核验并保留”表示字节数、摘要、应用、分组和页面已核对，进程仍返回非零。沿用该文件并核查原任务空间。缺回执、内容不符或指定丢弃时不保留异常下载，不自动重发。

可信原件直接读。需跨进程复用时，先核实当前身份与配置账号一致，确认环境、数据中心、组织、权限、对象版本、筛选、模板和取数时点。把已核范围写作不含凭据和个人信息的 `--export-snapshot`。同批处理多个对象共用一份任务私有的 `--export-log`。两个参数放在子命令前。

```sh
python scripts/kingdee-platform.py --env dev --export-snapshot 组织甲-角色甲-v7 --export-log 任务目录/exports.sqlite metadata export 页面编码 --output 任务目录/原包.zip
```

首次在平台调用前登记请求，成功返回 `export-receipt`。同范围的后续命令校验首份文件和摘要，返回 `export-reused` 和原 `output`，即使另给新文件名也不复制。调用方必须使用返回路径。每项任务独用一个本地 SQLite 文件，清单只记请求摘要、文件路径和回执。任务结束仅清理本次临时清单，不删除交付和回滚原件。单次调用沿用原命令，无清单开销。

- 同请求在途、失败后未确认、文件缺失或内容不符均停止，先查原任务与落盘记录。确认未生效或确需重取，按授权另做一次原生动作，保留失败记录。不能用改名、换清单或编造快照跳过核查。
- 只需显式复核时，首次仅加 `--export-snapshot`，下次保持同一快照和参数，加 `--reuse-export 原回执摘要` 指向原文件。不与清单同传。回执绑定工程、站点、数据中心、配置账号、请求参数、快照和文件摘要，只检查本地一致性，不判断线上新鲜度。
- 支持带 `--output` 的元数据、单据、模板、集成和 API 导出、预览及下载。验证实际下载、指定重导、变更后必须取得新原件、冷启动计时及 `--expect-dts` 用原命令。未传快照和复用选项时行为不变。

若只需确认表单和包内实体的设计态，用 `metadata inspect 原包.zip --compare-design` 只读核对目标环境的 ID、版本和 XML。差异返回 1，见 `design_matches`。独立布局的共享实体显示 `null`，其定义需另核。此检查不覆盖语言、运行态或原生 ZIP 字节。

## 增强型 Token 测试应用

从目标工程运行。用 `--env dev` 或 `--env prod` 选择该工程的站点、数据中心和登录身份。下例以 `dev` 演示，切换环境时同时换用对应的应用编码和独立私有文件。只在获准创建测试应用时用 `ensure`。正在使用 ego-browser 时，可在子命令末尾加 `--task-space <任务空间编号>`，命令在该代理的任务空间另开临时页，结束时只关闭该页。

```sh
python3 scripts/kingdee-platform.py --env dev api-app preview ExampleTokenTest
python3 scripts/kingdee-platform.py --env dev api-app ensure ExampleTokenTest --name "增强型令牌测试" --output /path/to/private.json
python3 scripts/kingdee-platform.py --env dev api-app show ExampleTokenTest --output /path/to/private.json
```

- 先用当前登录人的用户内码读取用户详情，从页面和原生表单核对 `bos_user.username`、工号，再按编码精确匹配应用。代理人选择器会核对用户内码、工号、姓名及启用、审核状态。网页登录手机号或工号不能替代接口用户名。
- `preview` 在编码不存在时校验新增表单和策略，不保存应用或私有文件。`show` 要求已有应用通过回读。可选 `--output` 只读核对私有配置。`configMatch` 表示站点、数据中心、应用编码和用户名一致且有密钥，不代表密钥有效。
- `ensure` 仅在编码不存在时新增。代理用户限当前登录人，增强型 Token 开启，JWT 和“授权全部 API”关闭。新增时按上海时区将停止时间设为约 24 小时后，保存前后均核对 `stopTime`。已有记录会核对名称与设置，冲突时退出，复跑不会延长有效期或重置密钥。
- `expiryStatus` 只表示停止时间在未来（`future`）、已过（`expired`）或无法确认（`unknown`）。后两种情况下 `ensure` 退出非零。`show` 成功表示已完成回读，仍需查看该状态与独立认证结果。
- 新建时本地随机生成密钥，在保存应用前独占写入权限为 `0600` 的私有 JSON，路径须未占用。密钥不进入命令行或日志。保存响应异常时先按原编码回读，保留私有文件，不自动重放保存。切勿为了重试直接删除该文件。
- 浏览器临时页退出前，CLI 显式关闭用户详情、认证策略和应用表单，新建保存后先关闭再按编码回读。若关闭未确认，检查该应用的编辑占用及原保存结果，不要重复保存或接管其他人的会话。
- 第三方应用回读与认证分别验证。用 [内置客户端](../runtime/kingdee-openapi-client/references/auth.md#联机取令牌并验证)的 `auth-check --config <私有 JSON>` 核对认证。令牌签发不证明业务 API 已授权。

## OpenAPI 登记核对

```sh
python scripts/kingdee-platform.py api-inspect /v2/app/query --registration
python scripts/kingdee-platform.py --env prod api-inspect /v2/app/query --expect-handler query --expect-custom-sort example
```

按完整路由唯一读取。已有 `sys` 映射时沿用它，只有 `eip` 时使用 `eip`。配置无效或查询失败时核对当前项目映射，不跨库重试。基础输出 `http_method`（旧字段 `method_name`）是 GET、POST 等 HTTP 方法。`--registration` 或任一预期参数另查 `handler_method`（登记方法名）、`custom_sort_code`（自定义分类）和 `group_code`（分组）。命令只读。两个分类引用独立，即便编码同名也不能混用。目标版本缺少对应表列时，按实际登记元数据核实，不能把基础查询成功当成分类通过。

预期不符时命令输出回读并以非零退出。另核对发布状态、启用状态和变更涉及的入参/出参。登记、部署和实际调用分别验收。集成云 Web API 或微服务登记使用各自的命令和字段。

### 接口字段映射

复用已确认的目标环境元数据或匹配版本的本地包，记录实体、完整字段路径、分录归属和继承后的有效定义。仅有名称或局部 schema 时，缺失属性保持未知；不能由字段后缀推断基础资料、主键或数据类型。

按用户需求选择查询、创建、修改或状态操作。只需查询时不顺带生成提交、审核、反审核和删除接口。优先复用项目已有 DTO、Controller 和转换器；没有同类实现时只实现本次合同，不为一个实体生成通用基础框架。

先建立小型映射表：`接口字段/方向 → 实体.分录.字段 → 真实类型与引用目标 → 转换/校验 → 来源与未确认项`。请求和响应分别确定字段范围，隐藏字段、系统字段和全部元数据属性不自动获得对外读写资格。

| 字段类别 | 需要确认的合同 |
|---|---|
| 基础资料/组织/币种 | 输入使用本地主键、业务编码还是外部编码；引用目标及组织/租户范围；沿用项目已存在的解析方式，不统一强制某个 DTO 类 |
| 金额/小数 | 单位、精度、scale 和舍入要求；确认 precision 在该元数据中表示总位数还是整数位数，再生成边界校验；用高精度类型，不擅自取整 |
| 日期/时间 | 日期、年月或时间戳语义，格式、时区和空值策略；不能仅凭 Java 类型统一格式 |
| 枚举/布尔 | 保存值、显示值和接口值的显式映射；不把编码、名称及真假值互换 |
| 分录/嵌套对象 | 完整路径、行标识、顺序以及创建/更新/删除行语义；同名字段按所属实体区分 |

表单必录、默认值和接口必填分别判断：创建、部分更新和查询可能不同。明确缺省、显式 `null`、空字符串、零和 `false` 的含义，不用默认值覆盖调用方意图。

精度语义尚未确认时，只暂缓依赖它的数值边界校验或存储转换；继续已具备证据的只读响应映射和其他字段实现，不为未知属性阻断整个本地任务。

## 清单接口验证

仅当获准在目标环境临时登记、授予指定测试应用单项访问权并在验后恢复时，使用 `api-catalog verify`。已有登记和权限且只需调用时，直接用 [catalog-check](../runtime/kingdee-openapi-client/references/query-and-probe.md#联机验证和恢复)。这里使用开放服务云 API 管理的 `openapi_apilist`，集成云 `webapi import-dts` 处理另一类登记。

从工程根目录运行，脚本路径指向本 Skill。选择 `--env dev` 或 `--env prod`，用同一环境[现有增强型 Token 测试应用](#增强型-token-测试应用)的私有 JSON，另选一条独立核实的查询登记，替换示例名称和路径。复用当前代理控制的 ego-browser 任务空间时可加 `--task-space <任务空间编号>`。

```sh
python3 scripts/kingdee-platform.py --env dev api-catalog verify \
  --dts /path/to/queryOpenApi.dts --config /path/to/private.json \
  --name '示例地址查询' --expected-path /v2/base/example/regions
```

- `--dts` 指向用户提供的单一零代码 `queryOpenApi` 查询定义。命令从包内读取编码、内码、标题和实际路径，检查业务对象、查询操作、过滤及字段范围，按本次文件计算 SHA-256。Skill 不分发原包。
- `--config` 对应当前站点和数据中心内已启用、未过期的增强型测试应用。须关闭“授权全部 API”，已有授权清单为空或只含 `queryOpenApi`。命令不新建应用、不续期、不重置密钥。默认使用[内置客户端](../runtime/kingdee-openapi-client/guide.md)，也可用 `KINGDEE_OPENAPI_CLIENT_SKILL` 指定客户端根目录。
- `--db-route` 可指定项目中已配置的 `eip` 或 `sys` 库路由。默认先看项目是否配置 `eip`，未配置时使用 `sys`。按网关约定选择 `--token-header accesstoken`（默认）或 `--token-header access_token`。直连内网开发无需另配证书。设置 `KINGDEE_TLS_VERIFY=1` 或 `KINGDEE_CA_FILE` 可强制校验。`--insecure` 仅传给 OpenAPI 客户端，不改变原生表单的登录和证书设置。
- 原生操作按编码、内码和路径核对登记，缺失时用“忽略已有”模式导入。仅当测试应用缺少该接口的授权时新增这一项。授权表单可能返回空的分录内码，命令会从登记库核对分录内码、应用与分录的事务版本及修改人。
- 清单自查和按名称查询都要与独立登记比对路径、请求方式和版本原码、请求头及返回定义数量。逐项核对字段内容时另查登记明细。`--expected-path` 只用于比对返回的登记，命令不给被查接口授权，也不向其发送业务请求。

| 输出步骤 | 核对内容 |
| --- | --- |
| `api-catalog-preflight` | `registered`、`authorized` 记录原有登记和授权，`sha256` 标识输入包 |
| `api-catalog-action` | 按 `action` 核对实际发生的导入、授权、撤权、停用和删除，并查 `passed`。导入另查任务结果中的 `imported`、`failed`、`ignored`，忽略已有记录不代表本次新增 |
| `api-catalog-check` | `target=self` 和 `target=reference` 都须 `passed=true`。分别检查 `catalog` 中的匹配计数及分页范围 |
| `api-catalog-cleanup` | `created` 和 `granted` 表示本次确认新增的登记和授权。将最终 `registered`、`authorized` 与初始值对照，确认 `restored=true`。无法回读时两个状态均为 `null` |

即使清单查询失败，命令也会尝试撤回本次新增授权，并在确认归属和引用后清理本次新增的临时登记。遇到并发变更、响应丢失或恢复未确认，先核对原生任务、登记内码和应用授权，再决定如何恢复。缺少清理结果、`restored=false` 或状态未知时，不能假定已恢复。可参照[原生登记与单项授权步骤](../runtime/kingdee-openapi-client/references/query-and-probe.md#核实登记和单项授权)逐项核对。

## 整应用取包

向导按本次需求选择应用、分组、菜单、页面、规则等，先核实际勾选与目标差异。主包已有的定义直接解包核对。独立资源只补缺口，不自动扩至调度、生产绑定或启停。交付方指定逐页包或目标只收页面 ZIP 时按其入口取件。

应用向导在本任务独占的页面中操作。核对应用、范围、版本及描述，在最后一步用下列函数。它通过原生上一步和下一步提交编辑值并核对回显，向平台发一次制作请求，用 `page.fetch` 读取唯一同站原包。不要再点完成、打开链接或另等浏览器下载。`controlsPath` 填本目录下 [pc-controls.mjs](../scripts/pc-controls.mjs) 的绝对路径。

```js
const {exportApplicationPackage} = await import(controlsPath)
const receipt = await exportApplicationPackage(page, absoluteNewZip)
```

返回字节数只证明收到了 ZIP 文件头。核对 CRC、内层清单、标识与版本。未取得唯一回执或遇到超时，按版本查原任务和文件，勿重发。确认结果后关闭本任务向导页。验收分开记录制作、取件和残留。测试助手用已有原件离线回放。

## 只读查询

在目标工程把 `scripts/kingdee_dev` 放入 Python 搜索路径，复用现有连接。先核实体和路由。下例查元库，已核业务库用 `db.cursor(db.route_database(路由标识))`，不拼库名。

```python
import environment, database as db
environment.select("dev")
with db.cursor() as q:
    q.execute("SELECT fnumber, fversion FROM t_meta_formdesign WHERE fnumber=ANY(%s)", (forms,))
    rows = q.fetchall()
```

只返回授权范围的必要列和差异，结果为字典行。多入口共用一次取数，字段映射先核实，设计与运行分开比。按实际环境选配置，不能以一端连接名推定对端。

## 元数据

用 `metadata review-formulas 候选.zip --template 标准模板.zip --review-layout` 查看四种视图的字段归属、列表方案、快搜、数量范围与汇总配置。实际列头、查询命中和录入按现场验收。设计重导成功但页面空白时，逐个查脚本调用的实体、字段、运行操作、物理表和有效授权。

```sh
python scripts/kingdee-platform.py --env dev metadata export 页面编码 --output 开发原包.zip
python scripts/kingdee-platform.py --env dev metadata review-formulas 开发候选.zip --template 同版模板.zip
python scripts/kingdee-platform.py --env dev metadata inspect 开发候选.zip
python scripts/kingdee-platform.py --env dev metadata session 开发候选.zip
python scripts/kingdee-platform.py --env dev metadata import 开发候选.zip
python scripts/kingdee-platform.py --env dev metadata export 页面编码 --output 开发回导后.zip

python scripts/kingdee-platform.py --env prod metadata export 页面编码 --output 生产原包.zip
python scripts/kingdee-platform.py --env prod metadata inspect 生产候选.zip --release-report 预检.json
python scripts/kingdee-platform.py --env prod metadata session 生产候选.zip
python scripts/kingdee-platform.py --env prod metadata import 生产候选.zip --release-report 预检.json
python scripts/kingdee-platform.py --env prod metadata export 页面编码 --output 生产回导后.zip
```

生产示例使用可选的 `--release-report`。传入本次验收的 `--workflow release` 输出文件，CLI 和浏览器传输均在上传前核对通过状态、环境、拟导入对象和原始 ZIP 摘要。仅支持每包一个主对象、实际命中项目类的批次。它只核对已有证据，不查询部署版本或授予写入权限。省略时沿用原检查，仍需独立核实挂载与部署。

离线 `review-formulas` 接受多个候选，按需重复 `--template`。退出 2 时逐包核[表达式、编号与权限项](../runtime/kingdee-metadata-change/references/native-design.md)。导入两种传输在上传前复查同一包，无法解析或函数注册未确认时停止。遇扩展函数，两步使用同一份 `--function-registry`。多语言与提前取号校验仅提示复核，确认目标语言和生成时点后再继续。

使用原生普通页面 ZIP。单独导出的 PC 布局包可以导入，CLI 在目标环境核对其表单、应用、分组和共享实体，并在导入后核对布局变更与共享实体原设计。基础表单和 PC 布局分别导入。缺少基础对象时先补基础依赖。已有对象按 [review-group](../runtime/kingdee-metadata-change/references/field-change-rules.md#实体与派生布局成组预检)检查新父配旧布局、旧父配新布局及最终组合。两种顺序均受阻时先处理依赖。

`export`、`session` 和 `import` 默认通过当前工程的登录配置及已验证会话使用纯 CLI。导出按编码定位页面，下载开发者平台原生 ZIP，核对应用、分组和页面身份后保存。PC 布局导出保留平台原生的单表单结构。`session` 用于按需核对导入入口。只有确认纯 CLI 未覆盖所需动作或环境时，才使用下面的浏览器兜底。

支持普通页面 ZIP 中的 `.dym` 和 `.dymx`，同一批次须属于同一应用和功能分组。保留对应环境的原包，在副本上修改并更新审计属性，先 `inspect` 再 `import`。`session` 只打开目标应用的导入窗口以核对入口，不上传文件。导入等待平台文件结果汇总，再分别按 ID、各自版本和 XML 核对设计态表单、实体。要比对平台产物时，用 `metadata export --output` 保存新包并核对成员差异；仅验证可导出时可用 `--discard`。要求验证业务页面时再从实际入口操作。需要回退时导入留存原包，按同样方法回读。

导入和核验脚本共用本次实际文件路径及 SHA-256，按设计单元 ID 和版本配对，避免从其他目录按同名取包。失败、超时或结果不明时先查平台记录，逐单元回读设计版本和 XML，再核实受影响的运行挂载、入口及物理列。部分单元可能已写入，按实际差异续办，勿整批盲重传或重跑 DDL。

导入只接受一条 `import-completed` 汇总，成功文件数须等于 ZIP 主文件数，失败数须为 0。未确认时退出 1，先核对本次平台导入记录。原库已有相同定义也不能证明本次导入成功。

`database-verification` 中，`runtime_form`、`runtime_entity` 为 `null` 表示已读到目标编码唯一且有内容的运行主记录，候选是否生效仍待核。为 `false` 表示主记录缺失、重复或内容为空。普通页面 ZIP 提供设计定义，当前命令无法据此自动确认运行态生效。

| 汇总状态 | 含义与处理 |
| --- | --- |
| `needs_runtime_check` | 所有页面的设计态均匹配，运行主记录齐全。按授权从目标环境实际入口核验本次变更的字段、控件或操作，并与 CLI 回读结果分别记录。 |
| `readback_mismatch` | 设计态不匹配、运行主记录不满足条件、缺少页面回读或出现未知状态。按 `pages` 中的状态和为 `false` 的项定位，再核对平台导入记录。 |

`needs_runtime_check` 输出 `passed: true` 并退出 0，表示导入和设计态回读通过。`readback_mismatch` 输出 `passed: false` 并退出 1。收到非零退出码时先核对原导入记录及目标状态，再决定是否重传。

### 浏览器兜底

普通元数据传输默认走纯 CLI，修改 XML 和样式对照均在本地进行。当前任务已在浏览器登录时，给 `export`、`session` 或 `import` 追加 `--task-space 1`，把 1 换成本任务的实际编号。命令自动选择浏览器传输，核对站点、数据中心和已知用户，结束只关临时页。指定空间不可用或未登录时停止，不挤下其他设备，不重复提交。

同一任务多次调用时，可按环境仅在子进程设置 `KINGDEE_DEV_TASK_SPACE` 或 `KINGDEE_PROD_TASK_SPACE`，从支持任务空间的命令复用。显式空间参数优先。任务交接时由当时控制空间的一方操作。`--transport cli` 不能和 `--task-space` 同传。

`kingdee-menu.py` 的浏览器动作也支持 `--task-space`。预填和打开菜单会保留目标页，完成验收后由本次任务统一收尾。省略空间参数时沿用原调用方式。

```sh
python scripts/kingdee-platform.py --env dev metadata export 页面编码 --output 开发原包.zip --transport browser
python scripts/kingdee-platform.py --env dev metadata import 开发候选.zip --transport browser
```

用户指定已有实例时仅复用该实例和已验证的登录态，不另开浏览器或重新登录。直达开发者平台 `/ierp/?formId=pc_devportal_main`。按应用编码、功能分组及表单标识定位，应用管理页为 `bos_devportal_bizapplist`，页面列表为 `bos_devportal_bizpagelist`，导入窗口为 `bos_devp_importpage`。使用 DOM 精确匹配目标控件。欢迎弹窗出现时点击「以后再说」，确认关闭后再操作。未知弹窗先读标题和按钮，按当前动作的授权处理。需要验收设计器时，从开发者平台打开目标页面的设计器。结束后关闭本次临时页面，保留用户已有页面。

认证或权限拒绝、ZIP 校验失败时先处理原因。提交后超时或结果未确认时，先回读本次导入结果和目标设计态，确认未生效后才重试。

## 单据导入与回读

```sh
python scripts/kingdee-platform.py --env dev bill session 目标表单编码
python scripts/kingdee-platform.py --env dev bill check 目标表单编码 单据编号 --expect absent
python scripts/kingdee-platform.py --env dev bill import 目标表单编码 数据.xlsx --template 导入模板编码 --expect-count 1 --expect-sha256 工作簿摘要
python scripts/kingdee-platform.py --env dev bill check 目标表单编码 单据编号 --expect present
python scripts/kingdee-platform.py --env dev bill export 目标表单编码 单据编号 --template 导出模板编码 --output 导出.xlsx
python scripts/kingdee-platform.py --env dev bill preview 目标表单编码 单据编号 --template 打印模板编码 --output 预览.pdf
```

`session`、`import`、`export`、`preview` 默认走原生会话。用 `--transport browser` 调用原浏览器传输，或用 `--task-space` 显式复用空间。显式 `--transport cli` 时去掉任务空间参数。旧脚本路径可继续使用。

`new` 添加新数据，`override` 更新已有数据，`overridenew` 更新已有并添加新数据。技术表头和起始行默认是 3 与 5，可传 `--header-row` 和 `--data-row`。当前回读契约要求每张单据在 XLSX 中只出现一行。传入的 `--template` 必须已启用、属于目标表单且覆盖技术列。`--key-field number` 或 `billno` 须与实际编码字段一致。

提交前核对工作簿摘要、编码个数、目标内码和记录变化。保存后核对原生导入汇总及 `bill-readback.passed=true`，并回读单据编码、记录数、可知名称和已有记录内码。覆盖中断时先核对本次原生回执与实际记录。定位记录使用正式编号或内码。

导出按唯一启用的模板匹配一张持久单据。打印预览核对详情单号和打印模板，省略 `--template` 时沿用平台当前模板。下载限定原生文件入口并检查格式和内容。`--output` 指定新文件，省略时验证后返回结果。

## 模板

```sh
python scripts/kingdee-platform.py template list import --form 目标单据编码
python scripts/kingdee-platform.py template show entry 单据体模板编码
python scripts/kingdee-platform.py template show print 打印模板编码
python scripts/kingdee-platform.py template configure 模板配置.json
python scripts/kingdee-platform.py template configure 模板配置.json --update
python scripts/kingdee-platform.py template download import 导入模板编码 --output 新模板.xlsx
python scripts/kingdee-platform.py template copy-print 原模板编码 新模板编码 新模板名称
python scripts/kingdee-platform.py template export-print 打印模板编码 --output 打印模板.zip
```

创建导入模板的示例配置如下。把 `kind` 改为 `export` 可以创建导出模板。单据体导入模板使用 `entry`，并通过 `entries` 传入目标业务对象中实际存在的单据体标识。

```json
{
  "kind": "import",
  "code": "ACCEPT-BID-IMPORT",
  "name": "营销标段状态导入模板",
  "bill": "目标单据编码",
  "options": {
    "applyscope": "0",
    "enablesetnull": true,
    "hidefieldrow": false
  },
  "fields": {
    "number": {"isimport": true, "ismustinput": true},
    "name": {"isimport": true, "ismustinput": true},
    "example_remark": {"isimport": true, "colwidth": 26, "entitydescription": "验收备注"}
  }
}
```

模板通过平台保存和重新加载，并从数据库复核保存结果。更新时按类型、编码和业务对象定位同一内码。只改模板抬头时可省略 `fields`。

| 配置 | 用法 |
| --- | --- |
| `options.applyscope` 和 `users` | 适用范围 `"0"` 为全局共用，`"1"` 为指定使用人。指定时传平台使用人编码数组 |
| `plugins` | 原生插件配置对象数组。可从同类模板的 `template show` 结果读取已核实的插件配置 |
| `attachment_panels` | 按原生附件面板标识传 `att_isinput`、`att_isimport`、`att_colwidth`、`att_description` |
| `sample_xlsx` | 导入或单据体导入模板的示例文件，路径相对于 JSON 所在目录。已有示例文件时须先移除 |
| `fields.<字段>.exportformat` 和 `exportformatname` | 分别为原生格式编码和原生格式名称，如 `dateformat6` 和 `YYYY-MM-dd HH:mm:ss` |

## 取样与日志

```sh
python scripts/kingdee-platform.py resource conversion-rule --where fsourceentitynumber=源实体编码 --limit 3
python scripts/kingdee-platform.py resource service-flow --check-platform --limit 1
python scripts/kingdee-platform.py conversion-check 规则内码 --mapping 源字段=目标字段
python scripts/kingdee-platform.py service-flow-check 流程编码
python scripts/kingdee-platform.py resource schedule-run --limit 5
python scripts/kingdee-platform.py query-template 导入模板编码
python scripts/kingdee-platform.py workflow-check 流程模型编码
python scripts/kingdee-platform.py schedule-detect 计划编码
python scripts/kingdee-platform.py logs query 0123456789abcdef --scope 本次范围 --approval-ref 授权依据 --start 2026-11-29T23:44:00+08:00 --end 2026-11-29T23:46:00+08:00
python scripts/kingdee-platform.py logs watch 0123456789abcdef --scope 本次范围 --approval-ref 授权依据 --duration 30
```

`resource` 读取验收样本及运行记录。`logs query/watch` 使用 Monitor，两个环境都须传入 `--scope` 和 `--approval-ref`。服务器直连见[容器日志](../runtime/kingdee-observability/references/server-container-logs.md)。

`query-template` 调用平台原生 KSQL 查询分析器，以模板编码查一条系统库记录。

`workflow-check` 加载指定流程设计，并回读关联的发布定义。`schedule-detect` 执行原生试运行检测，等待同一计划和作业创建新的调度运行记录，只在结果为 `COMPLETED` 时返回成功。

`conversion-check` 读取当前转换规则定义并核对指定字段映射。`service-flow-check` 是 `service-flow show` 的兼容入口，沿用 30 秒的默认超时。两端均可加 `--isolated-browser`，只读核对流程的发布状态、启动方式、参数和资源引用。

## 数据集成和值转换

先确认平台已有的数据源、连接和对象。当前账套数据源 `示例系统编码`、`dqzt` 已核对。通过 `integration-object show-entity` 回读业务对象。DEV 和生产均可用 `show-table` 按数据源编码、物理表名和路由查 TABLE 类型的对象。实体指向同名表也不能代替表对象。属性断言按实际字段名区分大小写。结果列出主键。自定义表对象（Z）须有全名、字段和主键才能通过配置检查。仍须单独核对实际表结构及写入结果。如需为已授权的验收场景同步实体，使用 `integration-object ensure-entity`，随后复查属性。

```sh
python scripts/kingdee-platform.py --env prod integration-object show-table TK_EXAMPLE@SECD --system 数据源编码 --expect-property FID
python scripts/kingdee-platform.py integration-object show-entity isc_unittest_demo_base --system 示例系统编码
python scripts/kingdee-platform.py value-rule show 值转换规则编码
python scripts/kingdee-platform.py value-rule test 值转换规则编码 --input '01' --expect '甲'
python scripts/kingdee-platform.py value-rule usages 值转换规则编码 --kind plan
python scripts/kingdee-platform.py data-integration wizard-check --source-system 示例系统编码 --source-entity isc_unittest_demo_base --target-system 示例系统编码 --target-entity isc_unittest_demo_bill
python scripts/kingdee-platform.py data-integration wizard-create 新方案编码 方案.json
python scripts/kingdee-platform.py --env prod data-integration show 方案编码
python scripts/kingdee-platform.py --env prod data-integration export 方案编码 --output 生产方案.dts
python scripts/kingdee-platform.py integration-object sync-entity 实体编码 --system 连接编码 --expect-property 属性名
python scripts/kingdee-platform.py data-integration import-dts 方案编码 文件.dts --parse-only
python scripts/kingdee-platform.py data-integration import-results 方案编码 --task 任务单号
python scripts/kingdee-platform.py data-integration show 新方案编码
python scripts/kingdee-platform.py data-integration trigger-create-manual 新启动编码 '验收启动方案' --plan 新方案编码
python scripts/kingdee-platform.py data-integration trigger-enable 新启动编码
python scripts/kingdee-platform.py data-integration trigger-run 新启动编码 --expect-count 1
python scripts/kingdee-platform.py data-integration trigger-disable 新启动编码
```

规则支持脚本、SQL、常量、组合、Java 或微服务、人工映射及候选键配置。按规则选择 `create-*` 子命令，并用 `test --expect` 核对实际转换值。配置文件用 UTF-8。

定时使用 `trigger-create-auto`，`--start` 和 `--end` 均用带时区的 ISO 8601，数字频率表示每小时次数，`--interval 0` 配合 `--cron`。事件使用 `trigger-create-event`，每个实际登记的操作编码各传一次 `--event`。定时或事件触发后用 `trigger-wait` 和 `trigger-executions` 回读，按需用 `--scheduler` 核对任务注册及作业状态。用 `trigger-batches`、`execution-attachments`、`execution-relations` 和 `execution-oid-mapping` 核对分批、附件、关联单据和 ID 映射。验收同时回读目标数据，隔离启动方案测试后停用。

## 服务编排和调试

```sh
python scripts/kingdee-platform.py service-flow show 流程编码
python scripts/kingdee-platform.py --env prod service-flow show 流程编码 --db-only
python scripts/kingdee-platform.py --env dev service-flow show 流程编码 --isolated-browser
python scripts/kingdee-platform.py --env prod service-flow show 流程编码 --isolated-browser
python scripts/kingdee-platform.py service-flow resources 流程编码
python scripts/kingdee-platform.py --env prod service-flow export 流程编码 --output 生产原包.dts
python scripts/kingdee-platform.py --env prod service-flow export 流程编码 --expect-dts 已核实的生产原包.dts --output 生产回读.dts
python scripts/kingdee-platform.py --env dev service-flow import-dts 流程编码 候选.dts --parse-only
python scripts/kingdee-platform.py --env dev service-flow import-dts 流程编码 候选.dts --replace
python scripts/kingdee-platform.py --env dev service-flow import-results 流程编码 --task 导入批号
python scripts/kingdee-platform.py --env prod service-flow import-dts 流程编码 候选.dts --parse-only
python scripts/kingdee-platform.py --env prod service-flow import-dts 流程编码 候选.dts --replace
python scripts/kingdee-platform.py --env prod service-flow import-results 流程编码 --task 导入批号
python scripts/kingdee-platform.py service-flow copy 源流程编码 --target 新流程编码 --name '隔离流程'
python scripts/kingdee-platform.py service-flow resource-add 新流程编码 --resources 资源.json
python scripts/kingdee-platform.py service-flow update 新流程编码 --properties 属性.json
python scripts/kingdee-platform.py service-flow instances 指定流程编码
python scripts/kingdee-platform.py --env prod service-flow instances 指定流程编码 --db-only
python scripts/kingdee-platform.py --env prod service-flow wait 指定流程编码 --instance 实例内码 --expect-event
python scripts/kingdee-platform.py service-flow wait 指定流程编码 --instance 已有实例内码 --expect-values 预期变量.json
python scripts/kingdee-platform.py integration-tool convert-code --from curl --to isc --input 请求.curl --output 转换.isc
```

`show` 默认使用 ego-browser。任务空间的默认标签若被扩展接管，在同一空间用 `task.newPage()` 取得空白页，保留原页和登录身份。macOS 受限进程无法启动桌面 Chrome 时停止该启动路径，不能自行改用其他身份或取消隔离。需要隔离只读详情时，加 `--isolated-browser`。按 `--env` 选择站点、数据中心和账号。DEV 使用 `KINGDEE_DEV_USERNAME` 和 `KINGDEE_DEV_PASSWORD`，生产使用 `KINGDEE_PROD_USERNAME` 和 `KINGDEE_PROD_PASSWORD`。临时登录必须与该账号已绑定的身份一致，不允许接管其他设备。退出时清理临时 Chromium 和专用会话文件。核对 `service-flow-loaded` 中的流程编码、`numberMatch=true`、正数 `items` 和最终的 `service-flow-readback`。此选项不执行流程。

隔离模式需要 Node.js、Playwright 和无头 Chromium。先在执行脚本的目录检查 `node -p "require.resolve('playwright')"`。缺包时按工程的依赖管理方式安装 Playwright，缺浏览器时运行 `npx playwright install chromium --only-shell`。浏览器启动失败时不会切换到用户的浏览器。

原生复制生成独立停用草稿。资源追加、在指定别名前插入、替换，以及按别名单条或批量删除均已实测。使用 `resources` 按顺序回读引用。对于准备发布的隔离流程，先核对图、入参和资源。已发布且启用的人工流程可用 `run --input` 传 JSON 标量或数组。原生表达式使用 `--expressions`，同一个变量只用其中一种。用 `--expect-values` 校验实际实例快照。已有实例选 `wait`。

事件验收先记录现有实例，再从业务页面操作。用 `instances --db-only` 只读最近实例的启动方式、发布版本、时间和状态，用 `wait --instance <实例内码> --expect-event` 核对本次实例属于 EVENT 发布版本且状态为 Complete。两条命令均不启动流程。还需按业务键核实目标数据和修改时间。

DEV 和生产均支持服务流程原生 DTS 的命令行导出、解析、导入和任务回读。生产必须显式指定 `--env prod`。原生入口是“服务流程列表 → 导出流程右侧下拉 → 导入流程”。生产站点缺少 `meta.auth.accountId` 时，可在本次命令的进程环境中传入已核实的 `KINGDEE_PROD_ACCOUNT_ID`。两者同时配置时必须一致。

`--parse-only` 会上传并创建解析批次。正式导入会重新解析，覆盖已有流程须指定 `--replace`。超时先用原批号查询 `import-results`，核对任务和主资源的状态。导入、发布、执行及业务验证分别记录。

先按目标环境配置 `KINGDEE_DEV_USERNAME` 或 `KINGDEE_PROD_USERNAME`，命令核对并优先复用同站点、数据中心和账号的已有 CLI 会话。没有可用会话时，从对应的 `KINGDEE_DEV_PASSWORD` 或 `KINGDEE_PROD_PASSWORD` 读取平台密码。图形验证码沿用 Monitor OCR，可用 `KINGDEE_CAPTCHA_PYTHON` 指定解释器。已有设备会话被服务端提示冲突时，只有明确获准才为当次命令设置对应的 `KINGDEE_DEV_ALLOW_SESSION_TAKEOVER=1` 或 `KINGDEE_PROD_ALLOW_SESSION_TAKEOVER=1`。会话材料放在 Git 忽略的私有目录。导出核对平台中的指定编码、内码和配置数据库中的设计态，再保留原包。若数据库与在线设计态不一致，可通过 `--expect-dts` 指定已核实的同环境原包。命令逐项比对主资源和全部引用，主流程的版本与修改时间除外。输出 `database_design_match` 和 `expected_dts_match` 记录两项校验，数据库不一致仍须排查。覆盖时先留存目标环境原包。导入确认核对唯一主流程和关联引用，平台按关联规则新增缺少的引用并保留已有配置。成功后回读设计定义，发布另走 `release`。

代码转换支持 Curl 与集成云脚本互转，`--prepare-test` 会打开原生脚本执行页并检查带入的脚本。

### 映射与分支

查同步先区分源端写库、事件发出与订阅命中。按同一业务键和方向追到原实例，核实实际分支和最终状态，再逐字段回读两端库值。连接成功、创建实例、执行到写入节点都不足以证明同步完成。

同一流程兼有写入和删除时，核对转移线能否分别进入写入、删除或跳过分支。区分进入节点、收到的主键和实际影响行数。事件驱动的删除要同时确认删除事件、源端确已删除和目标键属于本次对象。查询异常或映射不清时停止删除。

## 集成云 API 登记

```sh
python scripts/kingdee-platform.py webapi create-native 新登记编码 webapi.json
python scripts/kingdee-platform.py webapi show 新登记编码
python scripts/kingdee-platform.py webapi export 新登记编码 --output 原登记.dts
python scripts/kingdee-platform.py webapi import-dts 新登记编码 修改后.dts --parse-only
python scripts/kingdee-platform.py webapi import-dts 新登记编码 修改后.dts --replace
python scripts/kingdee-platform.py webapi import-results 新登记编码 --task 任务单号
python scripts/kingdee-platform.py webapi history 新登记编码
python scripts/kingdee-platform.py webapi history-compare 新登记编码 1 2
```

`--parse-only` 用于检查文件和资源识别结果。需要覆盖同编码登记时，先留存原生 DTS，再用 `--replace`，检查终态并重导出核对。WebAPI 还支持停用登记的修改、复制、批量分类、历史还原、ZIP 导出、cURL 和 Swagger 导入。导入多操作 Swagger 时显式选路径和方法。POST 登记按原生要求填写常量 Content-Type。

自定义 API、苍穹微服务、外部系统 API、服务流程转 API 分别使用 `custom-api`、`mservice-api`、`external-api`、`flow-api`。原生登记保存后用 `show --platform` 回读配置。使用 `document` 导出文档，使用 `export` 导出 DTS。

## 查询菜单

中文菜单名已知、表单标识未知时，`python scripts/kingdee-menu.py --env dev --lookup "完整菜单名"` 按运行态中文名精确匹配。返回挂载应用、父路径、菜单内码和表单标识。可加 `--app` 或 `--parent` 消歧，根路径传空串。加 `--open --task-space 空间编号` 才从首页按路径打开并保留页面。无匹配、多匹配、路径断裂或应用不可见均不点开。不与挂载、删除、刷新合用。无同名运行菜单且未限父路径时，若有同名表单，另列最多 20 个真实菜单名（`formMenus`）。核对应用和表单后按实际菜单名重新定位。提示项不进入匹配结果，也不自动打开。运行态菜单缺失不能推断实体不存在，菜单可见也不能推断有业务操作权限。

```sh
python scripts/kingdee-menu.py 表单标识
python scripts/kingdee-menu.py --env prod 表单标识 --app 应用编码 --parent 父菜单路径 --name 菜单名称 --open
python scripts/kingdee-platform.py integration-menu --group 服务编排 --form isc_service_flow
```

普通应用查询返回设计态与运行态菜单。按 `path`、打开类型及已发布表单定位入口。集成管理可加 `--check-platform` 验证对应原生入口能加载，共用表单时用 `--menu-path` 选择完整路径。UI 用例从对应端打开页面后核对目标控件。`--open` 会保留页面供继续验收。菜单配置变更、缓存刷新和在线录入按授权单独执行。命令加载的原生路由、实际首页菜单与目标角色页面分别核验。增删挂载用[原生菜单命令](native-portal.md#菜单)。
