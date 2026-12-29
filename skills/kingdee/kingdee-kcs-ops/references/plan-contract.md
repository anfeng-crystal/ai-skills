# KCS Plan Contract

Response redaction and failure-audit evidence are recorded in the [cloud knowledge entry](https://chatgpt.com/space/page_b8467f7dcbf08191a655cb3ec1affbaf). The local contract below remains the execution reference when that entry is unavailable.

## 草案字段

计划使用 UTF-8 JSON，`schema_version` 为整数 1。下例给出只读草案。正式计划另有 `plan_sha256`，按排除该字段的规范化 JSON 计算。

| 字段 | 取值 |
| --- | --- |
| `target` | `label`、只含 HTTP 或 HTTPS 源地址的 `base_url`、`environment`（`dev`、`test`、`prod`、`unknown`） |
| `contract_evidence` | `kind`（`official-primary`、`local-observed`、`current-session-capture`）、非敏感 `reference`，可选 `verified_at` |
| `actions` | 按执行顺序排列，每个 `id` 唯一。可选 `description` 写动作目的 |

计划中的 `target.base_url` 沿用目标工程的生效地址。以已核实的两个 DEV 工程为例，一个从 `.env` 的 `KCS_BASE_URL` 取 HTTP 地址，另一个沿用工程 `scripts` 目录下 `restart-mservice.mjs` 的 `DEFAULTS.baseUrl` HTTPS 地址。服务、区和集群分别取同一工程的 `KCS_SERVICE_ID`、`KCS_ZONE_ID`、`KCS_CLUSTER_ID`。客户端只读计划中的地址，不自动加载工程 `.env`。

## 动作

- `inspect`、`verify` 用 `read-only` 和 GET/HEAD。`apply`、`rollback` 用 `write` 或 `destructive` 和 POST/PUT/PATCH/DELETE，均用非空 `verify_actions` 引用只读验证。每个 `apply` 用 `rollback_action` 引用补偿动作，无法补偿时填 `irreversible_reason`。
- `path` 以 `/kcs/` 开头。查询参数单列 `query`，值为标量或标量数组。固定非敏感头用 `headers`。认证只写 `headers_from_env` 的环境变量名，不把凭据放入查询或正文。写请求的 `encoding` 选 `none`、`json` 或 `form`，`body` 与编码匹配。
- `expect.http_status` 必填，列出允许的状态码。`json_equals` 按点路径匹配。`json_relations` 是数组，逐项给 `left`、`op` 及 `right` 字面值或 `right_path`。支持 `==`、`!=`、`>`、`>=`、`<`、`<=`。见[重启验证](verified-contracts.md)。
- `response_policy` 默认 `summary`，要查看脱敏记录时选 `sanitized-json`。

## 只读草案

```json
{
  "schema_version": 1,
  "target": {
    "label": "approved-target-label",
    "base_url": "https://kcs.example.invalid",
    "environment": "test"
  },
  "contract_evidence": {
    "kind": "local-observed",
    "reference": "task evidence identifier",
    "verified_at": "2026-07-26T00:00:00Z"
  },
  "actions": [
    {
      "id": "status",
      "phase": "inspect",
      "risk": "read-only",
      "method": "GET",
      "path": "/kcs/ajax/service/list_by_ids",
      "query": {"zid": "2", "cid": "1685", "ids": "[3]"},
      "headers_from_env": {"Cookie": "KCS_TASK_COOKIE"},
      "expect": {
        "http_status": [200],
        "json_equals": {"errcode": 0},
        "json_relations": [{"left": "data.0.status", "op": "!=", "right": null}]
      },
      "response_policy": "sanitized-json"
    }
  ]
}
```

生成计划前替换示例目标、证据和资源标识。KCS 客户端直连计划目标，不跟随重定向。直连私网和回环地址时默认跳过 HTTPS 证书校验，其他地址默认校验。用 `KINGDEE_TLS_VERIFY=1` 启用默认信任库，或用 `KINGDEE_CA_FILE`、`SSL_CERT_FILE` 指定可信文件，校验失败即停止。HTTP 不加密。两种协议均沿用工程业务认证。该设置仅作用于 KCS 请求，不更改系统信任配置或其他客户端。

`plan` 只在本地规范化和计算摘要，不核实接口来源、批准人的身份或重启判据。变更和回滚都要传相同的已批准摘要及本任务授权引用。客户端拒绝重定向，计划和结果按 `--task-root` 解析并原子写入。

## 命令示例

从 Skill 根运行，按宿主选择 `python` 或 `py -3`。按需选用各条命令。只读草案没有写入和回滚动作。

```sh
python scripts/kcs_ops.py plan --draft "<task-root>/kcs-draft.json" --output "<task-root>/.kcs-ops/plan.json" --task-root "<task-root>"
python scripts/kcs_ops.py inspect --plan "<task-root>/.kcs-ops/plan.json" --task-root "<task-root>"
python scripts/kcs_ops.py apply-approved --plan "<task-root>/.kcs-ops/plan.json" --task-root "<task-root>" --expected-sha256 "<sha256>" --approval-id "<task-approval-ref>"
python scripts/kcs_ops.py verify --plan "<task-root>/.kcs-ops/plan.json" --task-root "<task-root>"
python scripts/kcs_ops.py rollback --plan "<task-root>/.kcs-ops/plan.json" --task-root "<task-root>" --expected-sha256 "<sha256>" --approval-id "<task-approval-ref>"
```

同阶段默认执行全部动作。用 `--action ID` 指定一个或多个动作，逐个重复该参数。用 `--result FILE` 留存脱敏结果，每个阶段另选文件。结果写入失败时从标准错误取回 `completed` 和 `result_error`。`failed_action` 标识未能确认成功的动作，可能已经到达服务端。

非 JSON 仅输出长度与摘要。声明为 JSON 的非空响应必须能解析，`summary` 也校验期望值。超出数值、递归或 100 层容器限制，或脱敏结果无法编码为 UTF-8 时返回失败。
