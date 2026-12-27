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

低代码单据先核[原生规则与操作](../kingdee-metadata-change/references/native-design.md)，仅为已确认的缺口补脚本。部署后核对设计态挂载、脚本版本及实际运行插件链，空关系记录不足以判定可删除。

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

## 现场报错与长整型

先查[宿主长整型、标识类型及风险检查](references/host-long.md)。用目标工程和 SDK 运行 `check-project.mjs --check-host-long --review-native`，按输出位置核对实际宿主和[默认值、状态与授权](../kingdee-cosmic/references/query-dataset.md#默认值状态与授权)。同一逻辑复用到 PC、移动、列表和报表时全批检查。

`status: pass` 只说明本次 TS 和声明检查通过。用目标工程原生编译器构建本次脚本，核对退出码与新产物。可用 `python3 scripts/ks-source-location.py 部署包.ks --source 送编译.ts --compile-log 单脚本编译日志` 比对包内源码和非空产物摘要。日志可省略，`verifiedMarkerMatched` 仅指日志有匹配的 Verified 标识，不能证明产物新鲜或已发布。若出现 `BABEL_TRANSFORM_ERROR`，先保留失败版本、日志和编译器版本，按最小差异定位转译不支持的语法，修改后重编受影响脚本。不要以旧包或 TS 通过替代。

修改前先取原动作的 Trace、实例、运行模块版本和最早异常。用回读匹配实际发布版本，再按源映射定位。用 `kingdee-platform script show` 保存回读，或复用本次成功部署的 `script-import-readback`，用下列工具核对源码、编译产物和源映射摘要。命令只返回位置与摘要，行和列均从 1 开始。

```sh
python3 scripts/ks-source-location.py 部署包.ks --published 发布回读.jsonl --line 生成行
```

已知环境和发布回读版本时加 `--env dev --revision 版本 --brief`。有确切生成列时加 `--column`。源映射缺失或回读摘要不匹配时，先取得同版本产物。定位报错后区分服务端用户身份、业务主键、正式单号及其来源。查目标版本 Java `long` 经脚本宿主赋值、比较、查询、传参和 JSON 的桥接行为。若进入 JS `Number` 且超出安全整数范围，回到仍无损的宿主边界取值。`String()` 或 `BigInt()` 无法恢复已丢失的位数。无损路径按实际宿主验证，错误指出字段和来源类别，不打印用户身份值或原始源码。

同批次复用已确认的运行版本和 SDK，本地批量检查受影响源码，输出只保留风险类别、位置和缺口。日期、重载、监听或宿主值按[原生桥接验证](references/host-long.md#原生桥接验证)做最小复现。

涉及宿主对象、日期、重载或事务的交付检查用 `--fail-on-bridge-risk`。遇到 `requiresCallbackTest` 时，单列回调实测结果。先比对[原生桥接验证](references/host-long.md#原生桥接验证)，不要把静态通过填成业务通过。

先核实际 JDK、SDK 和运行脚本修订。取来源先核仓库、可用集合和行键，空集或行失效不访问首行、不插空行。依赖唯一起点的重建操作先校验再替换明细。可修正的业务条件给出具体提示，系统异常保留原 Trace。

## 改动与验证门禁

从授权登录身份、实际应用菜单和表单操作触发测试，先核对站点、数据中心和组织。若编号按平台规范在保存或提交时生成，之前允许该编号未分配。脚本按字段来源和操作时点校验，多语言字段须按实际语言取值。使用原生入口，保存后回读正式编号与实际关联。

状态操作分别核对库中原状态、事件内存状态和落库目标。用库中原状态判断能否执行，按实测识别平台已切换的目标状态，仍须拒绝过期原单、越权、夹带改动和重复记账。可在事务前判定的拒绝先于库存锁，事务内复核持久记录。

- 解释、诊断或审查按请求提供依据与风险，仅评审不改文件。生成或修改时保留平台签名，方法名说明动作与对象，变量表达业务用途。按[注释规范](references/comment-policy.md)说明模块、类、函数与关键分支的约束和副作用。需要署名时用 `anfeng`，不记录排查经过或生成痕迹。
- 本地修改和验证无需执行源码里的保存、提交、删除、反审核、调度、消息或出站请求。核对字段标识、异常、空值和权限边界，运行项目已有静态检查及不触碰真实业务的适用测试。改动 TS 时[核对实际参与编译的脚本和 SDK 声明](references/sdk/strategy.md#项目类型检查)。配置列出的根文件与实际加载的依赖分开核对。按编译器的文件清单和导入解析位置判断覆盖，声明内容相同也可能来自别处。验证生成物时，把执行器实际加载的文件与最终源码、产物和结果对应起来。编译不能证明事件归属、插件挂载或运行效果。
- 登录、部署、注册、接口调用与真实执行须有明确的环境和授权范围。复用已有授权，生产默认只读。实际动作前核对权限、数据范围、幂等、回滚与测试路径，结果未知先回读。缺授权只暂停相关动作。凭据、会话、租户、数据中心、内部地址、连接串及业务值脱敏，不写入源码、注释或日志。

## 输出与交接

- 简体中文先给结论。评审按接收者各列一次签名与改法，合并说明依据和缺口。注明类型检查覆盖范围，插件挂载和运行另验。实施时说明复用、改动与实测。
