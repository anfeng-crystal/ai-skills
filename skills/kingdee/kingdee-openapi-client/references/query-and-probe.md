# 接口清单查询与参数探测

## 选择已登记的清单入口

先在目标环境的 API 文档、导出定义或管理登记中核对完整路由、HTTP 方法、启用状态、应用权限与过滤参数。下列名称用于定位已部署的接口，不据此拼接地址。登记核对和携令牌实际调用分别验收。

### 按路径或分类查询

以下是某部署已验证的 GET 查询。参数放入查询字符串，交给 HTTP 客户端编码。按该部署的应用认证约定发送令牌。

| 任务 | 已验证入口 | 核对点 |
|---|---|---|
| 查一个已知路由 | `queryByUrl` | `urlformat` 使用目标接口登记的完整路径。核对返回的 `number`、`urlformat` 与方法原码。可读取响应实际包含的明细定义 |
| 在指定分类内找候选 | `queryByCustomsort` | 必填 `customsort_number` 为自定义分类编码，另可按 `enable` 和 `version` 等值过滤。分组编码不能代替分类编码。分类结果可能不带接口明细 |

两种查询均传 `pageNo`、`pageSize`。已验证的分页从 1 开始，固定筛选及页大小，核对 `data.totalCount`、每页 `rows` 和跨页唯一性。只读到部分页面时保留未完成状态。检查器可先按编码与路径匹配。若响应只含 `httpmethod` 原码，核对登记字典，不能据此填造 `httpmethod_title` 或 `version_title`。要求按缺失的标题筛选时，候选仍未确认。

## 联机核验一页业务数据

