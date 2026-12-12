# Union Image Search - 多平台图片搜索

支持多平台图片搜索与下载。用统一入口 `python union_search_cli.py list --type images` 查看图片平台。

## 安装

```bash
python -m pip install pyimagedl==0.5.6
```

**注意**: 火山引擎平台需要配置 API Key:

```bash
# 在 .env 文件中添加
VOLCENGINE_API_KEY=your_api_key_here
```

## 支持的平台

**搜索引擎**: 百度、Bing、Google、360、搜狗、Yandex、Yahoo

**图库网站**: Pixabay、Pexels、Unsplash、Foodiesfeed

**动漫图片**: Danbooru、Gelbooru、Safebooru

**其他**: 花瓣网、火山引擎 (API-based)

## 使用示例

### 使用默认来源 Bing

默认只从 Bing 搜图。百度、360、Foodiesfeed 等须显式指定。Foodiesfeed 适合食物主题，Unsplash 的公开入口可能拒绝访问。遇到验证或拒绝应停止请求。

`volcengine` 保留为显式选项，只有现有授权覆盖费用/配额时使用；配置 API key 本身不表示费用授权。统一 CLI 的图片入口为 `union_search_cli.py image "query" --limit 10`；本脚本使用 `--num`。
```bash
python scripts/union_image_search/multi_platform_image_search.py "cute cats"
```

### 搜索指定平台
```bash
python scripts/union_image_search/multi_platform_image_search.py --keyword "sunset" --platforms baidu google pixabay --num 20

# 使用火山引擎 (需要 API Key)
python scripts/union_image_search/multi_platform_image_search.py --keyword "风景" --platforms volcengine --num 5
```

### 自定义输出目录
```bash
python scripts/union_image_search/multi_platform_image_search.py --keyword "flowers" --output ./my_images --num 50
```

### 列出所有平台
```bash
python scripts/union_image_search/multi_platform_image_search.py --list-platforms
```

## 主要参数

- `--keyword`: 搜索关键词（必需）
- `--platforms`: 指定平台列表（默认 `bing`。独立脚本在未传此参数时优先读取 `IMAGE_SEARCH_PLATFORMS`）
  - 可选平台: baidu, bing, google, i360, pixabay, yandex, sogou, yahoo, unsplash, gelbooru, safebooru, danbooru, pexels, huaban, foodiesfeed, volcengine
- `--num`: 每个平台的图片数量（默认 10，`<=0` 为不限量；火山引擎最多 5）
- `--output`: 输出目录（默认 `image_downloads`）
- `--threads`: 下载线程数（默认 5）
- `--no-metadata` 跳过每个平台的 `metadata.json`。
- `--json` 仅在标准输出写入一个 JSON 对象，进度写入标准错误。
- `--delay`: 平台间延迟秒数（默认 1.0）

## 输出结构

统一 CLI 和独立脚本的 `--json` 模式将汇总报告写入指定输出目录的 `responses/`，从 `saved_to` 读取确切路径。独立脚本的普通模式维持脚本目录下的 `responses/`。平台目录内的 `metadata.json` 给出实际文件路径，图片可能位于下级目录。结果中的 `found` 表示搜索命中数，`downloaded` 表示实际下载数。限制按平台分别计算。

## 平台特性

### 火山引擎 (Volcengine)

- **类型**: API-based (需要 API Key)
- **限制**: 最多 5 张图片/请求
- **特性**:
  - 支持尺寸过滤 (width_min, width_max, height_min, height_max)
  - 支持形状过滤 (横长方形、竖长方形、方形)
  - 高质量图片源
- **配置**: 需要在 `.env` 文件中设置 `VOLCENGINE_API_KEY`
- **获取 API Key**: https://console.volcengine.com/ask-echo/api-key
