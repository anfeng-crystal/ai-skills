# 计数和运行说明

- HTML 按源码顺序读取首个有效的 `data-source-count` 或 `data-record-count`。来源和生成时间可用非空 `data-source`、`data-generated-at` 或正文中的“来源：登记表”“生成时间：2026-12-12”。数量属性不能充当来源。
- CSV、TSV 首条记录是表头，引号内换行仍属同一条。JSON 使用顶层数组长度，或对象中一致的非负安全整数 `recordCount`、`_recordCount`。无声明时只认唯一记录数组，多个候选跳过比对，不取最大值。读取失败记 High，保留其他检查。
- Node.js 运行检查器。Playwright 用独立 Chromium 生成 1365×900 和 390×900 视口的全页初始截图。缺依赖时按项目锁文件恢复运行环境和匹配浏览器，重跑原命令。检查器本身不安装软件。已安装的浏览器可用 `--browser-channel chrome` 或 `--browser-path` 加可执行文件路径指定。命令行选择优先于环境变量。环境使用 `HTML_QUALITY_BROWSER_PATH`（兼容 `WEB_ACCESS_BROWSER_PATH`）或 `HTML_QUALITY_BROWSER_CHANNEL`，路径与通道互斥。
- `quality-report.json` 和 `quality-report.md` 记录状态、问题和本次截图。截图失败先区分启动权限、导航、布局和交互异常。只把已完成的检查写为实测。出现未捕获的页面异常时，按视口在隔离环境复现，避免复制包含数据的错误栈。
