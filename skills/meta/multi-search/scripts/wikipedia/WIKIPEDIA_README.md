# Wikipedia 搜索模块

按标题或正文检索 Wikipedia 条目，返回标题、条目链接与匹配片段。

## 特点

- 无需 API 密钥
- 支持多语言
- 仅在显式指定 `wikipedia` 时访问，不随普通分组自动执行

## 使用方法

### 基本搜索

```bash
python scripts/wikipedia/wikipedia_search.py "Albert Einstein"
```

### 高级选项

```bash
# 中文搜索
python scripts/wikipedia/wikipedia_search.py "人工智能" -l zh

# 指定结果数
python scripts/wikipedia/wikipedia_search.py "Python programming" -m 5

# JSON 输出
python scripts/wikipedia/wikipedia_search.py "Machine learning" --json --pretty

# 使用代理
python scripts/wikipedia/wikipedia_search.py "search query" --proxy http://127.0.0.1:7890
```

## 参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `query` | 搜索关键词（必需） | - |
| `-l, --lang` | 语言代码 | en |
| `-m, --max-results` | 最大结果数 | 10 |
| `--proxy` | 代理地址 | 无 |
| `--json` | JSON 格式输出 | False |
| `--pretty` | 格式化 JSON | False |

## 环境变量

```bash
# 可选代理
WIKIPEDIA_PROXY=http://127.0.0.1:7890
# 填写可公开的联系网址或邮箱，随 User-Agent 发送
WIKIPEDIA_CONTACT=
```

## 语言代码

- `en` - 英语
- `zh` - 中文
- `es` - 西班牙语
- `fr` - 法语
- `de` - 德语
- `ja` - 日语
- `ru` - 俄语
- `ar` - 阿拉伯语

## 技术细节

- 使用 [MediaWiki Action API](https://www.mediawiki.org/wiki/API:Search) 的 `list=search` 和 `srprop=snippet`，不额外下载全文。
- 按 [Wikimedia 客户端标识规范](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy)设置 `WIKIPEDIA_CONTACT`。只填经授权公开的项目联系网址或邮箱，不填密钥。脚本标识为 `MultiSearchBot`，不会从账号或 Git 配置提取联系方式。
- HTTP 429 会报告服务端提供的 `Retry-After`，不自动重试。接口返回错误或结果格式不完整时会明确失败。

## 依赖

```bash
pip install requests python-dotenv
```
