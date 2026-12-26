# 接口清单查询与参数探测

## 选择已登记的清单入口

先在目标环境的 API 文档、导出定义或管理登记中核对完整路由、HTTP 方法、启用状态、应用权限与过滤参数。下列名称用于定位已部署的接口，不据此拼接地址。登记核对和携令牌实际调用分别验收。

### 按路径或分类查询

以下是某部署已验证的 GET 查询。参数放入查询字符串，交给 HTTP 客户端编码。按该部署的应用认证约定发送令牌。

| 任务 | 已验证入口 | 核对点 |
|---|---|---|
| 查一个已知路由 | `queryByUrl` | `urlformat` 使用目标接口登记的完整路径。核对返回的 `number`、`urlformat` 与方法原码。可读取响应实际包含的明细定义 |
| 在指定分类内找候选 | `queryByCustomsort` | 必填 `customsort_number` 为自定义分类编码，另可按 `enable` 和 `version` 等值过滤。分组编码不能代替分类编码。分类结果可能不带接口明细 |

两种查询即使只匹配一行也传 `pageNo`、`pageSize`。遇到 HTTP 200、业务码 400，先检查分页与必传参数。已验证的分页从 1 开始，固定筛选及页大小，核对 `data.totalCount`、每页 `rows` 和跨页唯一性。只读到部分页面时保留未完成状态。检查器可先按编码与路径匹配。若响应只含 `httpmethod` 原码，核对登记字典，不能据此填造 `httpmethod_title` 或 `version_title`。要求按缺失的标题筛选时，候选仍未确认。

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

自定义清单接口 `queryOpenApi` 需要单独登记、启用和授权。先在 API 管理中核对查询操作、完整路径和过滤条件。按路径或分类的 GET 查询成功只能证明相应 GET 可用。

此处的零代码查询定义使用 `POST {api_host}/kapi/v2/{isv}/open/openapi_scriptapi/queryOpenApi`。`{isv}` 取登记路径中的标识。名称和编码两条 `LIKE` 条件都绑定到 `data.name`，单传 `data.number` 可能触发默认的宽泛查询。该定义的返回字段不含 `number`，可用独立登记的 `urlformat` 精确匹配。其他定义须先核对参数绑定及返回字段。

### 核实登记和单项授权

