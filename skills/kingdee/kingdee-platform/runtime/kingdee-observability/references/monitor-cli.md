# Monitor 日志 CLI

脚本入口为 `scripts/monitor-logs.py`，示例路径相对本 Skill。

## 配置与会话

`--env` 选择环境，`--config` 可指定私有配置文件。配置提供 `base_url`、`username`、`password`，环境标记应与目标一致。POSIX 私有文件权限为 600。会话缓存默认保存在所选配置旁，用 `--session` 另选缓存，`--no-session` 只使用进程内会话。

新登录需要 [cryptography](../requirements.txt)。缺少时在独立 Python 环境按此清单安装，再用该解释器运行同一命令。离线分析与有效会话复用只需标准库。原有可选 OCR 依赖留在私有环境，可通过 `MONITOR_OCR_PYTHON` 指定其 Python 解释器。交互终端可用 `--captcha manual` 输入验证码。权限、配置或会话失败时按当前环境处理。

## 查询与监听

按[查询合同](query-contract.md)核对环境、范围、时间及总条数。替换示例中的 TraceId、时间及授权依据。`query` 与 `watch` 均传 `--scope` 和 `--approval-ref`。脚本按实参校验，不直接消费计划文件。

```sh
python scripts/monitor-logs.py query --env dev --scope 本次用例 --approval-ref 当前测试任务 --trace-id 0123456789abcdef --start 2026-01-01T09:00:00+08:00 --end 2026-01-01T09:02:00+08:00 --limit 20
python scripts/monitor-logs.py watch --env dev --scope 本次用例 --approval-ref 当前测试任务 --class-name 目标类 --duration 30 --interval 5 --max-total 20
```

- `--service`、`--class-name`、`--trace-id`、`--level` 等可收窄日志，事件日志用 `--source event --event-name 事件名`。其余筛选项见 `--help`。
- `query` 使用带时区的起止时间。日志精确到毫秒，事件到秒。DEV 最长 24 小时，按小时分窗。生产查询或监听最长一小时，最多 1000 条。
- `--limit` 限制每次请求和整次查询。查询另传正数 `--max-total` 时取两者较小值。监听用 `--max-total` 限累计读取量，未指定或为零时生产沿用 `--limit`，DEV 不设累计上限。DEV 持续监听按单次请求校验，显式累计条数作为停止条件。重叠窗口的重复行也占读取额度，输出会去重。
- `watch` 轮询已有日志，不会启用实体运行监控。须指定有效筛选。已授权 DEV 持续监听可用 `--duration 0`，按 Ctrl+C 结束。监听首次读取从可表示的时间边界开始，边界前的不足一个单位可能缺失。
- `--output` 只新建脱敏 JSONL 文件。达到上限、可能缺页、时间范围中没有匹配日志，分别如实记录。
