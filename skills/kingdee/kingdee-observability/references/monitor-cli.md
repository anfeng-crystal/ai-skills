# Monitor 日志 CLI

脚本入口为 `scripts/monitor-logs.py`，示例路径相对本 Skill。

## 配置与会话

`--env` 选择环境，`--config` 可指定私有配置文件。配置提供 `base_url`、`username`、`password`，环境标记应与目标一致。POSIX 私有文件权限为 600。会话缓存默认保存在所选配置旁，用 `--session` 另选缓存，`--no-session` 只使用进程内会话。

登录依赖 `cryptography`，原有可选 OCR 依赖留在私有环境，可通过 `MONITOR_OCR_PYTHON` 指定其 Python 解释器。交互终端可用 `--captcha manual` 输入验证码。权限、配置或会话失败时按当前环境处理。

## 查询与监听

先按查询合同确定环境、范围、时间及总条数，替换示例中的 TraceId、时间和授权依据，再运行。

```sh
python scripts/monitor-logs.py query --env dev --scope 本次用例 --approval-ref 当前测试任务 --trace-id 0123456789abcdef --start 2026-01-01T09:00:00+08:00 --end 2026-01-01T09:02:00+08:00 --limit 20
python scripts/monitor-logs.py watch --env dev --scope 本次用例 --approval-ref 当前测试任务 --class-name 目标类 --duration 30 --interval 5 --max-total 20
```

- `--service`、`--class-name`、`--trace-id`、`--level` 等可收窄日志，事件日志用 `--source event --event-name 事件名`。其余筛选项见 `--help`。
- `query` 需要带时区的起止时间，`watch` 需要筛选条件。生产查询或监听按合同限制在一小时内，总量最多 1000 条。已获授权的 DEV 持续监听可显式设 `--duration 0`，按 Ctrl+C 结束。
- `--output` 只新建脱敏 JSONL 文件。达到上限、可能缺页、时间范围中没有匹配日志，分别如实记录。
