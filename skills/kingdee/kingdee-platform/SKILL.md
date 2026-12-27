---
name: kingdee-platform
description: "执行苍穹平台 CLI，查菜单、单据、模板和调度，导出、检查或回导元数据，传输 DTS、启用流程、查实例，管理 OpenAPI 登记、queryOpenApi 临时授权与增强型 Token 测试应用，回读结果及恢复状态。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, platform, metadata, menu, integration, schedule, openapi"
---

# 苍穹平台操作与回读
> Cross-platform Agent Skill · 脚本路径相对本 Skill，工作目录为目标业务工程。

## 触发条件与输入

需要执行指定的平台动作或查其结果时使用。先固定工程、环境、数据中心、对象和授权动作。已有同对象、同版本的有效回执可复用，状态可能变化时只回读缺口。业务验收交 `kingdee-testing`，只解释逻辑时由对应领域入口处理。

从工程目录用实际脚本路径运行 `python3 scripts/kingdee-platform.py --help` 或 `python3 scripts/kingdee-menu.py --help`。`--env dev` 或 `--env prod` 放在子命令前。沿用工程私有配置、`KINGDEE_PROJECT_ROOT`、现有会话和 `KINGDEE_TESTING_CACHE_DIR`。原 `kingdee-testing/scripts/` 下的 `kingdee-platform.py`、`kingdee-menu.py`、`kingdee-dev.py`、`kingdee-dev-menu.py` 仍可用。

## 命令选择流程

先查[命令范围](references/platform-cli.md#运行与取证)，再读本次动作的[参数与结果](references/platform-cli-manual.md)。安装不登录。仅在会话确需建立或恢复时查 `kingdee-cosmic-login`，用户指定已有浏览器会话时只复用该实例和身份。DEV 已登录当前任务空间时，按[浏览器复用说明](references/platform-cli-manual.md#浏览器兜底)把编号传给命令或本次子进程。先核对空间归属，串行交接，不重复登录或接管。

| 要执行的动作 | 取证与边界 |
| --- | --- |
| 菜单、单据和模板 | 查[菜单](references/platform-cli-manual.md#查询菜单)核对应用和父路径。按授权[导入与回读](references/platform-cli-manual.md#单据导入与回读)或处理[模板](references/platform-cli-manual.md#模板)，只查位置无需打开页面 |
| 集成云、服务流程、调度 | 按[对象与命令](references/platform-cli.md#命令索引)区分 DTS 导出、解析、回导、启用、运行及实例查询。查原因时不重放，映射和分支交 `kingdee-iscb-script`。查日志复用 `kingdee-observability` 的同一请求证据 |
| OpenAPI 登记、第三方应用 | [api-inspect](references/platform-cli-manual.md#openapi-登记核对) 只核登记。[api-app](references/platform-cli-manual.md#增强型-token-测试应用) 按授权核对或创建。临时登记和授权用 [api-catalog verify](references/platform-cli-manual.md#清单接口验证)，回读并确认恢复。已有权限只调 `queryOpenApi` 用 `kingdee-openapi-client`，开发服务端用 `kingdee-cosmic` |

## 元数据操作

分析包或编辑候选分别用 `kingdee-metadata-analyzer` 和 `kingdee-metadata-change`。复用同环境、同对象、同版本的有效包。缺件时首选纯 CLI，普通页面和独立 PC 布局用 `metadata export` 分别取原生 ZIP，用 `metadata inspect` 检查，获准后直接用 `metadata import` 导入并回读。首次核对入口时可用 `metadata session` 验证窗口。新环境先具备基础表单。已有环境用 [review-group](../kingdee-metadata-change/references/field-change-rules.md#实体与派生布局成组预检)交叉核对当前包和候选，按可行顺序导入。

仅当纯 CLI 确实未覆盖目标环境、包类型或动作时，才按[元数据命令与浏览器兜底](references/platform-cli-manual.md#元数据)切换。浏览器直达开发者平台的目标应用及功能分组，按 DOM 定位控件。权限拒绝、包校验失败或提交结果未明时先排查原步骤。业务首页用于按要求验收实际业务入口。

## 写入门禁与清理

写前核对目标、授权范围和恢复条件。请求超时先查原任务，版本冲突先停写。按[写入与超时恢复](references/platform-cli.md#写入与超时恢复)判断复用、重试与清理。

删除应用、实体或存储字段前，从原包留存库路由和表列映射。删除后逐项回读设计态与运行态，交 `kingdee-sql-and-data` 在授权内同步清理物理表或列并独立查库。仅移除模板、布局或控件时保留存储。

删除应用时，`DELETE_APP`、`ASYNC_LIST` 只刷新界面。若出现“应用删除结果”，查看详情并核对残留表单、脚本和单元测试。部分删除时查清引用及剩余范围，解除阻碍后才续办。仍有生效引用的表列不得先删。

## 输出与交接

给出环境、目标、动作、版本或请求标识、回执、回读差异和待办，敏感信息脱敏。保留 `needs_runtime_check` 等未决状态。只要求取包或回导时到约定动作结束，不追加业务操作。跨轮或压缩后按原标识接续，记录主责、已核步骤、未恢复项和仍缺的证据。
