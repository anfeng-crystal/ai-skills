# Codex 宿主适配

Codex 下优先级建议：

1. 最新信息、公开网页、需要引用来源时：优先宿主原生 web/search。
2. 真实浏览器点击、输入、拖拽、上传、视觉确认时：优先 `Computer Use`。
3. 宿主搜索不稳时，按[搜索后端](../site-patterns/search-backends.md)使用已连接的 Exa MCP 或终端入口。
4. 已连接的会话无法提供所需状态且允许使用本地 CDP 时，用本 Skill 脚本定位 targets 或发送协议命令。

## 推荐路由
- 搜索事实：先 `web.run`
- 宿主搜索不稳但需要结构化搜索结果：`node scripts/search-aggregator.mjs "公开查询" --backend exa --json`
- 页面真实交互：先 `Computer Use`
- 本地 CDP 调试或定位标签页：`node scripts/find-url.mjs` / `node scripts/cdp-proxy.mjs`

## 典型判断
- 只要网页内容，不需要真实浏览器状态：不要升级到 CDP。
- `web.run` 已满足任务时，无需再调用外部后端。
- 要复用用户当前浏览器登录态：优先用户指定或宿主已连接的会话；仅原生能力不足且允许时用本地 CDP，不重新开干净浏览器。
- 高风险操作必须在明确授权内；已有授权覆盖精确动作时不因使用 Computer Use 或 CDP 再问一次。
