# 增强型 Token 鉴权(getToken)

版本背景、令牌恢复案例及验证边界见[云端知识](https://chatgpt.com/space/page_125cd85e83cc8191bcc827023310f8b3)；本页保留直接执行所需的请求与恢复合同。

## 版本与认证模式

执行 `SKILL.md` 的目标版本检查。下列版本记录说明能力边界，不证明当前项目已安装对应补丁。若只确认 `7.0`，不能断言 `refreshToken` 已下架或直接使用 V7.0.13 的 UTC 格式；复用目标已支持的取令牌方式/时间戳格式即可继续，不必为未用到的补丁能力停问。版本与实际依赖/环境证据不一致时先报告冲突，不擅自采用新版。

本页对应官方增强型 Token：V6.0.1 起提供，且第三方应用需开启增强型 Token 认证。旧版本或关闭该开关的应用仍按目标版本的 `getAppToken.do` / `login.do` 合同处理；不要用此页替换 Web Cookie/CSRF 登录。

- V7.0.8 起已下架 `refreshToken` 接口；需要续用时重新调用 `getToken`。官方调用流程的旧“刷新令牌”措辞不能覆盖这一版本变更。
- V7.0.13 起支持零时区时间戳，例如 `2025-06-12T00:00:10.009Z`；更早版本按目标文档支持的 `yyyy-MM-dd HH:mm:ss` 及服务时区生成，不默认套用 UTC 格式。

## 端点与请求
- 端点:`POST {api_host}/kapi/oauth2/getToken`
- 请求头：`Content-Type: application/json`。
- 必填请求体字段：`client_id`、`client_secret`、`username`、`accountId`、`nonce`（随机字符串）、`timestamp`（字符串，需在当前时间 ±5 分钟内）；`language` 可选。
- 先检查顶层 `status` / `errorCode` / `message`，成功后从 `data` 取 `access_token`、`token_type`、`expires_in`。`data.expires_in` 是**剩余毫秒**，不能按 OAuth2 的通用秒单位解释；默认 2 小时也不能代替本次返回值。

## 凭据来源(占位)
| 参数 | 说明 | 占位 |
|---|---|---|
| `api_host` | 系统地址 | `{api_host}` |
| `client_id` | 第三方应用编码 | `{client_id}` |
| `client_secret` | 应用密钥 | `{client_secret}` |
| `username` | 代理用户名 | `{username}` |
| `accountId` | 数据中心 id | `{account_id}` |
| `language` | 语言(可选) | `zh_CN` |

## 联机取令牌并验证

已获授权核验增强型认证时，从本 Skill 目录执行。需要 Python 3.9 以上及可用的 IANA 时区数据。

```bash
python3 scripts/kingdee_openapi.py auth-check --config /path/to/private.json
```

使用本地私有 JSON 文件，以下五项均为非空字符串。POSIX 系统将文件权限设为 `0600` 或 `0400`。密钥只放在指定私有文件中，不要写入命令行、工作区或报告。

```json
{
  "base_url": "https://example.invalid/ierp",
  "client_id": "<第三方应用编码>",
  "client_secret": "<该应用的认证密钥>",
  "username": "<该应用已绑定的代理用户名>",
  "accountId": "<该应用所属数据中心ID>"
}
```

- `base_url` 保留部署上下文，末尾斜杠可省略。不要附加 `/kapi`、查询参数或登录凭据。命令直接访问指定站点，不跟随重定向。HTTPS 直连内网默认跳过证书校验，公网默认校验。保留既有 `--insecure` 参数，显式强制校验优先。若指定 HTTP，密钥和令牌会在网络中以明文传输，仅限已确认允许该方式的目标。
- `username` 取第三方应用所绑定代理用户的用户名字段。网页允许手机号登录时，先按已绑定的用户内码回读同一条用户记录。已核实的 7.0 实现按 `bos_user.username` 查找，手机号、用户编码和显示姓名各有独立含义。收到 `603` 且提示用户名无效时，先查这一字段和用户状态，不轮试其他账号。
- `--timezone` 指定服务端时区，默认 `Asia/Shanghai`。`--timeout` 指定每次网络操作的超时秒数，默认 15。两次 POST 分别生成随机 `nonce` 和服务端时区的时间戳。首次响应校验通过后才把其中的 `access_token` 交给 `verifyToken`。验令牌时不重发密钥。
- 两次都将真实 HTTP 状态和原始正文交给 [check_response.py](../scripts/check_response.py)。退出 0 表示两步均通过且 `active=true`，`remaining_ms` 为各响应收到时的剩余毫秒。只输出脱敏 JSON。退出 1 表示失败，按已完成步骤、HTTP 状态、已知错误码和 `reason` 排查。退出 2 表示用法错误。
- 令牌仅驻留本次进程内存。命令不撤回令牌、不改配置、不重试或调用业务接口。认证通过不能证明业务权限。若目标使用旧认证或只需核对已有响应，请分别使用项目原入口或下方响应检查器。

## 持续调用时的令牌复用

优先沿用项目已有鉴权入口。一次请求只需取用当前认证上下文的有效令牌；以下缓存、续取和并发合并仅在本次持续调用需要时补充，不要求新建缓存服务或配置项。

- 需要缓存时，依据响应接收时间和 `data.expires_in` 计算期限；可预留最多 5 分钟且小于剩余寿命的提前量重新取 token，避免每次业务调用都取 token。缓存与秘密值仍遵守入口的凭据门禁。
- 官方列出 `getToken` / `verifyToken` 调用频率为每分钟 30 次，未说明限流计数维度；以目标实际限制为准。并发客户端合并同一认证上下文的取令牌请求，避免每个业务请求或失败重试都重新鉴权；缓存按环境、数据中心、应用、代理用户与令牌类型隔离，不跨身份复用。
- 官方调用流程使用请求头 `access_token: {token}`；目标网关若已验证使用兼容头 `accesstoken`，按该目标合同生成。旧示例的 `accessToken` 与 `accesstoken` 仅大小写不同；不要据此认定它必然失效，也不要自动修改 Nginx 配置。
- `token_type: Bearer` 不等于业务接口接受 `Authorization: Bearer`；以目标接口实际请求头合同为准。令牌不放 URL。

## 离线核对增强型响应

仅用于上述标准结构。将令牌换成非空占位符，移除账号、地址与敏感消息，保留字段类型。把一份脱敏 JSON 通过标准输入交给下列任一命令，HTTP 状态换成本次实际值。

```bash
python3 scripts/check_response.py getToken --http-status 200
python3 scripts/check_response.py getToken --http-status 200 --token-kind id_token
python3 scripts/check_response.py verifyToken --http-status 200 --token-kind access_token
```

- 按[增强型 Token 参数表](https://developer.kingdee.com/knowledge/489812471545485056)校验。脚本支持有正文的 2xx、布尔 `status=true` 和 `errorCode="0"`，也接受整数 0。重复键、状态冲突或字段不全时报错。其他网关的合同需单独核实。
- 取令牌默认检查非空 `access_token`、`token_type` 及正整数 `expires_in`。选 JWT 时只检查 `id_token` 和 `id_token_expires_in`。校验令牌时按原 `token_type_hint` 选择类型，要求布尔 `active=true`，寿命仍取 `expires_in`。接受纯数字字符串，拒绝布尔、浮点、非正值和缺失值。
- 退出 0 的 `remaining_ms` 是收到响应时的剩余毫秒。计算当前可用期限还须扣除经过的时间和提前量。退出 1 给出固定原因码，退出 2 表示参数用法错误。工具不请求服务、不验证签名、不读取配置或写缓存。脱敏样本通过无法证明当前有效、所属身份或业务权限。

## 按需验证令牌

已有 Token 需确认有效性且鉴权检查已获授权时，使用目标支持的 `POST {api_host}/kapi/oauth2/verifyToken`，请求类型为 `application/json`。Body 为 `client_id`、`token_type_hint`（`access_token` 或 `id_token`）、`token`、`accountId`、新 `nonce` 和符合目标版本格式的 `timestamp`；不套用 `getToken` 的完整凭据体，也不把页面 Cookie 或 MCP 发现令牌送入该接口。

- 先判断顶层请求状态，再读取 `data.active` 与 `data.expires_in`（剩余毫秒）；请求成功不等于 `active=true`，验证只反映当前有效性，不代表续期。`active=false` 时失效该认证上下文及该类型的缓存；原文参数表是 Int，示例含数字字符串，客户端可校验后解析，缺失、非法或非正寿命不默认补两小时。
- 第三方应用启用 JWT 时，`getToken` 还可能返回 `id_token` 与独立的 `id_token_expires_in`；只选目标接口明确接受的类型，分别管理寿命，不因字段存在或寿命更长就切换，不把两种令牌及其缓存期限混用。该能力不证明目标附件免登接口兼容增强型认证。
- `verifyToken` 的 `612` 表示令牌校验失败/过期，`603` 表示参数错误；业务 403 仍先核权限与该端点错误合同，不能一律取新 Token。重新鉴权不自动重放结果不明的业务写请求，按原操作的查询与幂等合同恢复。
- `withdrawToken` 会撤回令牌，且原文说明暂不支持 JWT；它不是健康检查、刷新或通用失败恢复步骤。只在明确撤回授权和目标合同齐备时处理，不因验证失败自动调用。

## 错误解释
- `getToken` 文档中，`401` 为 `client_id` 或 `client_secret` 不正确，`603` 为请求参数错误；结合脱敏 `message` 定位具体字段。
- 不把 `603` 统一翻译为“用户无效”，也不把 `500` 固定映射到时间戳错误。业务 API 的同一错误码可能有不同含义，使用该端点文档和本次脱敏响应。
- “未经授权”还可能来自第三方应用禁用、未在启用时间内、缺少 API 授权或代理丢弃请求头；先核目标状态与链路，避免无效重复取令牌。启用应用、修改有效期、API 授权或代理配置均是独立变更，不能从错误恢复自动推导授权。

## 官方依据

- [金蝶AI苍穹OpenAPI增强型Token认证](https://developer.kingdee.com/knowledge/specialDetail/226337046514476288?category=490566498872597760&id=489812471545485056&type=Knowledge&productLineId=29&lang=zh-CN)，更新于 2025-12-19 10:12；版本记录 V6.0.1 / V7.0.8 / V7.0.13。`expires_in` 定义的关键原文：“单位：毫秒”。
- [金蝶AI苍穹OpenAPI调用流程](https://developer.kingdee.com/knowledge/specialDetail/226337046514476288?category=239331354741842688&id=213309216805890816&type=Knowledge&productLineId=29&lang=zh-CN)，更新于 2025-12-19 10:04；V4.0.006 初始、V6.0.1 调整认证。使用其请求头和服务分类说明，续期接口以较新的 Token 变更记录为准。
- [access_token报错合集](https://developer.kingdee.com/knowledge/specialDetail/226337046514476288?category=226337785987048960&id=473850934762799616&type=Knowledge&productLineId=29&lang=zh-CN)，更新于 2024-11-19 18:29；未列统一产品版本，混含旧 `appToken/login.do` 与业务 API 故障，按实际端点取证，不泛化错误码。
