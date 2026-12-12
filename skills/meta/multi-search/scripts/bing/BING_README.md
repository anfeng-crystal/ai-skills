# Bing 搜索模块

从本 Skill 目录运行。免费入口按区域选择，国内版使用 `bing_cn_no_api.py`，国际版使用 `bing_int_no_api.py`。两个脚本均接受关键词、`--max-results`、`--proxy` 和 `--json`。

```bash
python scripts/bing/bing_cn_no_api.py "机器学习" --max-results 10 --json
python scripts/bing/bing_int_no_api.py "deep learning" --max-results 10
```

独立脚本依赖 `requests` 和 `lxml`。统一 CLI 可用 `platform bing_cn_direct` 或 `platform bing_int_direct` 调用相应免费入口。另行选择 SerpAPI 的任务使用 `bing_serpapi_search.py`，按其 `--help` 核对分页、地区和输出参数，需已配置 `SERPAPI_API_KEY` 且费用授权覆盖。
