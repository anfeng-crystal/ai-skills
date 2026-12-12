---
name: kingdee-kingscript
description: "开发、排查或审查苍穹服务端 KingScript 脚本插件，查脚本 SDK 声明、TS 事件签名和报表插件。页面 JS/CSS、KDApi 控件包、ISCB 和 Java 插件各用对应入口。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, KingScript, script, plugin, SDK"
---

# 苍穹服务端 KingScript

> Cross-platform Agent Skill

## 按执行端判断触发条件

只说“脚本”时，先看上下文、文件路径、导入和生命周期。仍有会改变实现的歧义时只问一次，继续独立的只读检查。

- 服务端 TS 脚本插件用本入口。KingScript 报表查询或表单插件同时用 `kingdee-report` 核对取数、字段和 Algo。见[官方示例与适用范围](references/official-report-support.md)。出现 `AbstractReportListDataPlugin` 或 DataSet 不要求改用 Java，新项目也无需先有同类插件。
- 页面扩展、浏览器端事件和页面调用控件用 `kingdee-frontend-script`。独立 KDApi 控件开发、构建和交付用 `kingdee-custom-control`。Java 插件和 ISCB 集成脚本分别用 `kingdee-cosmic`、`kingdee-iscb-script`。

## SDK 输入与取证流程

1. 复用现有脚本、工具函数、SDK 封装及有效目标证据。局部修改就地完成。沿用已确认的产品与版本，`7.0` 不推定补丁，不因 `8.0` 示例改变目标。补丁未知但工程声明已能确认所需 API 时继续。依赖冲突时报告差异，只暂停依赖未确认签名的部分。
2. 按目标项目依赖、同版 `.d.ts`、SDK、JAR 或 Javadoc 核实导入、对象类型与继承链、重载和事件签名。索引、示例和其他补丁只作线索。事件参数沿用声明，不能自行放宽为 `any`。例如表单插件与控件监听器的 `afterBindData` 可能同名异参。
3. 提示与回调先核对当前视图声明。`showConfirm` 需回传结果时选带监听器的重载，`confirmCallBack` / `messageBoxClosed` 用 `MessageBoxClosedEvent`，先核回调标识和原业务对象。子页面关闭再查 `ClosedCallBackEvent` 或 `BillClosedCallBackEvent`。
4. 单据脚本涉及列表过滤、查询或写入时，沿用[实体读写](../kingdee-cosmic/references/query-dataset.md)的筛选范围、批量取数与保存操作原则。方法和参数按目标脚本 SDK 的声明选用。

已有声明或具体卡片时直接读。位置不明时按问题查下表。

| 需要 | 入口 |
|---|---|
| 查方法签名、参数、同名事件或重载 | [从目标声明查方法](references/sdk/indexes/method-index.md)，[查类型与包](references/sdk/manifests/index.md) |
| 判断版本、找类卡或其他 SDK 资料 | [版本证据](references/sdk/strategy.md)、[SDK 索引](references/sdk/index.md) |
| 新建或修改插件 | [模板](references/templates/index.md)、[基类与事件](references/plugin-event-cheatsheet.md)、[场景示例](references/examples/plugins/index.md) |
| 排查报错、语法或其他场景 | [错误索引](references/sdk/indexes/error-index.md)、[语言规则](references/language/kingscript/index.md)、[资料索引](references/index.md) |

## 改动与验证门禁

- 解释、诊断或审查按请求提供依据与风险，仅评审不改文件。生成或修改时保留平台签名，方法名说明动作与对象，变量表达业务用途。按[注释规范](references/comment-policy.md)说明模块、类、函数与关键分支的约束和副作用。需要署名时用 `anfeng`，不记录排查经过或生成痕迹。
- 本地修改和验证无需执行源码里的保存、提交、删除、反审核、调度、消息或出站请求。核对字段标识、异常、空值和权限边界，运行项目已有静态检查及不触碰真实业务的适用测试。改动 TS 时[核对实际参与编译的脚本和 SDK 声明](references/sdk/strategy.md#项目类型检查)。编译不能证明事件归属、插件挂载或运行效果。
- 登录、部署、注册、接口调用与真实执行须有明确的环境和授权范围。复用已有授权，生产默认只读。实际动作前核对权限、数据范围、幂等、回滚与测试路径，结果未知先回读。缺授权只暂停相关动作。凭据、会话、租户、数据中心、内部地址、连接串及业务值脱敏，不写入源码、注释或日志。

## 输出与交接

- 用简体中文先给结论。按任务说明复用选择、实际改动或诊断依据，区分已核实的版本与签名、本地验证、真实运行、假设和缺口。
