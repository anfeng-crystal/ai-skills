# Runtime Execution Contract

直接 HTTP 探测使用下表及 `run_dev_probe.py`。使用平台 CLI 时按本页末尾的操作范围执行。

直连私网或回环地址的 HTTPS 请求默认不校验证书。判断依据是连接对端，和任务模式、环境名称无关。需要校验时设 `KINGDEE_TLS_VERIFY=1`，也可用 `KINGDEE_CA_FILE` 指定可信 PEM。证书错误不降级重试。授权范围、方法和重定向限制仍然生效。

## Contract fields

Use the non-secret scope supplied with the task.

Assemble them from the current user request, project configuration, and configured connector. A URL, route, or alias may be resolved through read-only configuration discovery after environment, object, action, and scope authorization are explicit; do not ask the user to repeat discoverable technical values. Credential availability is not authorization.

| Field | Requirement |
| --- | --- |
| `mode` | `local`, `dev-test`, `prod-readonly`, or `approved-write` |
| `scope_id` | Stable identifier for this task and target scope |
| `target_alias` | Non-secret environment name; do not persist an internal host if an alias suffices |
| `url` | Exact request URL supplied or configured for this task |
| `method` | Exact HTTP method; read-only modes allow only GET/HEAD/OPTIONS |
| `path_prefix` | Required for `approved-write`; request path must remain below it |
| `approval_ref` | Required for `prod-readonly` and `approved-write` |
| `payload_source` | Required for writes; explicit file or generated task payload, never an inferred payload |
| `request_limit` | Default 1; increase only when the approved task states a bound |
| `expected_evidence` | Status, response field, log marker, or business assertion to verify |
| `rollback` | Required for writes; exact compensating action or statement that the operation is inherently reversible |

## Mode gates

- `local`: keep network probes on loopback. Use Gradle or a harness for repository behavior.
- `dev-test`: require an explicit dev/test target and scope id. Keep requests read-only unless the task switches to `approved-write`.
- `prod-readonly`: require explicit production authorization and bounded evidence. Never infer write permission from read permission.
- `approved-write`: require an exact method and allowed path prefix. One approved contract covers its listed steps; do not ask again inside the contract.

Stop when redirects, discovered endpoints, authentication retries, generated payloads, or cleanup would leave the approved target, method, path, record set, or request limit.

## Credentials and evidence

- Prefer configured task credentials through environment-backed headers or the current approved connector.
- Keep credential values in process memory only. Do not place them in command output, JSON reports, screenshots, fixtures, source, or shell examples.
- Redact response headers and body previews before printing or saving.
- Record auth/permission failure as evidence; do not blindly retry with different accounts or sources.

## 平台 CLI

- 数据库回读使用目标环境已核实的路由，原生表单使用同一数据中心的会话。按指定的业务键、实例或任务号比对实际结果。
- 原生表单可能用 POST 加载页面。只读场景只运行已确认仅加载或回读的操作；直接 HTTP 探测仍使用上表的方法限制。自定义脚本、SQL、规则测试和外部数据源按实际调用判断副作用。
- 触发、写入和清理沿用 `approved-write`，按[写入与超时恢复](../runtime/kingdee-platform/references/platform-cli.md#写入与超时恢复)限定范围、留存标识及回读。
- 平台动作按[命令支持范围](../runtime/kingdee-platform/references/platform-cli.md)和任务授权执行。页面交互使用[页面执行范围](ui-execution-contract.md)。
