---
name: kingdee-kcs-ops
description: "查金蝶 KCS 服务状态和副本，拟定或核验计划。只审回执时不发请求。按批准摘要执行重启、变更、验证与回滚。应用部署、日志与业务验收分别处理。"
---

# 金蝶 KCS 服务运维

> Cross-platform Agent Skill: use task-relative UTF-8 plans and the host Python launcher.

## 触发条件与计划输入

需要离线核对计划文件时查[本地计划输入](references/local-plan.md)。回执审阅直接使用已有材料。

只审回执时不发请求，不另设工具、命令或审批格式。按记录中的批准范围和验收条件，分列请求是否受理、本地记录是否成功、目标服务是否恢复。逐项说明依据和下一步，证据不足也须列出并标为未验证。

正式计划可在 `headers_from_env` 中引用环境变量名，凭据值不落盘。任何动作或字段改变后都要重新生成并核对摘要。只比较差异时保留原件，执行前仍核对完整计划及批准范围。

现场操作按[接口证据](references/verified-contracts.md)和[计划格式与命令](references/plan-contract.md)用 `scripts/kcs_ops.py`。只查状态时用只读计划执行 `inspect` 即可。内置证据仅覆盖状态与重启，其他接口可从已核实实现定位，须用官方文档或当前环境只读证据确认，缺依据报 `gate_failed`。

沿用工程已有 KCS 管理地址及协议，将生效的 `KCS_BASE_URL` 或工程脚本默认值填入计划的 `target.base_url`。支持 HTTP 和 HTTPS，Skill 不内置实际地址。

## 变更流程与审批门禁

- 重启前读同一服务的 `lstime`，将旧值写入最终计划。重启不能恢复原进程，明确说明后果。展示目标、动作、风险、验证、回滚或不可逆原因及 SHA-256。按用户批准的精确摘要执行 `apply-approved` 或 `rollback`，每次变更后用关联的只读 `verify` 核验。计划有改动再获批。

## 验证输出与失败处理

- 接口验收须请求获授权的真实环境，核对响应中的目标服务、HTTP 状态、业务码及所需字段，留存脱敏结果。离线样例和模拟响应只用于本地回归。未取得真实响应时，记录阻碍并标为未验证。
- 重启受理后，至少间隔一次轮询。同一服务同次响应需同时满足 HTTP 200、`errcode=0`、状态为 2、实际副本数 ≥ 期望副本数 > 0，且 `lstime` 晚于基线。副本数按数值比较。超时或本地记录失败时保留已有回执，先只读回查原服务，不能据此重放重启。服务恢复后，插件版本与业务结果由对应入口另验。
- 直连内网默认跳过 HTTPS 证书校验，按实际连接地址判断。设置 `KINGDEE_TLS_VERIFY=1`、`KINGDEE_CA_FILE` 或 `SSL_CERT_FILE` 可强制校验。拒绝重定向。业务认证凭据由环境变量注入，计划和脱敏结果限任务目录。查应用日志用 `kingdee-observability`，更新工程资源用 `kingdee-kddt`，部署与业务验收用 `kingdee-testing`。
