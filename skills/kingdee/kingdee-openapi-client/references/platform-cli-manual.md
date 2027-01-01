# OpenAPI 登记与清单验证

示例列出平台 CLI 的参数。仅在项目已配置该工具时，按授权从业务工程传入相应参数。业务文件路径相对命令的工作目录。

## 增强型 Token 测试应用

从目标工程运行。用 `--env dev` 或 `--env prod` 选择该工程的站点、数据中心和登录身份。下例以 `dev` 演示，切换环境时同时换用对应的应用编码和独立私有文件。只在获准创建测试应用时用 `ensure`。正在使用 ego-browser 时，可在子命令末尾加 `--task-space <任务空间编号>`，命令在该代理的任务空间另开临时页，结束时只关闭该页。

```text
--env dev api-app preview ExampleTokenTest
--env dev api-app ensure ExampleTokenTest --name "增强型令牌测试" --output /path/to/private.json
--env dev api-app show ExampleTokenTest --output /path/to/private.json
```

- 先用当前登录人的用户内码读取用户详情，从页面和原生表单核对 `bos_user.username`、工号，再按编码精确匹配应用。代理人选择器会核对用户内码、工号、姓名及启用、审核状态。网页登录手机号或工号不能替代接口用户名。
- `preview` 在编码不存在时校验新增表单和策略，不保存应用或私有文件。`show` 要求已有应用通过回读。可选 `--output` 只读核对私有配置。`configMatch` 表示站点、数据中心、应用编码和用户名一致且有密钥，不代表密钥有效。
- `ensure` 仅在编码不存在时新增。代理用户限当前登录人，增强型 Token 开启，JWT 和“授权全部 API”关闭。新增时按上海时区将停止时间设为约 24 小时后，保存前后均核对 `stopTime`。已有记录会核对名称与设置，冲突时退出，复跑不会延长有效期或重置密钥。
- `expiryStatus` 只表示停止时间在未来（`future`）、已过（`expired`）或无法确认（`unknown`）。后两种情况下 `ensure` 退出非零。`show` 成功表示已完成回读，仍需查看该状态与独立认证结果。
- 新建时本地随机生成密钥，在保存应用前独占写入权限为 `0600` 的私有 JSON，路径须未占用。密钥不进入命令行或日志。保存响应异常时先按原编码回读，保留私有文件，不自动重放保存。切勿为了重试直接删除该文件。
- 浏览器临时页退出前，CLI 显式关闭用户详情、认证策略和应用表单，新建保存后先关闭再按编码回读。若关闭未确认，检查该应用的编辑占用及原保存结果，不要重复保存或接管其他人的会话。

第三方应用回读和认证分别验证。用[客户端认证](auth.md#联机取令牌并验证)检查令牌。令牌签发不证明业务 API 已授权。

## OpenAPI 登记核对

```text
api-inspect /v2/app/query --registration
--env prod api-inspect /v2/app/query --expect-handler query --expect-custom-sort example
```

按完整路由唯一读取。已有 `sys` 映射时沿用它，只有 `eip` 时使用 `eip`。配置无效或查询失败时核对当前项目映射，不跨库重试。基础输出 `http_method`（旧字段 `method_name`）是 GET、POST 等 HTTP 方法。`--registration` 或任一预期参数另查 `handler_method`（登记方法名）、`custom_sort_code`（自定义分类）和 `group_code`（分组）。命令只读。两个分类引用独立，即便编码同名也不能混用。目标版本缺少对应表列时，按实际登记元数据核实，不能把基础查询成功当成分类通过。

预期不符时命令输出回读并以非零退出。另核对发布状态、启用状态和变更涉及的入参/出参。登记、部署和实际调用分别验收。集成云 Web API 或微服务登记使用各自的命令和字段。

## 清单接口验证

仅在已获准临时登记、单项授权和验后恢复时使用。已有登记和权限且只需调用时，直接用 [catalog-check](query-and-probe.md#联机验证和恢复)。选择 `--env dev` 或 `--env prod`，用同一环境[现有增强型 Token 测试应用](#增强型-token-测试应用)的私有 JSON，另选一条独立核实的查询登记，替换示例名称和路径。复用当前代理控制的 ego-browser 任务空间时可加 `--task-space <任务空间编号>`。

```text
--env dev api-catalog verify \
  --dts /path/to/queryOpenApi.dts --config /path/to/private.json \
  --name '示例地址查询' --expected-path /v2/base/example/regions
```

- `--dts` 指向用户提供的单一零代码 `queryOpenApi` 查询定义。命令从包内读取编码、内码、标题和实际路径，检查业务对象、查询操作、过滤及字段范围，按本次文件计算 SHA-256。Skill 不分发原包。
- `--config` 对应当前站点和数据中心内已启用、未过期的增强型测试应用。须关闭“授权全部 API”，已有授权清单为空或只含 `queryOpenApi`。命令不新建应用、不续期、不重置密钥。需要显式选择客户端时，用 `KINGDEE_OPENAPI_CLIENT_SKILL` 指定当前客户端的根目录。
- `--db-route` 可指定项目中已配置的 `eip` 或 `sys` 库路由。默认先看项目是否配置 `eip`，未配置时使用 `sys`。按网关约定选择 `--token-header accesstoken`（默认）或 `--token-header access_token`。直连内网开发无需另配证书。设置 `KINGDEE_TLS_VERIFY=1` 或 `KINGDEE_CA_FILE` 可强制校验。`--insecure` 仅传给 OpenAPI 客户端，不改变原生表单的登录和证书设置。
- 原生操作按编码、内码和路径核对登记，缺失时用“忽略已有”模式导入。仅当测试应用缺少该接口的授权时新增这一项。授权表单可能返回空的分录内码，命令会从登记库核对分录内码、应用与分录的事务版本及修改人。
- 清单自查和按名称查询都要与独立登记比对路径、请求方式和版本原码、请求头及返回定义数量。逐项核对字段内容时另查登记明细。`--expected-path` 只用于比对返回的登记，命令不给被查接口授权，也不向其发送业务请求。

| 输出步骤 | 核对内容 |
| --- | --- |
| `api-catalog-preflight` | `registered`、`authorized` 记录原有登记和授权，`sha256` 标识输入包 |
| `api-catalog-action` | 按 `action` 核对实际发生的导入、授权、撤权、停用和删除，并查 `passed`。导入另查任务结果中的 `imported`、`failed`、`ignored`，忽略已有记录不代表本次新增 |
| `api-catalog-check` | `target=self` 和 `target=reference` 都须 `passed=true`。分别检查 `catalog` 中的匹配计数及分页范围 |
| `api-catalog-cleanup` | `created` 和 `granted` 表示本次确认新增的登记和授权。将最终 `registered`、`authorized` 与初始值对照，确认 `restored=true`。无法回读时两个状态均为 `null` |

即使清单查询失败，命令也会尝试撤回本次新增授权，并在确认归属和引用后清理本次新增的临时登记。遇到并发变更、响应丢失或恢复未确认，先核对原生任务、登记内码和应用授权，再决定如何恢复。缺少清理结果、`restored=false` 或状态未知时，不能假定已恢复。可参照[原生登记与单项授权步骤](query-and-probe.md#核实登记和单项授权)逐项核对。
