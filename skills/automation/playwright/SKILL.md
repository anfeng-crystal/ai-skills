---
name: playwright
description: "用 Playwright 操作已知页面、截图、验证交互或写自动化测试。仅取文或核验网址用 web-access。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "playwright, browser, automation, screenshot, scraping"
---

# Playwright CLI

> Cross-platform Agent Skill · 用户指定的浏览器优先，其次复用宿主已有能力。

## 调用路由与命令行模式

选用终端 CLI 时从本 Skill 目录查 `node scripts/playwright_cli.mjs --help`。在任务目录用脚本绝对路径，沿用项目配置。[命令、会话和依赖](references/cli.md)适用于 Windows、macOS 和 Linux。

受限进程启动桌面浏览器前核对宿主能力。应用注册被拒或浏览器异常退出时，停止重复拉起相同进程。可用时由宿主复用已有会话，离线检查使用可用的独立无头运行时。分别说明离线结果和实际页面验证范围。

## 页面操作流程与失败恢复

1. 按请求和已审方案核对站点、对象及动作。复用登录态，命名会话每条命令沿用同一 `--session` 或会话环境变量。已有会话先查 `tab-list`，按单据和页面状态选对标签，再取 `snapshot`。保留其他标签的未保存输入。仅新会话用 `open`。审阅既有操作时以实际回执为准，保留原会话和标签。
2. 导航、切页、打开菜单或对话框后刷新 `snapshot`，按新引用操作。用 locator 或 `run-code` 前核实目标和状态。自动保存、提交、发送、上传和删除须有授权，批量还须明确筛选、数量及停止条件。
3. 触屏验收按目标尺寸启用移动视口和触控。切换、滚动和弹层开合后，比较根元素的 scrollWidth、clientWidth 与可见视口，检查画面边缘并实点关键控件。排查偏移时核对 visualViewport 和截图，保留裁切证据。
4. 进程正常退出只说明命令已结束，另查页面返回的 JSON 和业务结果。检查 CLI 的 JSON 结果时把 `--check` 放首位，如默认会话 `node scripts/playwright_cli.mjs --check snapshot`。写后从原单据、任务或产物只读回查。遇报错或超时，按对象和业务回执确认是否已生效。已生效就停止提交，只有确认未生效且授权仍覆盖重试才重做。

## 输出与会话清理

保护 Cookie、token 和认证文件。截图、PDF 和 trace 按约定保存，默认放 `output/playwright/`，敏感产物用用户指定的本地路径。仅清理本轮获准清理的文件、页面和会话。

- 表单、多标签页、等待、请求检查与排障见[工作流](references/workflows.md)。
- 写测试时复用项目配置、fixture、POM 和认证，可提取重复操作为 helper。代码、注释和提交署名沿用 `anfeng`，见[注释策略](references/comment-policy.md)。
