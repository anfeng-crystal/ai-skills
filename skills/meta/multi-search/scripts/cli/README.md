# Unified CLI

## 依赖与平台

从 Skill 根目录执行。先复用可用的 Python 环境。缺少 Python 包时在隔离环境内运行 `python -m pip install -r requirements.txt`。有 uv 时也可用 `uv run --no-project --with-requirements requirements.txt python union_search_cli.py list --type images` 准备环境，把 `list --type images` 换成原命令参数继续。微信脚本需要根目录声明的 Node.js 依赖，缺件时按锁文件安装。Defuddle 独立恢复自身运行包。首次安装无需发起外部搜索。

- 平台脚本索引：[GitHub](../github/GITHUB_README.md)、[Reddit](../reddit/REDDIT_README.md)、[YouTube](../youtube/YOUTUBE_README.md)、[Twitter](../twitter/README.md)、[Zhihu](../zhihu/README.md)、[WeChat](../wechat/WECHAT_JS_README.md)。
- [独立图片脚本](../union_image_search/UNION_IMAGE_SEARCH_README.md)、[RSS 脚本](../rss_search/RSS_SEARCH_README.md)。
- 登录态/Cookie 复用：用 `web-access` 复用已授权会话。
- 凭据配置：[api_credentials.md](../../references/api_credentials.md)。
- 限流：[rate_limits.md](../../references/rate_limits.md)，平台差异：[platform_notes.md](../../references/platform_notes.md)。
- 排障：[troubleshooting.md](../../references/troubleshooting.md)，Google：[google_search_guide.md](../../references/google_search_guide.md)。

## 统一入口

```bash
python union_search_cli.py --help
```

也可直接运行：

```bash
python scripts/cli/main.py --help
```

## Commands

- `search`: 多平台聚合搜索
- `platform`: 单平台搜索
- `image`: 多平台图片搜索/下载
- `download`: 使用 yt-dlp 下载视频/音频（支持从搜索结果文件导入）
- `defuddle` 使用本地构建提取网页内容。
- `list`: 列出平台、分组和图片平台
- `doctor`: 环境变量和依赖检查

## Examples

```bash
python union_search_cli.py list --pretty
python union_search_cli.py defuddle "https://example.com" --json
python union_search_cli.py doctor --env-file .env --pretty
python union_search_cli.py search "LLM" --platforms github bing_cn_direct --limit 3 --pretty
python union_search_cli.py platform tavily "AI news" --limit 5 --pretty
python union_search_cli.py google "AI news" --limit 5 --pretty
python union_search_cli.py bing "AI news" --limit 5 --pretty
python union_search_cli.py bsearch "AI news" --limit 5 --pretty
python union_search_cli.py search "AI agent" --platforms youtube bilibili --limit 3 -o ./out/search.json --pretty
python union_search_cli.py image "cat" --limit 5 --output-dir ./search_output/images --pretty
python union_search_cli.py download "https://www.youtube.com/watch?v=dQw4w9WgXcQ" --max-height 1080 --output-dir ./downloads --pretty
python union_search_cli.py download "https://youtu.be/Zh9IscszDQg" --cookies-file /absolute/path/to/cookies.txt --restrict-filenames --continue-download --pretty
python union_search_cli.py download --from-file ./out/search.json --platforms youtube bilibili --select 1,2 --output-dir ./downloads --pretty
```

## Notes

- 默认输出为 `json`，可用 `--format markdown|text` 切换。
- `-o/--output` 使用同目录独有临时文件写入 UTF-8 后原子替换，成功时 stderr 输出目标绝对路径。目录创建、写入或替换发生 I/O 错误时，stderr 返回 JSON 错误信封（`CliRuntimeError`、退出码 `2`），`detail` 仅包含 `errno=EACCES` 等稳定代号（未知为 `errno=UNKNOWN`）；失败只尝试清理本次临时文件，不删除其他既存 `.tmp` 文件。清理也失败时可能留下临时文件，`detail` 追加 `; cleanup_errno=EACCES` 等代号，仍保留原写入错误和退出码。
- `search` 未指定 `--platforms`/`--group` 时使用 `no_api_key_fast`；默认来源为百度、必应中国、360。显式平台优先于分组。受限的公开来源保留在 `list --type platforms` 中，可用 `--platforms` 或 `platform` 单独指定，具体见[分组说明](../union_search/README.md)。`--group all` 等付费路由须已有费用/配额授权，凭据存在不代表授权。
- `search`、`platform` 和平台快捷命令的 `--limit` 必须为正整数，省略时使用平台默认值；`image --limit <=0` 和 `download --from-file --limit <=0` 保留不限量语义。
- `image` 默认只调用 Bing，`list --type images` 同时给出可选列表和 `default_image_platforms`；已获授权后可用 `--platforms volcengine` 显式选择。统一 CLI 总是显式传递其选定图片平台；独立图片脚本仍支持 `IMAGE_SEARCH_PLATFORMS` 配置。
- `search` 和 `image` 对重复指定的平台只调用一次，平台清单保留首次出现的顺序。结果条目去重另用 `search --deduplicate`。图片汇总路径见 `data.saved_to`，逐平台核对 `data.platforms` 的下载数与文件。
- `search`/`platform` 支持 `--fail-on-platform-error`，平台失败时退出 2。正常的零条结果仍会返回 `has_results=false` 和 `warning`，验收应核对实际条目。遇到验证页、限流或区域跳转应停止重试。
- `platform` 支持 `--param key=value` 透传参数给适配层。
- 单平台可直接使用平台名命令（例如 `google`, `bing`），等价于 `platform <name>`.
- `search` 返回中包含 `download_candidates`（稳定索引），可直接用于 `download --from-file --select`。`--platforms` 过滤保留原索引，`--select` 使用搜索输出中显示的编号，`--limit` 在过滤和选择后截断。
- `download` 依赖本机安装 `yt-dlp`；如需音视频合并/转音频，建议同时安装 `ffmpeg`。
- YouTube 403 时优先使用 `--cookies-file`；未显式传入时只读取 `YTDLP_COOKIES_FILE`，不再自动探测宿主目录下的 cookies 文件。
