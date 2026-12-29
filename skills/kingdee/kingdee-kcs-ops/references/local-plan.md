# 本地计划输入

正式变更、重启与回滚先用 [plan](plan-contract.md) 生成并核对完整计划。只有明确要求复核不含凭据引用的文件时才执行 `python3 scripts/review_plan.py "<本地计划.json>"`，可传 `--expected-sha256` 核对独立批准记录。该命令不连接集群。

- `schema_version: 1`；`target` 指明标签、仅保存在业务工程内的服务源站和环境；`contract_evidence` 写有依据的接口合同及脱敏出处。
- `actions` 必须有唯一 ID，带 `phase`、`risk`、`method`、`path`、`expect`。读阶段只允许 GET/HEAD；验证条件按计划的 `http_status`、字段期望或关系表达。
- 每项写操作要有实际可用的验证动作。变更需有回滚动作；仅在已说明不可逆原因时可留空，验证回滚本身也要有独立条件。
- 已确认的摘要由外部审批记录提供，不能拿修改后的文件自己生成摘要当二次确认。`invalid_plan` 表示输入无效。结构有效但包含非空 `headers_from_env` 时，文件复核命令返回 `ambient_credentials_not_supported` 和 `offline_policy`，不会取凭据。请用 [KCS 运维计划](plan-contract.md)处理变量引用。禁止删减字段后复用原摘要。

脚本核对结构、连接关系与摘要，不验证计划引用是否真的有授权、环境是否可达、服务是否健康。
