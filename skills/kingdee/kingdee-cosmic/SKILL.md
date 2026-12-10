---
name: kingdee-cosmic
description: "开发和评审苍穹 Java 插件、工作流、扩展点与服务端 OpenAPI。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.5.0"
  tags: "kingdee, cosmic, java, plugin, BOS, SDK"
---

# Kingdee Java Extensions
> Cross-platform Agent Skill: use host-neutral paths and current project commands.

## 修改 Java

1. 从业务入口定位受影响的方法、共用调用方和测试。先核对正常流程和允许改动的范围。保留原有条件的适用分支和失败语义，尤其是权限、状态和上下文。按已有源码清单、构建脚本和编译类路径定位，长文件按符号取片段。已知路径、签名及结果直接复用。只调整条件时保留原调用。
   回写先分清何时保留、何时必须写入。若空值与零等默认值含义不同，比较新旧值或跳过更新前，核对[字段取值](references/base/sdk/sdk-dynamic-object.md#数值空值合同)是否把两者读成相同值。页面与重读数据并存时，用不同的初值验证最终显示和保存的值。
2. 新增回调或重载时，从源码 import 和已知父类查目标版本的声明，按参数类型继续查。需要的类型一起查，缺类再查项目 JAR 条目。字段是集合时，先辨明是多选资料还是子分录。按字段类型选择赋值方式，签名相同不代表都支持增行。
3. 用项目命令编译并复用测试。纯计算直接测。接口和插件先用正常输入从公开方法或回调走到改动处，断言实际返回或副作用，再核对会改变结果的边界和失败分支。若去掉新逻辑后测试照样通过，补测漏掉的路径。缺测试或运行依赖时见[测试入口](../kingdee-testing/SKILL.md)。按需查[交付检查](rules/post-check.md)。

## 命令与失败处理

- 按宿主引用路径和参数，优先查已确认的目录和编译类路径，必要时跟随目录链接。可选检索只接受无匹配状态（如 `rg` 的 1），保留其他错误和必需检查的退出码。
- 失败先看首个诊断，修正输入、依赖或假设后重试。长输出只回读命中段或失败摘要。超时先核进程和已有结果，写操作先回读。禁止吞错或减掉断言。已知阻塞注明影响范围。

## 差异门禁

- 单处改值或条件就地改。多入口执行同一业务判定时共用一处。新类须有独立职责或挂载要求。去掉纯转发、闲置代码和仅代指单处字段的私有常量，保留平台签名和公共契约。
- 名称表达业务用途及必要的口径区别，沿用项目术语和常见领域简写。区分主键与编码、金额口径，保留原有空值与异常语义。
- 验证触发点能到达新逻辑，检查跨入口影响、循环 I/O、资源释放和失败后数据。批量处理核对实际读写范围、平台限制和中途失败语义。按同一字段映射核对元数据与代码，选值过滤与保存目标分别判断。

## 职责与边界

方案评审见[评审合同](references/requirements-review.md)。纯 Java 问题直接分析。只在需要对应能力时转入：

| 缺口 | 入口 |
| --- | --- |
| 实体、字段、布局、挂载与上下游 | `kingdee-metadata-analyzer`，复用有效 inventory/quick cache。移动与派生入口核对 pageElement、formPage 和插件链；元数据修改用 `kingdee-metadata-change` |
| SDK 证据、报表与 DataSet、工程骨架与 COSMIC_HOME | `kingdee-sdk-helper`、`kingdee-report`、`kingdee-kddt` |
| 页面 JS/CSS、独立控件、KingScript、ISCB | `kingdee-frontend-script`、`kingdee-custom-control`、`kingdee-kingscript`、`kingdee-iscb-script` |
| 登录、外部 OpenAPI、数据与 KSQL、Trace 与性能 | `kingdee-cosmic-login`、`kingdee-openapi-client`、`kingdee-sql-and-data`、`kingdee-observability` |
| 启动、测试、部署、平台操作 | `kingdee-testing`，按需查[命令索引](../kingdee-testing/references/platform-cli.md#命令索引)或[页面验收](../kingdee-testing/references/ui-testing.md) |

`author` 限本地分析、修改、编译和测试。`diagnose-readonly` 只读查授权目标。`execute-approved` 仅执行获准的环境、对象、动作和数据范围，保留恢复与回滚能力。沿用已有授权，不添加业务开关。用户预览、自行导入或测试时在约定处交接。导入、部署、就绪和业务验收分别取证。凭据不回显。

## 目标版本与取证

- 保留已确认的产品和版本粒度。新增或不确定的 API、重载、事件及参数语义在实现前按目标版本核对；目标 JAR 证据足够就继续。异版模板和未核实的索引只作候选；依赖冲突须报告。仅暂停缺失事实影响的部分。
- 区分元数据身份、实体编码、记录主键和业务编码。字符串传输不改变字段类型。定位首个异常阶段；字段与过滤类型见[错误复核](references/error-review-patterns.md)。列表批改、动态控件、F7、父子页或保存关闭见[弹窗与分录合同](references/dialog-entry-contract.md)。仅问工作流客户端支持时先查功能说明。
- 仅实际使用在线 API、知识库或扩展点查询时，按用户指定、本任务已定、项目明确后备的顺序从聚合根选配置，优先 `ok-cosmic.<env>.json`。执行 `python3 <SKILL_ROOT>/scripts/cosmic-config-check.py --config <绝对路径>`。不静默换环境。`graph.dbPath` 可按项目约定跨环境共用，缺库只影响依赖它的查询。离线不要求预检、登录或下载。

## 按需资料

只加载本次会改变设计或判断的条目；无需读完整资料库。

| 场景 | 资料 |
| --- | --- |
| 需求入口、插件/配置选型、插件类型、命名/日志/模型约束 | `rules/intent-routing.md`、`rules/decision-matrix.md`、`references/plugin-types-cheatsheet.md`、`rules/platform-baseline.md` |
| API 候选、同类模板、事件顺序 | `rules/cheat-sheet.md`、`assets/*.java`、`references/event-lifecycle.md` |
| 扩展点盘点、绑定与治理 | `references/extension-inventory.md`；普通局部修改不扫描全模块 |
| BOTP、DynamicObject、查询、Cache/MQ | `references/botp-convert.md`、`references/dynamic-object.md`、`references/query-dataset.md`、`references/cache-mq-runtime.md` |
| 工作流/审批/业务/列表布局元数据修改 | `references/workflow-metadata-change.md`，修改前读取 |
| CSV/XLSX 导出、容量、数值格式 | `references/list-export-format.md` |
| 任务主题日期/编码显示、移动待办差异、撤销重提旧主题 | `references/workflow-task-subject.md` |
| 元数据生成 DTO/Controller | `references/openapi-metadata-contract.md`，先定对外字段与操作 |
| 提交后自动审核、异步寻址或流转中不能审核 | `references/workflow-submit-audit.md` |
| 参与人、驳回、会审/会签、顺序、同人处理和跳过条件 | `references/workflow-participant-behavior.md` |
| 单据水印 | `references/base/plugin/plugin-form.md` 的“按单据内容生成水印” |

## 平台约束

- 已有挂载/继承或页面事件覆盖验收路径时不重复注册、追加打开参数或另设保存/接口兜底。没有挂载授权时交类引用、挂载建议和验证步骤，不代改元数据。
- 类、公共或复杂方法只注释业务约束和非显然的边界，不复述代码或记录实施过程。
- 不直接 SQL，不拼 SQL/KSQL 条件；验证性核对可用独立只读脚本，不混入业务交付。关闭 DataSet/流等资源，避免循环内数据库/Redis/远程调用和反复 `updateView()`，不用 `printStackTrace()`。
- Cache 明确隔离、容量/条数和失效，按并发需求防穿透/击穿；MQ 使用业务幂等键，不能以 `messageId`/`resend` 代替幂等，未知异常不直接 discard，关闭 publisher。具体 API 查目标 SDK。
- 共用物理表不等于同一实体/入口；普通 `.process` 不等于生效 Scheme；保留原节点字段可编辑/必录配置。

## 工具与输出

按需使用 `scripts/cosmic-config-check.py`、`cosmic-api-knowledge.py`、`cosmic-form-metadata.py`、`cosmic-basedata-query.py`、`cosmic-extpoints-query.py`、`cosmic-post-check.py`；lint 和历史扫描在 `scripts/lint/`、`scripts/scan/`。

用简体中文报告业务结果、必要改动及证据，区分源码推断、SDK 已确认、目标只读取证和实际运行；明确未完成的交接或验证，不重复罗列无关检查。

提交、推送和发布按授权执行。按目标仓规则和实际差异拟稿。普通编译和自测不查 SHA，交接时复用已有版本与制品证据，缺项见[交付检查](../kingdee-testing/references/delivery-evidence.md)。
