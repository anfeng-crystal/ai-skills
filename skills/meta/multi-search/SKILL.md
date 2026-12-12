---
name: multi-search
description: "指定平台、跨站聚合、批量搜图下载或本地 Defuddle 取文时使用。普通联网检索和网页读取优先用 web-access。"
license: MIT
metadata:
  author: "anfeng"
  version: "0.2.0"
  tags: "search, multi-platform, aggregation, web-scraping, social-media, no-api-key, cdp"
---

# Multi Search

> Cross-platform Agent Skill · 从本 Skill 目录用已验证的 Python 运行。

## 检索路由与输入

普通搜索优先走 `web-access` 已接入的搜索工具。指定站点、多来源汇总、搜图下载和本地 Defuddle 取文保留以下入口。

```bash
python union_search_cli.py search "query" --preset medium
python union_search_cli.py platform github "query" --limit 5
python union_search_cli.py image "query" --limit 2 --output-dir ./images
python union_search_cli.py defuddle "https://example.com" --json
```

## 检索与下载流程

- 文本聚合默认 `no_api_key_fast`，调用百度、必应中国和 360。用 `list --type groups` 查组，指定来源用 `--platforms`，优先于组。正整数 `--limit` 按平台计，省略数量和预设时沿用各平台默认值。
- `image` 会下载文件。默认只用 Bing，其他来源用 `--platforms` 点名。用 `list --type images` 查可选来源。每个来源各取 `--limit` 张，非正数表示不限量。按授权的数量、目录和范围下载，付费平台或组须有费用或配额授权。

## 失败恢复与结果核验

- `list --type platforms` 中，受限的公开来源会标注 `degraded` 及原因。旧来源如 `yahoo_direct`、`sogou_direct`、`wikipedia` 仍可用 `platform` 或 `--platforms` 指定。用 `doctor --platforms <name>` 查配置。缺包时按[依赖与平台说明](scripts/cli/README.md)补齐，核对已完成的请求和文件，只续跑未完成部分。限流、验证码或拒绝访问时说明受限来源，替代来源须在授权范围内。
- 检查 JSON 的 `success`、各平台错误和实际条目，退出码 0 也可能部分失败或无结果。下载核对文件和数量，大结果用 `-o` 保存。

## 输出与引用

用简体中文附原文链接、实际平台和查询范围，说明影响结论的缺口。重要结论回源核验。普通取文、动态页及登录态用 `web-access`，需要本地提取时用 `defuddle`，缺件会自动恢复。

[统一 CLI、单平台脚本与媒体下载](scripts/cli/README.md) · [独立图片脚本](scripts/union_image_search/UNION_IMAGE_SEARCH_README.md)