客户端 CLI 只负责认证与查询。获准在目标环境临时登记、授权和恢复时，可用 `kingdee-platform` 的 [api-catalog verify](../../kingdee-platform/references/platform-cli-manual.md#清单接口验证) 执行以下原生流程。只需检查登记且已配置相应库路由时，用 [api-inspect](../../kingdee-platform/references/platform-cli-manual.md#openapi-登记核对)。集成云的 `webapi import-dts` 处理 `isc_apic_webapi`，不能用于此处的 `openapi_apilist`。

1. 在获准的环境中按编码和完整路径查重，记录原有登记和目标应用授权。登记已存在时复用并核对。若编码或路径冲突，先核对原记录，不覆盖。只有缺少登记且已获导入授权时，才使用用户提供的 DTS。检查包内仅有目标 `openapi_apilist`，编码为 `queryOpenApi`，业务对象为 `openapi_scriptapi`，操作为 `query`，并核对过滤条件及可见字段。
2. 在“开放服务云 → OpenAPI → API管理”选择“导入”打开 `openapi_import`，上传 DTS 并核对文件大小。将导入模式从默认覆盖改为“忽略已有”（`ignore`），再确认。跟进 `openapi_importing_asyn` 任务至完成，独立回读编码、内码、实际路径、状态、启用标志、POST 动词、查询操作及入参、过滤、请求头和返回定义。超时先查原任务与登记。
3. 如需新增授权且已获许可，编辑指定的第三方应用（`third_app`），保持“授权全部 API”关闭。在 API 清单新增一行，用 `apiservice` 的 F7 按编码查找。核对唯一匹配的编码、标题及内码，选择后再核对完整路径。保存并确认修改提示，重新打开检查仅多出这一项。已授权时跳过此步。清单查询无需给被查接口另开权限。

### 联机验证和恢复

从本 Skill 目录运行。将 `example` 路径、目标名称及原码替换成同一环境实际登记的值。使用[增强型认证配置](auth.md#联机取令牌并验证)，按网关约定选择令牌头。第一条自查，第二条核对另一条已知登记。

```sh
python3 scripts/kingdee_openapi.py catalog-check \
  --config /path/to/private.json --token-header accesstoken \
  --path /v2/example/open/openapi_scriptapi/queryOpenApi \
  --expect-method-code 1 --expect-version-code 2

python3 scripts/kingdee_openapi.py catalog-check \
  --config /path/to/private.json --token-header accesstoken \
  --path /v2/example/open/openapi_scriptapi/queryOpenApi \
  --name '示例地址查询' --expected-path /v2/base/example/regions \
  --expect-method-code 0 --expect-version-code 2
```

- `--path` 只接受上述清单路径，省略站点与 `/kapi`。取令牌和验令牌通过后发送一次 POST，默认请求体为 `{"data":{"name":"queryOpenApi"},"pageNo":1,"pageSize":5}`。指定 `--name` 时只替换 `data.name`。`--expected-path` 仅供本地比对，与 `--name` 同时提供。命令不导入、不授权、不请求被查的业务接口。
- 通过条件包括 HTTP 200、`status=true`、`errorCode` 为字符串或整数 0、分页完整且路径唯一匹配。目标行的 `name`、`status`、`httpmethod`、`version` 须为非空字符串。指定名称时须精确相等。可选 `--expect-method-code` 和 `--expect-version-code` 分别比对独立登记的动词和版本原码。查询结果超过一页时，命令不能确认唯一匹配。
- 结果只输出状态与数量。检查 `catalog.matched_rows`、`number_present`、`method_title_present` 和 `version_title_present`。标题缺失时保留缺失状态。实际检查只覆盖当前应用可见的登记，不能据此推断其有权调用被查接口。
- 在已验证的定义中，自查和另一条按名称查询的登记各返回 1 行，均有 3 条请求头定义，返回参数定义分别为 34 条和 2 条，`errorcodeentity` 均为 `null`。这些数量随登记变化。命令统计明细数量。需核对明细内容时，另将序号、参数名、属性名和类型与独立登记逐项比较。

临时验证完成后，按授权先从第三方应用删除本次新增的授权行，保存确认后回读并对照原清单。若还需撤销本次新建的临时登记，先核对内码、路径和引用，再在 API 管理中停用并删除该记录，最后按编码及路径确认已移除。保留原有登记和授权。

| 清单字段 | 含义 |
| --- | --- |
| `urlformat` | 此定义返回登记路径，如 `/v2/base/example/regions`。比对时按原值保留，不能自行拼接 `/kapi` |
| `httpmethod_title` | 可读请求方式，如 GET 或 POST |
| `version_title` | 版本，如 1.0 或 2.0 |
| `headerentryentity` | 自定义请求头定义 |
| `respentryentity` | 返回参数定义，预置 API 可能为 null |
| `errorcodeentity` | 错误码定义 |

`httpmethod_title` 是此示例的可读动词。目标若只有 `httpmethod`，先查其类型和取值表，与显示值冲突时暂停依赖该动词的调用。不要把不同来源的字段混在一起。

- 平台 CLI 的 `api-inspect` 读取登记记录时，`method` 是原编码，`method_name` / `http_method` 才是译值。`handler_method` 表示处理方法名。该工具的码表只适用于相应登记数据，`ALL` 也没有指定单次调用的动词。
- ISCB 脚本里的同名 `queryOpenApi()` 函数属于集成云脚本目录，其废弃记录与这里的 HTTP 端点独立。
- 若该接口返回 404，先核对目标地址、网关路由、ISV 标识与部署证据。仅凭 404 无法确认部署状态。本 Skill 不内置定义包。导入和第三方应用授权分别按目标环境的变更许可处理。

## 离线核对候选

对同一目标、同一筛选和同一快照的响应，从本 Skill 目录用[清单检查器](../scripts/inspect_api_catalog.py)按编码或登记路径精确定位。至少提供 `--number`、`--path` 中的一项，同时提供时须同时匹配。只按真实返回的字段增加筛选项。已有导出应先脱敏，不保存令牌、请求头内容、查询字符串或实际主机。

```bash
python3 scripts/inspect_api_catalog.py catalog.json --path /v2/base/example/regions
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
