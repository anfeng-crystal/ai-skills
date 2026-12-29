---
name: kingdee-security-review
description: "防御性审查苍穹代码、OpenAPI 鉴权、MCP 租户、组织与角色的生效权限，核实风险、授权边界并脱敏报告。普通业务缺数、登录和客户端发现除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, security, audit, openapi, poc"
---

# Kingdee Security Review

> Cross-platform Agent Skill · 从本 Skill 根运行 Python 3 标准库脚本，输入输出使用 UTF-8。

## 触发条件与审阅模式

默认用 `audit` 在本地只读核查所给源码、差异、配置摘录、元数据或报告。只需定位登录或业务缺数时，先核对会话或领域过滤依据。明确要求审查风险或有效权限时，权限审阅以主体、组织、动作和生效范围为单位。已有材料足够时直接给证据及最小整改建议，不扩展到在线探测。给出网址、环境名、旧验证记录或社区文章都不构成联网授权。普通插件开发和排障用 `kingdee-cosmic`，签名用 `kingdee-sdk-helper`，仅客户端调用、参数或工具发现用 `kingdee-openapi-client`。不用旧图组件，不自动提交 DMP 缺陷或写外部审计系统。

仅当任务需要接触运行服务时，先查[模式](references/modes.md)和[目标范围](references/target-scope.md)。静态证据可以独立审阅，缺授权或范围的现场步骤标为 `blocked by scope`。

- `audit-readonly` 须有精确目标、已知环境、授权依据、允许的端点、请求上限和超时。确认业务语义只读，生产只读合同齐备后无需重复确认。登录变更、保存、授权、发布和重置均超出只读范围。
- `verify` 和 `redteam-lite` 沿用[验证限制](references/poc-policy.md)。先用 `scripts/scope_check.py` 做范围检查，复核授权对象、动作、限制和停止条件。脚本允许、计划预览、连通性以及 HTTP 成功均不能证明已获授权或业务结论成立。保留默认预览和执行前复核，限制在批准的目标与路径，不跟随重定向扩大范围。
- 生产主动验证默认拒绝。任何例外均须有明确的生产授权、精确目标、范围、时间窗、允许类型和禁止动作，并遵守平台限制。范围未知不执行。遇到认证失败、异常错误、限流、敏感数据暴露或用户取消即停止。

## 审阅取证流程

| 问题 | 依据与判断 |
|---|---|
| 外部报告、社区文章、旧版本线索 | 按[证据来源](references/evidence-sources.md)核对版本与前提，记录与目标证据的差异。只有历史材料时保留候选状态。 |
| 页面、操作、插件挂载 | 用 `kingdee-metadata-analyzer` 的[元数据证据](references/metadata-security-scope.md)核对表单、控件、插件与来源。仅有类名不能证明入口已挂载。 |
| OpenAPI | 按[接口审查](references/openapi-audit.md)核对入口、处理方法、参数、鉴权和过滤链，区分应用授权与代理用户业务权限。入口证据不全且无独立运行证据时标明“入口点未确认”，等级至多 Low。 |
| MCP 注册、迁移或租户隔离 | 按[MCP 范围](references/mcp-registration-scope.md)区分注册状态、客户端实际发现、应用授权和用户权限。审阅不执行下架、重置或导入。 |
| 批量角色或功能权限 | 参照[批量权限证据](references/security-controls.md#批量权限证据)，按组织核对保存前后的用户角色关系、有效权限记录及其他授权路径。区分个人关系和共享角色的功能，按实际保存的差异判断影响范围。删除一条关系不足以确认最终权限消失。 |
| 其他代码风险 | 查[安全控制](references/security-controls.md)，记录输入来源、调用链、敏感操作、过滤或权限控制、开关、反证与缺口。 |

## 报告输出与脱敏门禁

用中文先给结论、模式与脱敏范围，再按严重度列出证据位置、权限边界、影响、修复建议与剩余风险。区分仅有线索、静态确认、只读确认、动态验证、未复现、范围受限和待人工确认。未执行不能写成未复现。

凭据、Cookie、令牌、租户、账套、会话、敏感响应头和原始报文不进入对话、预览或报告。仅在用户明确指定来源与用途时才从浏览器、历史、环境或配置取凭据。原始证据只可在单独获批的目的地留存。

有审阅范围清单时，先对照脱敏发现[逐条核对目标、组织、主体和动作](references/reporting.md#核对报告范围)。需要结构化交付时，按[报告输入与脱敏](references/reporting.md)准备本地 JSON。用 `evidenceSummary` 写脱敏结论，旧 `evidence` 仅展示源码位置。核对报告后再交付，省略 `--output` 仅输出到终端。

```bash
python3 scripts/report_writer.py --input "findings.json" --output "review.md"
```
