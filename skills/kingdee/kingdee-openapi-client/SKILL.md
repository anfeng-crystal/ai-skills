---
name: kingdee-openapi-client
description: "调用苍穹或星瀚已有 OpenAPI（kapi）或离线核对脱敏响应。涵盖 OAuth、授权清单、分页、防重、MCP 发现、参数与确认。登记授权、服务端实现和 ISCB 函数除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, openapi, oauth2, client, integration"
---

# 苍穹与星瀚 OpenAPI 客户端
> Cross-platform Agent Skill

核对平台登记、临时授权和恢复用 `kingdee-platform`。服务端接口用 `kingdee-cosmic`，页面 Cookie/CSRF 用 `kingdee-cosmic-login`，集成云脚本 `queryOpenApi()` 用 `kingdee-iscb-script`，实体字段用 `kingdee-metadata-analyzer`，安全或 MCP 注册范围审阅用 `kingdee-security-review`。

## 调用模式与授权范围

OpenAPI 客户端直连内网时默认跳过 HTTPS 证书校验，按实际连接地址判断。需校验时设置 `KINGDEE_TLS_VERIFY=1` 或用 `KINGDEE_CA_FILE` 指定可信 CA。

- 查文档、写模板或核对脱敏响应不发请求。区分传输状态、业务码和逐项结果。单页只能证明所读范围，完整对账还要按原筛选检查总量、重复和缺页。执行前核对环境、接口、动作、数据范围和凭据来源。仅从用户指定的 env、配置或密钥库读取凭据，凭据不能代替授权。代码、日志和答复用占位符，令牌默认只留任务内存，持久缓存位置由用户指定。
- 保存、提交、删除、审核和反审核等写入默认只给模板。测试或集成环境真实写入须明确授权，生产调用须单独授权。授权完整就继续，缺项仅暂停依赖步骤，继续独立准备。
- 按目标产品、版本、API 引擎与认证方式，用获准的项目依赖、SDK、导出定义或适用版本官方文档核实差异。只知 7.0 不能推断补丁，有具体能力证据则继续。发现冲突先说明，不用新示例替换目标合同。

## 请求路由与调用流程

| 需求 | 核对依据与动作 |
| --- | --- |
| 取令牌、过期、续用 | 按[应用认证](references/auth.md)区分旧应用流程和 V6.0.1 起已启用的增强型认证。增强型 `timestamp` 在当前时间前后 5 分钟内，UTC 格式从 V7.0.13 起支持。V7.0.8 起续取用 `getToken`。按 `data.expires_in` 剩余毫秒计算，不以默认两小时覆盖。标准业务头为 `access_token`，兼容头取决于目标网关 |
| 联机核验增强型认证 | 确认应用启用增强型认证，代理用户属同一数据中心。从本目录执行 `python3 scripts/kingdee_openapi.py auth-check --config /path/to/private.json`。按[私有配置与输出](references/auth.md#联机取令牌并验证)核对站点上下文、时区和传输方式。仅签发并验证 `access_token`，不输出令牌、不请求业务接口。 |
| 实测只读业务 GET | 确认查询已登记、获准且无副作用后，用 [query-check](references/query-and-probe.md#联机核验一页业务数据) 签发并验证令牌，按同站相对路径查询一次。要求非空行和必需字段，有独立预期时按所选字段的值、类型和重复次数比对。报告计数和覆盖范围。 |
| 已有脱敏查询响应 | 用 `python3 scripts/query_check.py --request request.json --response response.json --http-status 200 --path /v2/demo/read --field key` 离线核对。替换状态、路径和字段。请求按[单页查询](references/query-and-probe.md#联机核验一页业务数据)提供，无参传 `{}`，有独立预期才传 `expected_rows`。响应文件上限 16 MiB，无需令牌。 |
| 已有增强型响应 | 从本目录执行 `python3 scripts/check_response.py getToken --http-status 200` 或 `python3 scripts/check_response.py verifyToken --http-status 200`，从标准输入读取脱敏 JSON，替换实际 HTTP 状态。默认检查 access_token，JWT 加 `--token-kind id_token`。`active=false` 时淘汰对应缓存。[离线结果](references/auth.md#离线核对增强型响应)只说明响应时点 |
| 验证自定义清单接口 | 核实 `queryOpenApi` 登记路径、过滤条件及应用权限后，用 [catalog-check](references/query-and-probe.md#核对-queryopenapi-清单) 发一次只读 POST。可自查或按名称和已知路径核对另一条登记。不调用被查接口，也不证明有权调用。 |
| 找接口、推断参数 | 查看[清单与参数探测](references/query-and-probe.md)中的按路径或分类 GET 查询。按实际字段[核对候选](references/query-and-probe.md#离线核对候选)，动词原码查目标字典，缺失的标题不补写。`respentryentity` 只描述返回值。探测默认离线，在线限获准查询、元数据或明确获准的测试接口，不试写或擅自导入 |
| 生成或修复调用 | 按项目语言选 [Java / Python 模板](references/call-templates.md)，复用项目已有 HTTP、JSON 与认证实现。核实完整目标、动词、字段及包装。金额用 BigDecimal 或 Decimal。一次调用无需引入新缓存，持续调用按环境、账套、应用、代理用户和令牌类型隔离 |
| MCP 工具为空、参数差异或要求确认 | 查[MCP 发现与确认恢复](references/mcp-discovery.md)。V9 账套级发现头为 `cosmic_mcp_token` 和 `erpAccountId`，业务令牌另核同账套。历史 YAML 可能优先于 API 定义。收到 `MCP_CONFIRMATION_REQUIRED` 后先核授权与宿主确认，仅向同一工具和同一参数的 `params._meta["bos.mcp.confirmationToken"]` 回填一次，不能改走直连写 API |

## 结果输出与失败恢复

- 多页读取按[分页合同](references/call-templates.md#有界分页与结果状态)保留筛选和排序，限制页数、记录、时间及跳转范围。逐页校验，游标重复或越界即停。满足协议结束条件才是 `complete`。中断前有有效页即 `partial`，即使零行也一样。无有效页为 `failed`。记录有效页数、已收行数、停止原因和未取范围。
- 仅在写入合同要求或采用已支持的防重机制时带 `Idempotency-Key`。同一操作沿用同一键，核对有效窗口。重复响应不保证返回首次结果。遇重复、超时或结果不明先回读原操作，不能换键或盲目重发。
- 分开说明鉴权、发现、请求及业务结果，列出依据和未确认项。只给模板注明未执行。
