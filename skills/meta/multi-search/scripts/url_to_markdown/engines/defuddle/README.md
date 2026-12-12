# Defuddle 引擎

Defuddle 是 URL to Markdown 模块的备选引擎，在 Jina AI 失败时自动使用。

## 定位

- **首选引擎**: Jina AI Reader API
- **备选引擎**: Defuddle

Defuddle 作为本地运行的引擎，无速率限制，适合高频批量处理。

## 目录结构

```
engines/
├── defuddle/
│   ├── defuddle_cli.py    # Python CLI（独立使用）
│   └── README.md          # 本文档
├── defuddle-node/         # npm 依赖声明和版本锁
│   ├── package.json
│   └── package-lock.json
├── defuddle_runtime.py    # 查找、补齐并验证引擎
├── defuddle_engine.py     # 引擎适配器
└── jina_engine.py         # Jina 引擎适配器
```

## 使用方法

### 通过主模块（推荐）

```python
from scripts.url_to_markdown import UrlToMarkdown

# 自动模式 - 优先 Jina，失败时 Defuddle
client = UrlToMarkdown()
result = client.fetch("https://example.com")

# 仅使用 Defuddle
client = UrlToMarkdown(prefer_engine="defuddle", enable_fallback=False)
result = client.fetch("https://example.com")
```

### 直接使用 Defuddle 引擎

```python
from scripts.url_to_markdown.engines.defuddle_engine import DefuddleEngine

client = DefuddleEngine()
result = client.fetch(url="https://example.com")
```

### 独立 CLI

```bash
python scripts/url_to_markdown/engines/defuddle/defuddle_cli.py https://example.com
```

## 首次使用与离线复用

在有 Node.js 18+ 和 npm 的环境中直接运行提取命令即可。统一 CLI、独立脚本和 Python 客户端共用同一套运行包。入口先用本地 HTML 验证已有引擎能生成 Markdown。缺少 CLI 或所需依赖时，入口按 `defuddle-node/package-lock.json` 安装 Defuddle 0.10.0，验证成功后继续提取原文。[Defuddle 0.10.0 发布记录](https://github.com/kepano/defuddle/releases/tag/0.10.0)

自动安装使用用户缓存中的 `multi-search/defuddle/` 目录，按锁文件版本复用。npm 优先用本机已有包，首次缺包会从 registry 下载。npm 已缓存所需包时，离线也能补齐。并发首次调用共享同一份安装。

也可在 Skill 目录单独运行诊断。`defuddle_build` 项会返回通过本地正文提取验证的 CLI 路径。

```bash
python union_search_cli.py doctor --platforms defuddle --strict
```

## 参考

- [Defuddle GitHub](https://github.com/kepano/defuddle)
- [主 README](../../README.md)
