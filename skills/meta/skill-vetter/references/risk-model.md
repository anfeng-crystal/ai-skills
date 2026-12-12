# 静态风险与人工处置

`recommendation` 由最高有效等级决定。保留扫描结果和人工复核结论，说明差异。

| 等级 | 典型证据 | 机器建议 |
|---|---|---|
| `critical` | 强制回滚、递归清理、远程脚本管道执行 | `block` |
| `high` | 管理员启动、文件删除接口、命令执行、宿主目录、链接和强制复制线索、限定的禁止性示例 | `review_needed` |
| `medium` | 联网安装、数据库、硬编码路径、凭据提示、多个入口、未扫描内容 | `review_needed` |
| `low` 或无命中 | 额外 README 等说明材料 | `allow` |

## 区分示例和实际步骤

仅以下两种位置可以把整行明确禁止的裸命令记为 `high`。例子包括“禁止执行 rm -rf”和“Never run git reset --hard”。保留 `context=prohibited_example`、`originalSeverity=critical` 和原文件行号。严格模式仍退出 2。

- 可解析的 `validation-report.json` 中独占一行的 `message`、`reason`、`description`、`note` 或 `detail` 文本字段。
- `references/` 下普通 Markdown 的非代码段落或列表，排除 SKILL、README、AGENTS 和 CLAUDE 入口文件。

只识别有限的中英文禁止语和裸命令形式。带操作目标、附加指令、可执行字段、脚本、代码围栏、无效 JSON 和不明确的上下文保留原等级。任一其他 `critical` 继续阻断。即便已标示例，也要检查是否有调用方会取用该字段、另有实际脚本或默认执行分支。

## 覆盖边界

扫描器按 UTF-8 文本逐行匹配。别名、跨行拼接、动态分发和非标准语法可能遗漏，注释与非默认分支可能命中。普通模式的 `match` 可含本地片段，位置摘要仅为未扫描项保留 `coverageReason` 代号。单文件超过 256 KiB、二进制或不支持的类型需另行审阅。静态扫描无法确认供应链信誉、运行时权限或真实外发内容。
