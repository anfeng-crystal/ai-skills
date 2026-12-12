---
name: kingdee-kcs-ops
description: "查金蝶 KCS 控制台服务状态与副本数，拟定或核验重启、变更和回滚计划，按批准摘要执行。容器业务日志和页面验收另行处理。"
---

# 金蝶 KCS 服务运维

> Cross-platform Agent Skill: use task-relative UTF-8 plans and the host Python launcher.

## 触发条件与计划输入

按[接口证据](references/verified-contracts.md)和[计划格式与命令](references/plan-contract.md)用 `scripts/kcs_ops.py` 操作。只查状态时生成只读计划，执行 `inspect` 即可。内置证据仅覆盖状态与重启，其他接口可从已核实实现定位，须用官方文档或当前环境只读证据确认，缺依据报 `gate_failed`。

沿用工程已有 KCS 管理地址及协议，将生效的 `KCS_BASE_URL` 或工程脚本默认值填入计划的 `target.base_url`。支持 HTTP 和 HTTPS，Skill 不内置实际地址。

## 变更流程与审批门禁

- 重启前读同一服务的 `lstime`，将旧值写入最终计划。重启不能恢复原进程，明确说明后果。展示目标、动作、风险、验证、回滚或不可逆原因及 SHA-256。按用户批准的精确摘要执行 `apply-approved` 或 `rollback`，每次变更后用关联的只读 `verify` 核验。计划有改动再获批。

## 验证输出与失败处理

- 接口验收须请求获授权的真实环境，核对响应中的目标服务、HTTP 状态、业务码及所需字段，留存脱敏结果。离线样例和模拟响应只用于本地回归。未取得真实响应时，记录阻碍并标为未验证。
- 重启受理后，至少间隔一次轮询，核对同一服务返回 HTTP 200、`errcode=0`、状态为 2、实际副本数 ≥ 期望副本数 > 0，且 `lstime` 晚于基线。超时或失败先保留记录、只读回查，避免重放。
- KCS 客户端对配置的 HTTPS 地址统一跳过证书链和主机名校验，拒绝重定向。业务认证凭据由环境变量注入，计划和脱敏结果限任务目录。查应用日志用 `kingdee-observability`，更新工程资源用 `kingdee-kddt`，部署与业务验收用 `kingdee-testing`。
