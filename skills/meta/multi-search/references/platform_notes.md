# 平台特定说明

本文档提供各平台的特殊说明、限制和注意事项。

## 目录

- [小红书（Xiaohongshu）](#小红书xiaohongshu)
- [抖音（Douyin）](#抖音douyin)
- [Bilibili](#bilibili)
- [微博（Weibo）](#微博weibo)
- [YouTube](#youtube)
- [GitHub](#github)
- [Reddit](#reddit)
- [知乎（Zhihu）](#知乎zhihu)
- [秘塔搜索（Metaso）](#秘塔搜索metaso)
- [图片搜索](#图片搜索)

---

## 小红书（Xiaohongshu）

### 话题标签提取规则

**仅提取带 `#` 前缀的话题标签**

示例：
```
原文: "今天天气真好 #旅行 #美食 分享一下"
提取结果: ["旅行", "美食"]

原文: "Python 编程 机器学习"
提取结果: []（无 # 前缀）
```

### 内容类型过滤

使用 `--filter-note-type` 传笔记类型；按点赞、收藏、评论数排序时使用 `--sort-by`。下面从本 Skill 目录运行。
```bash
python scripts/xiaohongshu/tikhub_xhs_search.py --keyword "美食" --filter-note-type 视频
python scripts/xiaohongshu/tikhub_xhs_search.py --keyword "旅行" --filter-note-type 图片
python scripts/xiaohongshu/tikhub_xhs_search.py --keyword "美食" --sort-by liked_count --sort-order desc
```
可选的统计字段还有 `collected_count` 和 `comments_count`。

### 注意事项

1. **API 限制**: 使用 TikHub API，需要有效的 token
2. **搜索精度**: 关键词越精确，结果越准确
3. **时间过滤**: 支持按发布时间过滤（如果 API 支持）

---

## 抖音（Douyin）

### 高级过滤选项

#### 视频时长过滤
- `0`: 全部时长
- `1`: 0-1 分钟
- `2`: 1-5 分钟
- `3`: 5 分钟以上

#### 内容类型过滤
- `0`: 全部类型
- `1`: 视频
- `2`: 图文

示例：
```bash
# 搜索 1-5 分钟的视频
python scripts/douyin/tikhub_douyin_search.py \
  --keyword "Python教程" \
  --filter-duration 2

# 搜索图文内容
python scripts/douyin/tikhub_douyin_search.py \
  --keyword "美食" \
  --content-type 2
```

### 分页机制

抖音使用游标（cursor）分页：
```bash
# 第一页
python scripts/douyin/tikhub_douyin_search.py --keyword "test" --cursor 0

# 下一页（将示例整数 20 换成首个响应的游标）
python scripts/douyin/tikhub_douyin_search.py --keyword "test" --cursor 20
```

### 注意事项

1. **API 限制**: 使用 TikHub API，需要有效的 token
2. **搜索结果**: 结果数量受平台限制
3. **内容审核**: 某些敏感内容可能无法搜索

---

## Bilibili

随附的 Bilibili 脚本使用 TikHub。它接受关键词、数量和排序方式，使用已配置的 `TIKHUB_TOKEN`。
```bash
python scripts/bilibili/tikhub_search.py "原神" --limit 20
python scripts/bilibili/tikhub_search.py "机器学习" --order click --limit 10
```
排序方式可选 `totalrank`、`click`、`pubdate`、`danmaku`。完整参数见 [Bilibili 脚本说明](../scripts/bilibili/README.md)。

---

## 微博（Weibo）

随附的微博脚本通过 TikHub 按关键词搜索，使用 `TIKHUB_TOKEN`。按任务范围设置时间区间和结果数。

```bash
python scripts/weibo/tikhub_weibo_search.py "旅行" --timescope "custom:2025-09-01-0:2025-09-08-23" --limit 20
python union_search_cli.py platform weibo "旅行" --param timescope=custom:2025-09-01-0:2025-09-08-23 --limit 20
```

上述日期为示例。直达命令 `weibo` 也支持 `--param timescope=...`。省略后沿用可选的 `TIKHUB_TIMESCOPE`，两者均未设置时请求省略时间条件。独立脚本的 `--include-type` 接受 `pic` 或 `video`；`--page` 选择页码。

---

## YouTube

### 配额系统

YouTube Data API 使用配额系统：

| 操作 | 消耗配额 |
|------|----------|
| 搜索 | 100 单位 |
| Videos.list | 1 单位 |
| CommentThreads.list | 1 单位 |

**每日配额**: 10,000 单位（默认）

### 配额计算示例

```bash
# 搜索 10 个视频
python scripts/youtube/youtube_search.py "test" --limit 10
# 消耗: 100 单位（搜索）+ 10 单位（视频详情）= 110 单位

# 包含评论
python scripts/youtube/youtube_search.py "test" --limit 10 --include-comments --max-comments 5
# 消耗: 100 + 10 + 10 = 120 单位
```

### 节省配额技巧

1. **限制搜索结果数量**
   ```bash
   python scripts/youtube/youtube_search.py "test" --limit 5
   ```

2. **避免包含评论**
   ```bash
   # 不使用 --include-comments
   python scripts/youtube/youtube_search.py "test" --limit 10
   ```

3. **缓存搜索结果**
   - 使用 `--save-raw` 保存原始响应
   - 避免重复搜索相同内容

### 注意事项

1. **配额重置**: 每天太平洋时间午夜重置
2. **申请增加配额**: 可在 Google Cloud Console 申请
3. **监控使用量**: 定期检查配额使用情况

---

## GitHub

### 速率限制

| 认证状态 | 搜索限制 | 核心 API 限制 |
|---------|---------|--------------|
| 已认证 | 30 次/分钟 | 5,000 次/小时 |
| 未认证 | 10 次/分钟 | 60 次/小时 |

### 检查速率限制

```bash
python scripts/github/github_search.py rate-limit
```

输出示例：
```
Search API:
  Limit: 30
  Remaining: 28
  Reset: 2025-02-16 14:30:00

Core API:
  Limit: 5000
  Remaining: 4998
  Reset: 2025-02-16 15:00:00
```

### 搜索技巧

#### 1. 仓库搜索
```bash
# 按语言过滤
python scripts/github/github_search.py repo "machine learning" --language python

# 按星标过滤
python scripts/github/github_search.py repo "web framework" --stars ">1000"

# 按主题过滤
python scripts/github/github_search.py repo "test" --topic "machine-learning"
```

#### 2. 代码搜索
```bash
# 按语言搜索
python scripts/github/github_search.py code "async def" --language python

# 在特定仓库搜索
python scripts/github/github_search.py code "OAuth2" --repo "flask"

# 按文件扩展名搜索
python scripts/github/github_search.py code "import" --extension py
```

#### 3. Issues 搜索
```bash
# 搜索开放的 issues
python scripts/github/github_search.py issue "bug" --state open

# 按标签过滤
python scripts/github/github_search.py issue "feature" --label "help wanted"

# 搜索 Pull Requests
python scripts/github/github_search.py issue "update" --is-pr
```

### 注意事项

1. **认证推荐**: 使用 token 认证提高速率限制
2. **搜索精度**: 使用精确的关键词和过滤条件
3. **缓存结果**: 避免重复搜索相同内容

---

## Reddit

### 无需 API Key

Reddit 搜索不需要 API Key，基于网页爬虫。

### 请求受限

返回 403 时记录该来源受限，可改用任务允许的其他来源。

### 搜索类型

#### 1. 全站搜索
```bash
python scripts/reddit/cli.py search "python tutorial" --limit 10
```

#### 2. 子版块搜索
```bash
python scripts/reddit/cli.py subreddit-search python "async await" --limit 10
```

#### 3. 获取帖子详情
```bash
python scripts/reddit/cli.py post /r/python/comments/abc123/title/
```

### 自动保护机制

- 内置自动重试
- 指数退避策略
- 限流保护

### 注意事项

1. **使用代理**: 避免 IP 被封禁
2. **请求间隔**: 建议 2-3 秒
3. **限制结果数量**: 使用 `--limit` 控制

---

## 图片搜索

用 `python union_search_cli.py list --type images` 查看当前平台注册表。默认图片来源使用 pyimagedl，火山引擎需显式选择、配置 `VOLCENGINE_API_KEY` 并核对配额授权。

### 配置选项

```bash
# 基础搜索
python scripts/union_image_search/multi_platform_image_search.py \
  --keyword "cute cats" \
  --num 50

# 指定平台
python scripts/union_image_search/multi_platform_image_search.py \
  --keyword "sunset" \
  --platforms baidu google pixabay \
  --num 30

# 自定义输出目录
python scripts/union_image_search/multi_platform_image_search.py \
  --keyword "flowers" \
  --output ./my_images \
  --num 100

# 调整并发和延迟
python scripts/union_image_search/multi_platform_image_search.py \
  --keyword "cats" \
  --num 50 \
  --threads 3 \
  --delay 2.0
```

### 性能优化

#### 保守配置（避免被封）
```bash
--threads 3 --delay 2.0
```

#### 激进配置（速度优先）
```bash
--threads 10 --delay 0.5
```

### 注意事项

1. **反爬虫机制**: 各平台有不同的反爬虫机制
2. **并发控制**: 使用 `--threads` 控制并发数
3. **请求间隔**: 使用 `--delay` 设置间隔
4. **分批下载**: 避免单次下载过多图片

---

## 通用最佳实践

### 1. 合理使用参数

- 使用 `--limit` 控制结果数量
- 使用精确的搜索关键词
- 应用适当的过滤条件

### 2. 监控 API 使用

- 定期检查配额使用情况
- 记录每次请求的消耗
- 设置告警阈值

### 3. 实现缓存机制

- 使用 `--save-raw` 保存原始响应
- 避免重复请求相同内容
- 实现本地缓存

### 4. 错误处理

- 捕获异常并记录日志
- 实现自动重试机制
- 使用指数退避策略

### 5. 保持凭据安全

- 不要提交 .env 到 Git
- 定期轮换 API Key
- 使用最小权限原则

---

## 平台对比

| 平台 | 需要 API | 速率限制 | 主要用途 |
|------|---------|---------|---------|
| GitHub | 推荐 | 30 次/分钟 | 代码搜索 |
| Reddit | 否 | 隐性限制 | 社区讨论 |
| 小红书 | 是 | TikHub 限制 | 生活分享 |
| 抖音 | 是 | TikHub 限制 | 短视频 |
| Bilibili | 是 | TikHub 配额 | 视频内容 |
| 微博 | 是 | TikHub 配额 | 社交媒体 |
| YouTube | 是 | 10,000 单位/天 | 视频搜索 |
| 图片搜索 | 依平台 | 火山引擎使用 API 配额 | 图片下载 |

---

## 知乎（Zhihu）

### 访问限制

知乎对直接访问文章内容有较严格的限制：
1. **登录要求**: 许多文章 URL 直接访问会跳转到登录页或显示 404/荒原页面。
2. **反爬虫**: 频繁抓取会被封禁 IP 或要求验证码。

### 解决方案

- **使用 Search API**: 通过 `union_search_cli.py zhihu "关键词"` 使用 API 接口获取摘要。
- 搜索脚本使用 `TIKHUB_TOKEN`。需要访问登录后的原文时按用户授权复用浏览器会话。
- **备选方案**: 如果无法获取全文，可以参考搜索引擎（Google/Bing/Brave）返回的知乎内容摘要。

---

## 秘塔搜索（Metaso）

### 特点

- **AI 驱动**: 提供由 AI 生成的搜索结果摘要。
- **高相关性**: 搜索结果通常经过筛选，质量较高。

### 注意事项

1. **API 稳定性**: 偶尔会出现返回 0 条结果的情况，建议使用 `--preset large` 或多次重试。
2. **积分消耗**: 每次搜索会消耗一定的 API 积分。

---

## 总结

每个平台都有其特定的限制和最佳实践：

1. **了解限制**: 熟悉各平台的速率限制和配额
2. **选择合适的工具**: 根据需求选择合适的搜索平台
3. **合理配置**: 使用适当的参数和过滤条件
4. **监控使用**: 定期检查 API 使用情况
5. **保持更新**: 关注平台 API 的变化

更多详细信息，请参考：
- `api_credentials.md` - API 凭据获取
- `rate_limits.md` - 速率限制详情
- `troubleshooting.md` - 问题排查指南
