# Runtime Evidence Model

异常、SQL 签名及已知漏检的复核依据见[云端知识](https://chatgpt.com/space/page_ef4ccf12b8c881919ccc548f277fa6e4)；来源字段与未验证边界继续按本文保留。

## Normalized fields

The analyzer recognizes common variants of timestamp, trace/span IDs, parent span ID, service, logger, thread, level, duration, message, exception, SQL, and bind parameters. Missing fields remain unknown; do not infer them from array position except for deterministic display order.

Duration values must be finite and non-negative after conversion to milliseconds: numeric fields use milliseconds, and a complete decimal string may have an `ms` or `s` suffix; invalid values (including booleans) remain unknown unless an explicit `duration`/`elapsed`/`cost`/`took` message marker supplies a valid duration. The slow-SQL threshold must also be finite and non-negative.

这是本地 analyzer 的输入合同，不证明目标原始日志的单位。先核实原字段含义和单位，再映射到受支持字段；保留原始记录及转换依据。BuildTree、RPC、缓存汇总与 span 的比较按 [组件耗时与证据回指](component-timing-evidence.md) 处理，未支持的原生字段不能声称已被脚本解析。

## Categories

| Category | Evidence rule | Interpretation limit |
| --- | --- | --- |
| Exception | Exception field, text marker, Java stack, or ERROR/FATAL/SEVERE level | Collection membership alone does not prove an exception type |
| Slow SQL | SQL evidence with duration at or above threshold, or explicit slow-SQL marker | Report normalized SQL only |
| Possible N+1 | Same normalized SQL signature repeats in one trace at or above threshold | Repetition is a candidate, not proof of ORM behavior |
| Thread | Blocking, deadlock, rejection, saturation, or thread-pool marker | Correlate with timestamps and pool metrics |
| GC | Full GC, GC pause, allocation failure, or overhead marker | Correlate with latency; do not equate every pause with root cause |

This local analyzer defaults to 1000 ms for slow SQL and 3 repeats for possible N+1; these are diagnostic heuristics, not Kingdee product logging thresholds. Override only when the task defines a different threshold and report the chosen value.

Exception items retain the source level, redacted message and any explicit exception value. `classificationReasons` lists all matching collection rules: `error_level`, `exception_field`, `text_marker`, and `java_stack`; none invents an exception field or proves a root cause. `text_marker` retains the existing broad keyword heuristic. `java_stack` requires an Exception/Error/Throwable class header immediately followed by an indented Java `at` frame inside the same message (Java source line, Native Method or Unknown Source; optional JVM module/class-loader prefix). Preserve only its boolean match before redaction, since SQL redaction can flatten stack lines; emit only redacted text. A class-name mention, isolated frame or incomplete stack alone does not meet this new rule. Other stack formats remain unverified. Plain-text files still produce one event per nonempty line; adjacent records are never joined to infer a stack or Trace.

## SQL breakdown

```bash
python scripts/analyze_logs.py --input events.jsonl --sql-breakdown --output report.json
```

先确认每条记录代表一次 SQL 调用，耗时字段对应这次调用。排除重复采集后再判断频率。命令按原始 Trace 与脱敏 SQL 签名分组，输出指纹和输入记录序号。用 `firstSequence`、`longestSequence` 回看同一份输入，脱敏显示名或短指纹本身不能证明身份。无 Trace 的记录只计入 `sqlWithoutTraceCount`，仍参加独立慢查询检查。

按已知耗时合计 `knownDurationSumMs` 降序取前 100 组，`sqlGroupCount` 计全部组。对照 `timedCount` 和 `count` 判断覆盖率。全缺时合计为空，零耗时有效。求和溢出会提示并留空。并发、嵌套和采样会影响解读，累计值不能作为请求墙钟耗时或独占耗时。依据最长事件与调用位置继续核对循环、批量策略或执行计划，重复本身不足以判定 N+1 或缺少索引。

`--slow-sql-ms` 不会过滤分组。要找单次都低于阈值的重复 SQL，筛选 `count > 1`、`timedCount == count` 且 `longestMs < thresholds.slowSqlMs` 的组。若混有达到阈值、超过阈值或缺少计时的记录，不能把整组累计值当作阈值以下调用的合计。

## OpenAPI log source boundaries

For evidence from the OpenAPI API 日志 UI, first establish target version, logging level, retention and truncation from available task evidence. This source covers URLs containing `kapi`, not page login calls such as `api/login.do`; an absent login record here is not evidence that login never occurred. API duration and operation duration are separate millisecond fields; a recorded TraceId alone does not provide parent/child spans.

UI column labels are not a machine-export schema. Before using `analyze_logs.py`, map only verified export fields to supported names such as `traceId` and `durationMs`, preserve the original input, and state which duration was selected; do not assume every localized column name is a built-in alias.

The current official manual describes configurable retention (default 30 days) and a default 10000-character cutoff for large request/response text. V7.0.13 adds full text recording for private-cloud tenants through `api_fullPayloadLog`; do not assume older targets or existing exports contain complete payloads. Log gaps or truncation remain evidence limits. Read authorization does not authorize changing logging settings, retention, MC parameters, exporting additional sensitive data, or running cleanup.

Source: [API日志介绍](https://developer.kingdee.com/knowledge/specialDetail/226337046514476288?category=226337544983020032&id=263990262375226880&type=Knowledge&productLineId=29&lang=zh-CN), updated 2025-12-19 10:06; initial V5.0.001, full text option V7.0.13. Do not apply these OpenAPI defaults to all runtime, monitor, GC or ISC logs.

## Trace topology

- Build nodes from span IDs and parent span IDs.
- Mark a node with an absent parent as `missingParent`.
- Break cycles deterministically and report a warning.
- When span IDs are absent, retain ordered evidence but do not fabricate a causal tree.

## Confidence

- `confirmed`: directly present in source evidence.
- `correlated`: multiple independent observations align in one trace/time window.
- `hypothesis`: plausible explanation requiring another read-only check.

Always state data truncation, invalid lines, missing timestamps, missing parents, and timezone ambiguity.

## 离线入口

在 Skill 根用宿主 Python 读取 UTF-8 JSON、JSONL、NDJSON 或逐行文本。仅脱敏 JSON 时使用第二条命令。

```sh
python scripts/analyze_logs.py --input "trace.jsonl" --output "report.json"
python scripts/redact.py --input "event.json" --output "redacted.json"
```

Monitor 普通日志取 `message`，事件用 `detail` 补充缺失的消息。已有的 `instance` 或 `instanceId` 随证据和 Trace 节点保留。Monitor 已屏蔽的 SQL 无法据此还原签名。每类明细及 Trace 树各展示前 100 项，`summary` 仍按全部可解析记录计数，截断见 `warnings`。
