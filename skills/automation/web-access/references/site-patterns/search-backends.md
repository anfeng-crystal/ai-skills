# 搜索后端与返回值

优先用宿主检索，已知链接直接读原文。内网、登录态、敏感查询和带凭据的 URL 只走授权直连或会话。先判断搜索词和地址能否交给所选服务，脚本只能识别部分私有地址和密钥格式。限定后端用 `--backend`，仅允许多家中的部分时逐家指定。环境变量只说明配置存在，费用和范围仍以用户授权为准。

## Exa 官方搜索与取文

选用 Exa 时读[官方搜索说明原文](../exa/exa-search.md)，按需调用 [Exa 托管 MCP](https://exa.ai/docs/get-started/exa-mcp) 的 `web_search_exa` 或 `web_fetch_exa`。已连接的官方 MCP 可直接使用。CLI 固定访问 `https://mcp.exa.ai/mcp`，只用免密钥试用额度，受服务端限流约束。不会登录、附加 Exa 密钥、安装全局插件或自动续读。

从本 Skill 目录运行。前两条发现来源，最后一条仅在允许把公开 URL 发给 Exa 且确需其取文时执行。

```bash
node scripts/search-aggregator.mjs "Python asyncio official documentation site:docs.python.org/3/library/asyncio.html" --backend exa --count 3 --json
node scripts/search-aggregator.mjs "Vue.js 渐进式 JavaScript 框架 中文官方文档 site:cn.vuejs.org" --backend exa --count 3 --json
node scripts/search-aggregator.mjs --fetch "https://docs.python.org/3/library/asyncio.html" --json
```

终端 Exa 入口需要 Node.js 20+ 和 npm。首次或缺件时按随附锁文件用 `npm ci --ignore-scripts` 恢复[官方 MCP 客户端](https://ts.sdk.modelcontextprotocol.io/v2/clients/connect)，优先复用本机缓存。运行文件位于用户缓存下的 `ai-skills/web-access`。其他后端不加载此客户端。

`site:example.org/guide` 要求域名或其子域名匹配，目录按路径段核对，文件名完整匹配。`-site:` 排除对应范围。服务可能放宽限制，脚本会先过滤再计数。直接调用 MCP 时也须逐条核对。用户限定只能访问某站时，直接访问该站，不能用站点限定替代授权。

`--fetch` 只接受单个公开 HTTP(S) 地址，拒绝带认证、查询串、片段、非默认端口和 IP 的 URL。其他合法公开链接可直接读取。返回的 `raw_content` 可能被服务截断，判断全文或缺失内容前须核对原文。

原文对应 [Exa Labs 提交 54b04a6](https://github.com/exa-labs/exa-mcp-server/blob/54b04a646d08d8b4d9ec7a480ff5333621ff9958/skills/search/SKILL.md)，仓库版本 3.5.1，保留 [MIT 许可](../exa/LICENSE)。托管服务版本可能不同。

## 后端选择

| 后端 | 选择方式 | 所需配置 |
|---|---|---|
| `brave` | 默认第 1 项 | `BRAVE_SEARCH_API_KEY` |
| `tavily` | 默认第 2 项 | `TAVILY_API_KEY` |
| `serpapi` | 默认第 3 项 | `SERPAPI_KEY` |
| `exa` | 默认第 4 项，前三项未配置时直接使用 | 无 |
| `google_cse` | 仅显式，限[存量账户](https://developers.google.com/custom-search/v1/overview) | `GOOGLE_CSE_API_KEY`、`GOOGLE_CSE_ID` |
| `duckduckgo` | 仅显式读取 HTML，容易遇到验证页 | 无 |
| `bing` | [微软已于 2025-08-11 退役旧 API](https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement)，本地返回 `retired` | 不发请求 |

默认静默略过未配置项，第一家返回有效候选即停。显式指定后端失败时不切换。仅预览 Brave 请求可运行 `node scripts/brave-search.mjs "Agent Skills specification" --dry-run`。

## 结果判断

`--json` 成功时查看 `source` 和 `results.results`。摘要仅供定位，打开来源核对标题、正文、适用版本与日期。参数或输入不合规退出 1。退出 2 时查看 `failures`。

- `not_configured`、`retired` 表示未发请求。`client_unavailable` 表示 SDK 缺失且自动恢复未成功，检查 Node、npm 及离线缓存。
- `no_site_match` 表示候选均未通过站点范围校验。`no_usable_results` 表示未取得可用链接或正文。均不能据此断言资料不存在。
- `http_429` 等 HTTP 错误按服务限制处理，`challenge` 表示验证页。`timeout`、`tool_error`、`request_failed` 分别对应超时、工具报错及其他请求失败。有已知目标时，可按原授权从[官网或站内搜索](browser-search-fallback.md)核对。
