# Playwright CLI 工作流

先按[命令参考](cli.md)定义 `pwcli`，或直接运行包装器。示例各自独立，引用取自当前快照。选定任务目录后保持不变，例如 `output/playwright/<label>/`。使用未占用的会话名，或按任务明确复用原会话。

## 新会话和已有页面

```bash
pwcli --session research open https://example.com/app
pwcli --session research snapshot
```

已经打开的页面从 `tab-list` 开始。当前 CLI 会替换同名会话，已有会话不要再次 `open`。切换或新开标签页后重新取引用。

```bash
pwcli --session research tab-list
pwcli --session research tab-select 0
pwcli --session research snapshot
pwcli --session research tab-new https://example.com/help
pwcli --session research snapshot
pwcli --session research tab-select 0
pwcli --session research snapshot
```

## 表单与结果

先核实是否自动保存。只读任务不填会触发写入的字段，不在命令行放密码或令牌。下例假设已获准填写并提交指定记录，且确认提交按钮仍对应 `e3`。

```bash
pwcli --check --session research fill e1 "Display name"
pwcli --session research snapshot
pwcli --check --session research click e3
pwcli --session research snapshot
```

等待页面上已确认的结果标志，再读取状态。以下示例使用同一默认会话。

```bash
pwcli run-code "async page => page.locator('[data-testid=results]').waitFor({ state: 'visible', timeout: 10000 })"
pwcli snapshot
pwcli eval "document.title"
pwcli eval "el => el.textContent" e12
```

## 请求、截图和 trace

复现后查看请求列表和控制台。只在授权范围内读取请求详情，避免记录敏感请求头或正文。

```bash
pwcli console warning
pwcli requests
pwcli screenshot --filename=query.png
```

需要 trace 时，先确认采集范围，在操作前启动并在完成后停止。检查输出路径与内容。

```bash
pwcli tracing-start
# 执行已授权的操作
pwcli tracing-stop
```

## 项目配置

CLI 默认读取工作目录的 `.playwright/cli.config.json`。其他路径在 `open` 时加 `--config=<path>`。下例使用已安装的无头 Chromium。用户指定其他浏览器时沿用其选择。

```json
{
  "browser": {
    "browserName": "chromium",
    "launchOptions": { "headless": true },
    "contextOptions": { "viewport": { "width": 1280, "height": 720 } }
  }
}
```

编写测试前先检查 `playwright.config.*`、现有认证、fixture、页面对象、选择器和工具函数。优先扩展项目已有实现。

## 排障

- 快照空白或引用失效时核实 URL、页面加载、标签页和登录态，再取快照。截图按需使用 `--full-page`，用户要求可见操作时才使用 `--headed`。
- 点击无反应时先查页面、业务结果及请求，再查遮挡与定位。副作用不明时保留现场，不重复提交。
- 登录失效时按授权恢复当前任务的登录态，保护 storage state。依赖缺失看[命令参考](cli.md)。
