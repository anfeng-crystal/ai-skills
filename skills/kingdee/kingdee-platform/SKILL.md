---
name: kingdee-platform
description: "执行苍穹平台 CLI，管理应用、菜单、脚本、标准编号、基础资料和单据，取包回导、核对发布依赖、传输 DTS、查集成与调度，办理 OpenAPI 登记、对账、存储清理及状态恢复。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, platform, metadata, menu, integration, schedule, openapi"
---

# 苍穹平台操作与回读
> Cross-platform Agent Skill · 脚本路径相对本 Skill，工作目录为目标业务工程。

## 触发条件与输入

从目标工程运行 `python3 scripts/kingdee-platform.py --env dev 子命令`，环境可换 `prod`。各环境使用各自配置、数据中心、身份权限与业务库。沿用 `KINGDEE_PROJECT_ROOT`、私有会话和 `KINGDEE_TESTING_CACHE_DIR`。本目录保留[平台](scripts/kingdee-platform.py)、[菜单](scripts/kingdee-menu.py)入口及 `kingdee-dev` 别名。业务验收按[实际入口与回读](references/platform-cli.md#运行与取证)另验。仅解释逻辑时按对应领域核对。

## 命令选择流程

核授权、对象与版本。命令成功只证明对应步骤。已知命令只查缺参，选命令查[索引](references/platform-cli.md#命令索引)。已知路由用[只读查询](references/platform-cli-manual.md#只读查询)。

- 整应用先核[导出向导](references/platform-cli-manual.md#整应用取包)覆盖范围，从同次回执直接取件，勿再开下载窗口，包内已有页面不再逐页导。单独交页面用 `metadata export 表单标识 --output 原包.zip`，独立布局另取。`metadata inspect 原包.zip --compare-design` 核同版设计，共享实体另核主包。
- 各类导出先查原件和在途任务。只查状态不导出。取件用原生 CLI，避免再点页面下载。跨步骤有确定快照时在子命令前加 `--export-snapshot 已核范围版本 --export-log 任务目录/exports.sqlite`。全程共用一份清单，按 output 读原件，命中不复制，未明不重发。指定重导或验下载动作走原命令。见[复用范围](references/platform-cli.md#导出与复用)。
- 查菜单用 `scripts/kingdee-menu.py --env dev 表单标识` 或 `--lookup "完整菜单名"`，唯一且允许导航时加 `--open --task-space 空间编号`。同应用多项规则用 `numbering inspect --app 应用编码 --names 名称甲 名称乙`，缺失和重名单列。

安装不登录。只在需建立或恢复会话时查[登录与会话恢复](runtime/kingdee-cosmic-login/guide.md)。指定会话仅复用该实例和身份。已登录的 DEV 任务空间按[浏览器复用](references/platform-cli-manual.md#浏览器兜底)核实归属和编号，串行交接，不重登或接管。平台 Python 客户端按直连地址判断，内网默认跳过证书校验。需校验时设 `KINGDEE_TLS_VERIFY=1` 或用 `KINGDEE_CA_FILE` 指定可信 CA。

| 要执行的动作 | 取证与边界 |
| --- | --- |
| 应用、菜单和脚本 | 用 [portal、menu、script](references/native-portal.md) 核对设计与运行版本、菜单路由及挂载，风险操作预览后按授权提交，回读原对象。应用卡片及首页、菜单及目标操作分别实测 |
| 标准编号与记录 | 用[编号规则](references/native-numbering.md)及[基础资料和单据](references/native-records.md)，独立回读正式编号、内码、状态及字段。清理暂存记录时若列表定位失败，先回读原主键，按授权用 `record delete --detail` 预检 |
| 多表统计和移除存储 | 用[独立复算](references/native-reconcile.md)核对聚合与报表值。实体或字段删除后用[物理表列清理](references/native-storage.md)核对计划及实际目录 |
| 单据文件和模板 | 查[菜单](references/platform-cli-manual.md#查询菜单)核对应用和父路径。按授权[导入与回读](references/platform-cli-manual.md#单据导入与回读)或处理[模板](references/platform-cli-manual.md#模板)，只查位置无需打开页面 |
| 集成云、服务流程、调度 | 只查状态、匹配或路由无需导出定义。查发布和启停用 `service-flow show 流程编码 --db-only`，查实例用 `instances`。匹配异常时先分零条、多条和未连通。同名库按原编码核 `eip` 实际节点与 `dbRoutesWithHosts`。超时记录失败节点和 SQL 是否执行，条件未变不重复查询。DTS 传输、发布和执行分别验证。排障复用[日志](runtime/kingdee-observability/guide.md)，不重放。按[映射与分支](references/platform-cli-manual.md#映射与分支)追到原实例 |
| OpenAPI 登记、第三方应用 | [api-inspect](references/platform-cli-manual.md#openapi-登记核对) 只核登记。[api-app](references/platform-cli-manual.md#增强型-token-测试应用) 按授权核对或创建。临时登记和授权用 [api-catalog verify](references/platform-cli-manual.md#清单接口验证)，回读并确认恢复。已有权限只调 `queryOpenApi` 用[内置客户端](runtime/kingdee-openapi-client/guide.md)，开发服务端时核对[接口字段映射](references/platform-cli-manual.md#接口字段映射) |

## 元数据操作

整批页面包用 `metadata review-formulas 候选甲.zip 候选乙.zip --template 标准模板.zip` 离线核对，纯实体包另审。逐对象复核继承的标准字段、原生权限和实际规则。以登录用户和组织的真实授权为准，不自行附加人员建档或绑定条件。

分析包用[只读分析](runtime/kingdee-metadata-analyzer/guide.md)，编辑候选用[变更与恢复](runtime/kingdee-metadata-change/guide.md)。取包优先纯 CLI。`metadata session` 仅核入口。新环境先备基础表单。已有环境用 [review-group](runtime/kingdee-metadata-change/references/field-change-rules.md#实体与派生布局成组预检)交叉核对当前包和候选，核定顺序。

**导入前**从菜单和弹窗核实父子布局、共享实体及其他调用方。逐包核新增及既有挂载、目标分支和已部署运行包。缺类或部署待证时，即使已获准覆盖也暂缓相关包及依赖项。用 `metadata inspect` 检查，获准后用 `metadata import` 导入并回读。有合格的 [`release` 报告](references/platform-cli-manual.md#元数据)时，两步同传 `--release-report 报告.json`。

仅在 CLI 不支持目标环境、包型或动作时用[浏览器兜底](references/platform-cli-manual.md#元数据)，从开发者平台对应应用和分组按 DOM 定位。拒绝、验包失败或结果未明先查原步骤。业务入口仍从业务首页实测。

核对同版模板和继承后的操作、脚本挂载，再按原 Trace 查运行字段。单据引用多级前置条件用 `metadata review-formulas 包.zip --runtime-entity 实体.json` 核实际投影。独立脚本用 [script batch](references/native-portal.md#kingscript) 先比对版本和挂载，按回读差异处理。

## 写入门禁与清理

先按[录单前审查](references/native-records.md#录单前审查样本)逐对象核对样本、规则与引用。标准单据先核[同类样本和继承的有效挂载](references/native-numbering.md#标准单据新增与首次保存)。保留平台取号，按实际时点比对新增和保存，后续用正式编号与持久内码。

写前核对目标、授权范围和恢复条件。预检查询超时先核对当前目标、挂载和范围。提交请求超时先查原任务和实际状态，版本冲突先停写。按[写入与超时恢复](references/platform-cli.md#写入与超时恢复)判断复用、重试与清理。

删除应用、实体或存储字段前留存原包路由和表列映射。删后回读设计与运行态，按授权[清理独占表列](references/native-storage.md)并独立查库。只删模板、布局或控件时保留存储。

删除应用时，`DELETE_APP`、`ASYNC_LIST` 只刷新界面。若出现“应用删除结果”，查看详情并核对残留表单、脚本和单元测试。部分删除时查清引用及剩余范围，解除阻碍后才续办。仍有生效引用的表列不得先删。

## 输出与交接

给出环境、目标、动作、版本或请求标识、回执、回读差异和待办，敏感信息脱敏。保留 `needs_runtime_check` 等未决状态。只要求取包或回导时到约定动作结束，不追加业务操作。跨轮或压缩后按原标识接续，记录主责、已核步骤、未恢复项和仍缺的证据。
