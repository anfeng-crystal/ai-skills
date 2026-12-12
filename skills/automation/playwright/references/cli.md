# Playwright CLI Reference

从任务目录调用脚本绝对路径。`<active-root>` 代表包含 `scripts/npm-deps.mjs` 和 `skills/` 的仓库根目录。独立安装时使用实际 Skill 目录中的脚本。

```bash
node <active-root>/scripts/npm-deps.mjs check
node <active-root>/skills/automation/playwright/scripts/playwright_cli.mjs --help
node <active-root>/skills/automation/playwright/scripts/playwright_cli.mjs open https://example.com
node <active-root>/skills/automation/playwright/scripts/playwright_cli.mjs snapshot
```

包装器优先使用本地 CLI，缺入口时用 npx 获取指定版本。命令执行失败后不会改用另一个入口重放。仓库缺包时运行 `node <active-root>/scripts/npm-deps.mjs install`，然后复查 `--help`。只有所选浏览器缺件时才安装对应组件。例如使用无头 Chromium 时运行以下命令，随后继续原任务。

```bash
node <active-root>/skills/automation/playwright/scripts/playwright_cli.mjs install-browser chromium --only-shell
```

安装浏览器时无需传会话参数。浏览器选择与配置见[工作流](workflows.md)。

Optional cross-platform helpers (functions, not shell aliases):

```sh
pwcli() { node "<active-root>/skills/automation/playwright/scripts/playwright_cli.mjs" "$@"; }
pwcli open https://example.com
```

```powershell
function pwcli { node "<active-root>\skills\automation\playwright\scripts\playwright_cli.mjs" @args }
pwcli open https://example.com
```

Replace `<active-root>` before running the helper. The Node wrapper handles `npx.cmd` on Windows.

## 操作结果

`--check` 是包装器的首个参数，适用于返回 JSON 的页面命令。它保留原始 JSON，CLI 退出 0 但返回 `isError: true` 或响应无法解析时返回 1。原有非零退出码保持不变。不要与 `--raw` 或浏览器安装混用。默认模式保留上游退出行为。业务是否生效仍需核对页面或请求。

```bash
pwcli --check --session research snapshot
pwcli --check --session research requests
```

## Core

```bash
pwcli open https://example.com
pwcli snapshot
pwcli click e3
pwcli dblclick e7
pwcli type "search terms"
pwcli press Enter
pwcli fill e5 "user@example.com"
pwcli drag e2 e8
pwcli hover e4
pwcli select e9 "option-value"
pwcli upload ./document.pdf
pwcli check e12
pwcli uncheck e12
pwcli eval "document.title"
pwcli eval "el => el.textContent" e5
pwcli dialog-accept
pwcli dialog-accept "confirmation text"
pwcli dialog-dismiss
pwcli resize 1920 1080
pwcli close
```

Use the Playwright CLI subcommand `pwcli find`, not the operating-system `find` command:

```bash
pwcli find "Sign in"
pwcli find --regex "Sign (in|up)"
pwcli find --regex "/sign (in|up)/i"
```

Video action annotations are available in the current Playwright CLI:

```bash
pwcli video-show-actions --duration=600 --position=top-right
pwcli video-hide-actions
```

## Navigation

```bash
pwcli go-back
pwcli go-forward
pwcli reload
```

## Keyboard

```bash
pwcli press Enter
pwcli press ArrowDown
pwcli keydown Shift
pwcli keyup Shift
```

## Mouse

```bash
pwcli mousemove 150 300
pwcli mousedown
pwcli mousedown right
pwcli mouseup
pwcli mouseup right
pwcli mousewheel 0 100
```

## Save as

```bash
pwcli screenshot                 # confirm local path/privacy before saving
pwcli screenshot e5              # confirm local path/privacy before saving
pwcli pdf                         # confirm local path/privacy before saving
```

## Tabs

```bash
pwcli tab-list
pwcli tab-new
pwcli tab-new https://example.com/page
pwcli tab-close
pwcli tab-close 2
pwcli tab-select 0
```

Keep the selected tab explicit when working across pages:

```bash
pwcli --session research open https://example.com
pwcli --session research tab-new https://example.com/docs
pwcli --session research tab-list
pwcli --session research tab-select 1
pwcli --session research snapshot
pwcli --session research tab-select 0
pwcli --session research snapshot
```

`--session` applies to that invocation only. Repeat it on each command, or set `PLAYWRIGHT_CLI_SESSION` for the shell as shown below.

## DevTools

```bash
pwcli console
pwcli console warning
pwcli requests
pwcli run-code "async page => page.waitForTimeout(1000)"
pwcli tracing-start
pwcli tracing-stop
```

Wait for an element with the current CLI's `run-code` command:

```bash
pwcli run-code "async page => page.locator('[data-testid=results]').waitFor({ state: 'visible', timeout: 10000 })"
pwcli snapshot
```

## Sessions

Prefer `--session` to isolate work:

```bash
pwcli --session todo open https://demo.playwright.dev/todomvc
pwcli --session todo snapshot
```

The session environment variable is also available in both shells:

```sh
export PLAYWRIGHT_CLI_SESSION=todo
pwcli open https://demo.playwright.dev/todomvc
```

```powershell
$env:PLAYWRIGHT_CLI_SESSION = "todo"
pwcli open https://demo.playwright.dev/todomvc
```

Equivalent explicit form:

```bash
pwcli --session todo open https://demo.playwright.dev/todomvc
```

Do not use POSIX `export` in PowerShell.
