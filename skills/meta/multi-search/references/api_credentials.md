# API 凭据获取指南

本文档提供所有支持平台的 API 凭据获取方法。

## GitHub Token

**获取地址**: https://github.com/settings/tokens

**步骤**:
1. 登录 GitHub 账号
2. 访问 Settings → Developer settings → Personal access tokens → Tokens (classic)
3. 点击 "Generate new token (classic)"
4. 选择权限（公共搜索无需特殊权限）
5. 生成并复制 token

独立脚本从进程环境读取 `GITHUB_TOKEN`，也接受放在子命令前的 `--token`。统一 CLI 可通过任务指定的私有环境文件加载凭据。

**权限说明**:
- 公共仓库搜索：无需特殊权限
- 私有仓库搜索：需要 `repo` 权限

---

## TikHub Token

**获取地址**: https://tikhub.io

**支持平台** 小红书、抖音、Bilibili、Twitter、微博、知乎。

**步骤**:
1. 访问 TikHub 官网注册账号
2. 进入控制台获取 API Token
3. 查看配额和使用限制

**配置方式**:
```bash
# 添加到 .env 文件
TIKHUB_TOKEN=your_tikhub_token_here
```

**注意事项**:
- TikHub 提供免费试用额度
- 不同平台消耗不同的配额
- 建议查看官方文档了解最新定价

---

## Google Custom Search API

**获取地址**:
- API Key: https://console.cloud.google.com/apis/credentials
- Search Engine ID: https://programmablesearchengine.google.com/

**步骤**:

### 1. 获取 API Key
1. 访问 Google Cloud Console
2. 创建或选择项目
3. 启用 "Custom Search API"
4. 创建凭据 → API 密钥
5. 复制 API Key

### 2. 创建搜索引擎
1. 访问 Programmable Search Engine
2. 点击 "添加" 或 "新增搜索引擎"
3. 选择 "搜索整个网络"
4. 创建后获取 Search Engine ID

**配置方式**:
```bash
# 添加到 .env 文件
GOOGLE_API_KEY=your_google_api_key_here
GOOGLE_SEARCH_ENGINE_ID=your_search_engine_id_here
```

**配额限制**:
- 免费套餐：100 次查询/天
- 付费套餐：$5/1000 次查询

---

## Tavily API Key

**获取地址**: https://tavily.com

**步骤**:
1. 访问 Tavily 官网注册账号
2. 进入 Dashboard
3. 复制 API Key

**配置方式**:
```bash
# 添加到 .env 文件
TAVILY_API_KEY=tvly-your_tavily_api_key_here
```

**免费额度**:
- 每月 1000 积分
- 基础搜索：1 积分/次
- 高级搜索：2 积分/次

---

## 百度千帆 API Key

**获取地址**: https://console.bce.baidu.com/ai-search/qianfan/ais/console/apiKey

**步骤**:
1. 登录百度智能云账号
2. 进入 AI Search 控制台
3. 创建应用或在已有应用中查看 API Key
4. 复制 `bce-v3/...` 格式的 API Key

**配置方式**:
```bash
# 推荐变量名（新）
BAIDU_API_KEY=your_baidu_api_key_here

# 兼容旧变量名（可选）
BAIDU_QIANFAN_API_KEY=your_baidu_api_key_here
```

**详细指引**:
- 参考 [baidu_apikey_fetch.md](baidu_apikey_fetch.md)

---

## YouTube Data API

**获取地址**: https://console.cloud.google.com/apis/credentials

**步骤**:
1. 访问 Google Cloud Console
2. 创建或选择项目
3. 启用 "YouTube Data API v3"
4. 创建凭据 → API 密钥
5. 复制 API Key

**配置方式**:
```bash
# 添加到 .env 文件
YOUTUBE_API_KEY=your_youtube_api_key_here
```

**配额说明**:
- 每日配额：10,000 单位（默认）
- 搜索请求：100 单位/次
- Videos.list：1 单位/次
- 可申请增加配额

---

## 微博搜索

随附的微博关键词搜索使用 TikHub 的 `TIKHUB_TOKEN`，通过 `scripts/weibo/tikhub_weibo_search.py` 调用。

## 知乎搜索

随附的知乎搜索使用 TikHub 的 `TIKHUB_TOKEN`。参数和依赖见[知乎脚本说明](../scripts/zhihu/README.md)。

## 无需 API 密钥的平台

默认文本组使用 `baidu_direct`、`bing_cn_direct`、`so360_direct`。以下来源无需 API 密钥，部分服务可能限制公开访问，点名前请核对 `list --type platforms` 的状态。

- **DuckDuckGo** - 隐私友好搜索引擎
- **Brave** - 隐私保护搜索
- **Yahoo** - 传统搜索引擎
- **Bing 免费入口** - `bing_cn_direct`、`bing_int_direct`。平台名 `bing` 使用 SerpAPI。
- **Wikipedia** - 仅显式指定。请按[客户端说明](../scripts/wikipedia/WIKIPEDIA_README.md)配置允许公开的 `WIKIPEDIA_CONTACT`。
- **Anna's Archive** - 电子书搜索
- **Reddit** - 社区讨论（无需 API）
- **图片搜索** - 默认只用 Bing 图片，无需配置 Key。显式选择 `volcengine` 需有 `VOLCENGINE_API_KEY` 和配额授权。

**可选配置**:
```bash
# 可选：配置代理（如果需要）
DUCKDUCKGO_PROXY=http://127.0.0.1:7890
BRAVE_PROXY=http://127.0.0.1:7890
YAHOO_PROXY=http://127.0.0.1:7890
BING_PROXY=http://127.0.0.1:7890
WIKIPEDIA_PROXY=http://127.0.0.1:7890
ANNASARCHIVE_PROXY=http://127.0.0.1:7890
```

---

## 配置优先级

统一 CLI 可读取 `--env-file` 指定的配置。独立脚本采用各自的参数和环境变量；例如 GitHub 的 `--token` 优先于进程环境中的 `GITHUB_TOKEN`。

---

## 安全建议

1. **不要提交凭据到 Git**
   - `.env` 文件已在 `.gitignore` 中
   - 使用 `ENV_TEMPLATE.txt` 作为模板

2. **定期轮换密钥**
   - API Key 建议每 3-6 个月更换
   - Cookie 过期后及时更新

3. **最小权限原则**
   - 只授予必要的权限
   - GitHub Token 公共搜索无需特殊权限

4. **监控使用量**
   - 定期检查 API 配额使用情况
   - 避免超出免费额度