先核实完整路由、发布和启用状态、GET 动词、只读语义、应用权限、参数及响应字段。命令只向[认证配置](auth.md#联机取令牌并验证)指定的站点发请求，不会增加或撤回权限。遇到权限不足时，按当前授权范围仅为指定测试应用临时添加所需的一条接口授权，测试结束后撤回本次新增项，并独立回读原状态。已有授权保留。没有授权变更许可时只报告缺口。

在本 Skill 目录运行。将示例替换为经核实的路由、字段和筛选条件。只检验字段时，标准输入只需包含 `params`，无参查询传 `{}`。

```sh
python3 scripts/kingdee_openapi.py query-check \
  --config /path/to/private.json --path /v2/base/example/query \
  --field number --field name --token-header access_token <<'JSON'
{"params":{"pageNo":1,"pageSize":20},"expected_rows":[{"number":"DEMO","name":"示例"}]}
JSON
```

- `--path` 从 `/v1/` 或 `/v2/` 开始，省略站点和 `/kapi`。路径不接受查询串、片段、编码转义或跳转。令牌默认放入 `access_token` 请求头，登记为兼容头时显式用 `--token-header accesstoken`。取令牌、验令牌各一次，两步通过后才发送一次 GET。不会跟随重定向或自动重试。
- 从标准输入读取一个 JSON 对象，输入及每个响应上限为 1 MiB。`params` 接受普通标量，编码后的查询串上限为 8192 个字符。只传可放入 URL 的筛选字段，凭据禁止放进查询参数。向脚本接入真实对照数据时可用匿名管道传入，避免把业务值复制到命令行或日志。
- 返回列表默认在 `data.rows`。用 `--rows-key items` 可核对 `data.items`。重复 `--field` 指定每行必需的非空标量字段，数值零和布尔假有效。`expected_rows` 可选，须由独立来源提供该页预期行。按指定字段组合核对值、类型与重复次数，忽略行序和未选字段。数字字符串与数字分开核对。
- 业务响应须为 HTTP 200、`status=true`、`errorCode` 为字符串或整数 0，且行列表非空。退出 0 表示通过，退出 1 表示校验失败，退出 2 表示命令参数不合法。只输出脱敏状态、数量和已知错误码，不回显请求参数、响应行或服务端消息。提供对照时检查 `matched_rows`、`missing_rows` 和 `unexpected_rows`。
- 有分页信息时必须同时给出有效的 `pageNo`、`pageSize` 和 `totalCount`，并与本页实际行数、请求的页码及页大小一致。`coverage=complete` 表示当前页包含全部记录，`one_page` 表示只验证了其中一页，`single_response` 表示响应未提供分页信息。后两者不能推断其他页或全量业务数据已验证。

## 核对 queryOpenApi 清单

自定义 POST `openapi_scriptapi/queryOpenApi` 可按名称或编码搜索，须单独核实部署及请求体。GET 清单查询成功不能证明该 POST 已安装。缺少它时仍可使用已登记的查询或已有接口文档。

此部署示例使用 `POST {api_host}/kapi/v2/{biz}/open/openapi_scriptapi/queryOpenApi`。可按名称模糊搜（如 `费用-对公报销单_提交`）或按编码查（如 `er_publicreimbursebill_submit`）。`biz` 表示业务模块（如 `base`、`em`），是否可省及实际路径以该部署为准。

| 清单字段 | 含义 |
| --- | --- |
| `urlformat` | API 请求路径，如 `/kapi/v2/em/er_publicreimbursebill/submit` |
| `httpmethod_title` | 可读请求方式，如 GET 或 POST |
| `version_title` | 版本，如 1.0 或 2.0 |
| `headerentryentity` | 自定义请求头定义 |
| `respentryentity` | 返回参数定义，预置 API 可能为 null |
| `errorcodeentity` | 错误码定义 |

`httpmethod_title` 是此示例的可读动词。目标若只有 `httpmethod`，先查其类型和取值表，与显示值冲突时暂停依赖该动词的调用。不要把不同来源的字段混在一起。

- 平台 CLI 的 `api-inspect` 读取登记记录时，`method` 是原编码，`method_name` / `http_method` 才是译值。`handler_method` 表示处理方法名。该工具的码表只适用于相应登记数据，`ALL` 也没有指定单次调用的动词。
- ISCB 脚本里的同名 `queryOpenApi()` 函数属于集成云脚本目录，其废弃记录与这里的 HTTP 端点独立。
- 若该接口返回 404，先核对目标地址、网关路由、模块与部署证据，不能仅凭 404 断言未部署。本 skill 不内置定义包；需要导入时，按目标环境变更授权处理，不把接口发现请求当成导入授权。

## 离线核对候选

对同一目标、同一筛选和同一快照的响应，从本 Skill 目录用[清单检查器](../scripts/inspect_api_catalog.py)按编码精确定位。只按真实返回的字段增加筛选项。在线核对可在进程内将解析后的响应交给 `inspect_catalog`，单独保存 HTTP 成功与分页证据。已有导出应先脱敏，不保存令牌、请求头内容、查询字符串或实际主机。

```bash
python3 scripts/inspect_api_catalog.py catalog.json --number demo_query --path /kapi/v2/demo/query
python3 scripts/inspect_api_catalog.py catalog.json --number demo_query --path /kapi/v2/demo/query --method POST --version 2.0
```

只适用于已确认下述字段的导出。单页为一个响应对象，多页放在一个 JSON 数组中。顶层 `status` 为布尔真，出现 `errorCode` 时须为数字 0 或字符串 "0"。`data` 内使用从 1 起的 `pageNo`、正数 `pageSize`、非负 `totalCount` 和 `rows` 数组。匹配字段依次为 `number`、`urlformat`、`httpmethod_title`、`version_title`。其他部署应先核对本地字段映射和分页起点。

返回页码、从 1 开始的页内行号及定义数量。缺定义为 null，空列表为 0。明细最多显示 100 项，计数覆盖全部输入。退出 0 表示在这份完整清单内唯一匹配。退出 1 表示缺页、缺少用于筛选的字段、无匹配或多候选。退出 2 表示重复键、状态矛盾、分页冲突、可读动词冲突或输入无效。工具不发请求，无法证明环境一致、接口启用、调用授权及实际 HTTP 结果。

## 参数探测

`respentryentity` 为空只说明该清单未提供返回定义，不能据此断言请求参数缺失或预置接口可安全试写。先读该接口的请求字段/示例。仍需探测时，仅在入口允许的查询类、元数据类或用户明确授权测试接口范围内：
1. 确认端点、副作用、请求结构和环境后，发送**空请求体或最小数据**；提交、保存等接口不因“探测”绕过写授权。
2. 捕获返回的**参数校验错误信息**。
3. 据此提出候选字段并与目标合同核对。一次校验错误无法证明所有字段或完整类型。

## 业务调用约定
- 请求头：按 `auth.md` 选定 `Content-Type: application/json` 与 `access_token: {token}` 或目标已验证兼容头；写入调用需要且目标支持 `Idempotency-Key` 时，按 `call-templates.md` 在同一逻辑操作重试间复用，查询不默认添加。
- 请求方法、字段和报文结构以该接口文档为准；操作 API 的 POST 常见 `{ "data": { ...业务数据 } }`，自定义 API 可完全自定义，不能强制统一包装。
- 按 HTTP 状态及响应中该端点定义的 `status`、`errorCode`、`message` 判断；`603` 可能是请求参数或操作权限等错误，不统一解释为“用户无效”。

通用服务分类、请求头和自定义参数依据见 `auth.md` 的官方调用流程；保存权限错误示例见 [保存操作API权限增强校验](https://developer.kingdee.com/knowledge/specialDetail/226337046514476288?category=226337340351087360&id=685450223417566464&type=Knowledge&productLineId=29&lang=zh-CN)（更新于 2025-03-10 11:05，V7.0.7）。以上来源未证实本页 `queryOpenApi` 的部署及字段合同。
