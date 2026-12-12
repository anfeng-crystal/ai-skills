---
name: playwright
description: "用 Playwright 操作已知页面、截图、验证交互或编写自动化测试。单纯取文或核验网址用 web-access。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "playwright, browser, automation, screenshot, scraping"
---

# Playwright CLI

> Cross-platform Agent Skill · 用户指定的浏览器优先，其次复用宿主已有能力。

## 调用路由与命令行模式

使用终端时从本 Skill 目录运行 `node scripts/playwright_cli.mjs --help`。从其他工作目录调用时使用脚本绝对路径。[命令、会话和依赖](references/cli.md)适用于 Windows、macOS 和 Linux。

## 页面操作流程与失败恢复

1. 按当前请求与已审核计划确定站点、对象和动作。复用任务登录态，已有会话先查 `tab-list` 和 `snapshot`。仅新会话用 `open`，同名重开会替换原会话。
2. 导航、切换标签页或打开菜单和对话框后刷新 `snapshot`，按当前引用操作。用 locator 或 `run-code` 前核实目标和页面状态。自动保存、提交、发送、上传与删除须在授权范围内，批量执行还须明确筛选、数量和停止条件。
3. 核实页面结果和产物。自动化可用 `node scripts/playwright_cli.mjs --check snapshot` 识别 CLI 返回的操作错误。失败或超时后先查业务状态，确认前次未生效才重试写入。

## 输出与会话清理

保护 Cookie、token 和认证状态文件。截图、PDF 和 trace 按约定保存，默认放在 `output/playwright/`，敏感产物用用户指定的本地路径。仅清理本轮获准清理的文件、页面和会话。

- 表单、多标签页、等待、请求检查与排障见[工作流](references/workflows.md)。
- 需要测试代码时复用项目配置、fixture、POM 和认证方案，重复操作可提取为 helper。代码、注释及提交署名沿用 `anfeng`，见[注释策略](references/comment-policy.md)。
