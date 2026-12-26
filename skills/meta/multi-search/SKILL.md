---
name: multi-search
description: "按指定平台搜索、跨站聚合、批量搜图下载或用 Defuddle 取文。普通检索和网页读取用 web-access。"
license: MIT
metadata:
  author: "anfeng"
  version: "0.2.0"
  tags: "search, multi-platform, aggregation, web-scraping, social-media, no-api-key, cdp"
---

# Multi Search

> Cross-platform Agent Skill · 使用已验证的 Python。示例脚本相对本 Skill，用户的相对输出路径按原工作目录解析。续办沿用相同位置。

## 检索路由与输入

普通搜索、动态页和登录态用 `web-access`。只要链接时走搜索入口，`image` 会写入文件。外发查询先脱敏，付费平台或组须有费用或配额授权。

```bash
python union_search_cli.py search "query" --preset medium
python union_search_cli.py platform github "query" --limit 5
python union_search_cli.py image "query" --limit 2 --output-dir ./images
python union_search_cli.py defuddle "https://example.com" --json
```

## 检索与下载流程

- 文本聚合默认 `no_api_key_fast`（百度、必应中国、360）。用 `list --type groups` 查组，显式 `--platforms` 优先于组。`--limit` 按平台计，须为正整数。省略数量和预设时沿用平台默认值。
- `image` 会下载文件，默认 Bing。用 `list --type images` 查来源，其他来源须用 `--platforms` 点名。`--limit` 每来源默认 10 张，非正数不限量。有总上限时先扣除已验收的文件，按来源分配剩余额度。各来源额度不同就拆开调用，额度为零的来源跳过。

## 失败恢复与结果核验

- `list --type platforms` 以 `degraded` 标出受限公开来源和原因。旧来源如 `yahoo_direct`、`sogou_direct`、`wikipedia` 仍可用 `platform` 或 `--platforms` 指定。用 `doctor --platforms <name>` 查配置，缺包按[依赖与平台说明](scripts/cli/README.md)补齐。限流、验证码或拒绝访问时说明限制，只用获准替代源。
- 退出 0 也要核对 JSON 的 `success` 和实际条目。续办先说明两者与退出码是否一致。逐来源区分未发请求、请求失败、成功但无结果和已验收。用实际可用文件核算余量，只补缺口。再按来源核对错误、可用数量和总量，未达标说明差额。大结果用 `-o` 保存。

## 输出与引用

用简体中文附原文链接、平台和查询范围，说明影响结论的缺口。关键结论回源核验。本地提取用 `defuddle`，运行包缺件会自动恢复。

[统一 CLI、单平台脚本与媒体下载](scripts/cli/README.md) · [独立图片脚本](scripts/union_image_search/UNION_IMAGE_SEARCH_README.md)
