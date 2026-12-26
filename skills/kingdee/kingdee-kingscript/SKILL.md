---
name: kingdee-kingscript
description: "实现或排查苍穹服务端 KingScript、TS 插件和报表脚本，查声明、事件签名、编译与执行文件。页面 JS、KDApi 和 ISCB 除外。"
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

- 服务端 TS 脚本插件用本入口。报表计算口径与 Algo 语义交 `kingdee-report`，本入口核对 TS 声明、编译产物及实际加载文件。单纯表单事件按实际插件基类和目标声明核对。见[官方示例与适用范围](references/official-report-support.md)。出现 `AbstractReportListDataPlugin` 或 DataSet 不要求改用 Java，新项目也无需先有同类插件。
- 页面扩展、浏览器端事件和页面调用控件用 `kingdee-frontend-script`。独立 KDApi 控件开发、构建和交付用 `kingdee-custom-control`。Java 插件和 ISCB 集成脚本分别用 `kingdee-cosmic`、`kingdee-iscb-script`。

## SDK 输入与取证流程

1. 复用现有脚本、工具函数、SDK 封装及有效目标证据。局部修改就地完成。已有方法能满足调用就直接使用，避免为未出现的版本差异新增适配层。沿用已确认的产品与版本，`7.0` 不推定补丁，不因 `8.0` 示例改变目标。补丁未知但工程声明已能确认所需 API 时继续。依赖冲突时报告差异，只暂停依赖未确认签名的部分。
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
- 本地修改和验证无需执行源码里的保存、提交、删除、反审核、调度、消息或出站请求。核对字段标识、异常、空值和权限边界，运行项目已有静态检查及不触碰真实业务的适用测试。改动 TS 时[核对实际参与编译的脚本和 SDK 声明](references/sdk/strategy.md#项目类型检查)。配置列出的根文件与实际加载的依赖分开核对。按编译器的文件清单和导入解析位置判断覆盖，声明内容相同也可能来自别处。验证生成物时，把执行器实际加载的文件与最终源码、产物和结果对应起来。编译不能证明事件归属、插件挂载或运行效果。
- 登录、部署、注册、接口调用与真实执行须有明确的环境和授权范围。复用已有授权，生产默认只读。实际动作前核对权限、数据范围、幂等、回滚与测试路径，结果未知先回读。缺授权只暂停相关动作。凭据、会话、租户、数据中心、内部地址、连接串及业务值脱敏，不写入源码、注释或日志。

## 输出与交接

- 简体中文先给结论。评审按接收者各列一次签名与改法，合并说明依据和缺口。注明类型检查覆盖范围，插件挂载和运行另验。实施时说明复用、改动与实测。
