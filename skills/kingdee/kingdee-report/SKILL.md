---
name: kingdee-report
description: "开发苍穹报表取数、Algo/DataSet 流水线，核对报表与接口结果。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, report, algo, dataset, plugin"
---

# Kingdee Reports & DataSet
> Cross-platform Agent Skill: use host-neutral paths and current project commands.

## 按改动选入口

- 先区分表格取数、树节点和页面交互。普通插件、BOTP、工作流走 `kingdee-cosmic`；非报表脚本走 `kingdee-kingscript` 或 `kingdee-iscb-script`。只问 API 时答目标签名和依据，只做架构分析时不补无关字段。
- 改已有报表只核对变动的列、类型、取值、过滤和共用调用方。交互改动查实际监听、当前行、打开参数和原查询触发点。显示与操作共用同一业务判定。列名、类型、行值须按位一致，验证共用报表和无效行。保留原插件和首次查询，避免重复注册和重复查询。
- 新增取数时按[检查清单](references/codegen-checklist.md)确认报表、来源、过滤、输出、计算、关联、分组和权限。树节点确认标识、文本、层级和查询范围，核对选中节点与右表的衔接。仅实体取数要求对应字段。见[数据与树节点](references/mental-model.md)。
- 按[架构选择](references/architecture-patterns.md)使用 Algo Pipeline、复杂逐行组装或明确需要的 AlgoX 成本卷算。表格按需解析 FilterInfo、构造 QFilter、queryDataSet、关联、分组、计算和返回。树节点按目标基类的返回契约实现。
- 沿用用户选定语言或项目惯例。KingScript 报表查询和表单插件见[支持依据](../kingdee-kingscript/references/official-report-support.md)，按目标声明、注册和 `kingdee-kingscript` 授权验证，不推断最低版本。Java 从真实入口验证。只改组装或取值时，离线替代真实查询和依赖运行环境的数据集构造，捕获最终行、列和类型，核对输入迭代及关闭。查询替身按实际投影和别名供值。若改动的是 Algo 运算，须用项目支持的受管线程和上下文验证该运算。见[离线执行](../kingdee-testing/references/unit-test-generation.md#查询与数据集)。
- 复用同版已核实字段、签名和目标依赖。只对新增或有疑义的 API 在实现前集中查证，优先同版声明、实际 JAR 和 `kingdee-sdk-helper` 的批量查询。[Algo 索引](references/algo-api.md)只作候选。保留版本粒度，补丁未知而证据足够可继续。依赖冲突须报告，不换版本冒充兼容。

## 契约与门禁
- 局部改动保留原插件。提取共用逻辑前，核对各调用方的取值、空值和单位约定。单处列名直接写，已有字段契约优先复用。涉及缺值时在掌握数据是否存在的那一层做判断。名称保留有区分作用的单位和含税口径。
- 报表与接口对账时，先对齐环境、组织、权限、期间、过滤和分页。按需求核对明细行、动态列、排序、合计与顶部统计，分清原值、格式化值、空值和零。要求与导出一致时用同条件实际导出逐项比对。跨环境分别核验，不拼接样本。
- 报表是纯只读查询:禁用 `SaveServiceHelper` / `OperationServiceHelper` / 直接写库。
- 字段 key、实体编码或 refType 有缺口时按需向 `kingdee-metadata-analyzer` 核对目标元数据，只暂停依赖缺失事实的部分。不得生成带占位字段或未核实 SDK 签名的可粘贴插件模板。用户明确要求的架构伪代码不得冒充可运行实现。
- 无状态:禁用实例字段缓存数据,所有数据走局部变量与方法参数;唯一例外 `private static final` 常量。
- 财务计算必须 BigDecimal,比较用 `compareTo()`,禁 `double`/`float`/`==`。
- DataSet 单次消费:遍历后需复用先 `.copy()`;AlgoKey 用 `getClass().getName()+"_suffix"` 保唯一。
- 不在输出/示例中写真实数据库 IP、账号、密码、租户、数据中心、内部 URL、DB schema、连接串或业务敏感字段样例值;示例一律用占位符。

## Output
使用简体中文，先给结论，再按任务相关项报告架构选型、取数代码、字段/口径依据（已确认/未确认）、已完成的适用验证、未验证项与风险。API 查询直接给目标签名及依据；不为查询或分析补写取数代码或无关章节。
- `contract_incomplete`：列出缺少的实体、字段、口径、已查证据和受阻的取数步骤，不包含依赖缺失事实的取数代码或占位插件模板；已完成的独立 API 查询、分析与验证分别报告。
- 提交说明与 Git 操作遵循[共用交付约定](../kingdee-cosmic/SKILL.md#工具与输出)。
