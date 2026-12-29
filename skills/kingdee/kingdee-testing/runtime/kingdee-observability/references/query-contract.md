# 只读日志查询合同

已有文件直接离线分析。在线查询按实际来源解析项目别名，保留 TLS 校验。计划不用凭据、会话、请求头、数据库连接或内部 URL。授权覆盖的范围内连续查询。目标、过滤、时间、总条数或账号变化时重新核对授权。

## 计划与校验

在 Skill 根运行。下列 UTF-8 文件 `query.json` 只用于离线校验。

```json
{
  "mode": "dev-query",
  "scopeId": "slow-request",
  "targetRef": "dev-monitor",
  "queryType": "trace",
  "filters": {
    "traceId": "0123456789abcdef",
    "start": "2026-01-01T09:00:00+08:00",
    "end": "2026-01-01T09:02:00+08:00"
  },
  "maxRecords": 20,
  "redaction": true
}
```

- `scopeId` 标识任务范围，`targetRef` 是配置别名。开发测试用 `dev-query`，最多 5000 条。生产用 `prod-readonly`，须有单行 `approvalRef`，最多 1000 条，时间窗不超过 60 分钟。
- `trace` 需确切的 `traceId`。`time-window`、`service`、`exception`、`slow-sql` 均需起止时间。给出时间时成对使用带时区的 ISO 8601，可再按服务、级别、关键字收窄。[Monitor](monitor-cli.md) 对 Trace 查询也需要时间窗。

```sh
python scripts/validate_query_plan.py --input "query.json"
```

`contractDigest` 根据校验通过的原始计划计算 SHA-256，显示的 `plan` 已脱敏。不同账号可能显示相同，复核摘要应使用原计划。

## 采集与交付

按指定来源和核准实参取数。认证或权限失败、重定向、版本不支持或缺页时，说明中断位置，不自行切换账号、地址或查询方式。记录截断、时间戳和 Trace 缺口。保留原件，输出隐去个人标识、SQL 参数及内部地址。

```sh
python scripts/analyze_logs.py --input "logs.jsonl" --source-mode dev-query --output "report.json"
```

生产来源传 `--source-mode prod-readonly` 和 `--approval-ref`。已有 JSON 的单独脱敏见[离线入口](evidence-model.md#离线入口)。
