# 报表代码生成规范与验证清单

## Java 表格取数生成顺序

以下包声明、注解和 Gradle 项适用于 Java。KingScript 报表使用 `kingdee-kingscript` 的报表查询模板与目标版本 `.d.ts`；共用后续字段、只读、精度和数据集检查，不照搬 Java 语法。
生成前先复用已确认产品/目标版本，按 `SKILL.md` 核对本次使用的基类、import、事件和 Algo API；`algo-api.md` 与架构示例仅作候选。补丁未知但目标依赖/声明已能确认本次 API 时不机械阻断；未知签名只暂停依赖代码，继续独立工作。
1. 包声明 + 标准 import 集(见 `algo-api.md`)。
2. `extends AbstractReportListDataPlugin`。
3. `private static final Log logger = LogFactory.getLog(...)`。
4. 常量区 `private static final`(分组编码数组等)。
5. `@Override query()`:解析 FilterInfo → 构建 `QFilter[]` → 各数据源方法 → JOIN/UNION → `groupBy().sum().finish()` → `addField()` → 返回。
6. 按实际过滤值类型解析组织、期间等输入。
7. 按取数职责组织数据源查询，名称说明取得哪些业务数据或如何处理它们。
8. 按需提取公式或逐行计算。同一类内重复的动作可用私有方法，跨入口共享的口径应有实际调用方。
9. 需要辅助方法时，先对照已有实现和调用点。单位换算的方向、缺值或区间端点会改变选择时，让调用方从名称、参数或类型分辨。

以上适用于表格取数，仅保留本次实际需要的步骤和方法。树节点查询按目标 `AbstractReportTreeDataPlugin` 声明核对入口与节点返回值，不继承表格基类或生成未使用的 DataSet 方法；职责划分见 `mental-model.md`。

## 强制规范自检
| 规范 | 检查 | 修复 |
|---|---|---|
| 报表插件无跨请求状态 | 检查插件实例和静态字段是否持有本次请求数据 | 把数据放在本次调用的局部变量、参数或行对象中 |
| BigDecimal | 搜 `double`/`float` 运算 | 改 BigDecimal 运算 |
| AlgoKey 唯一 | 每个 queryDataSet 调用 | `getClass().getName()+"_suffix"` |
| 金额空值 | 对照金额输入为 null、实填零、部分有值及其汇总或换算结果 | 金额空值用 `BigDecimal.ZERO` 兜底后计算 |
| 整组来源未命中 | 对照无来源和有来源但金额全空的两组 | 按实际命中的来源记录判断，分别核对取行、金额数值及列的显示精度 |
| NULL 比较 | 表达式中 `= null` | 改 `IS NULL` |
| 日志 | catch 块 | `logger.error("...", e)` |
| 只读 | 搜 `SaveServiceHelper`/`OperationServiceHelper` | 报表禁写库,移除 |

## 生成前完整性清单

以下为表格取数合同：
- 报表标识(编码)、至少一个数据源实体编码 —— 必须。
- 过滤项字段 key + 编码值(非中文名)—— 必须。
- 所有输出列字段 key 映射 —— 必须。
- 计算列 BigDecimal 表达式 —— 必须(如有计算)。
- 关联路径(JOIN 字段映射)—— 有关联则必须。
- 涉及单位换算时，对照各来源与输出列的单位、精度和舍入时点，区分已换算的来源。涉及期间时，核对日期字段、业务时区和区间两端是否包含。
- 涉及组织等数据权限时，核对登录范围、可选范围及取数入口实际执行的限制，验证直接传入超范围筛选值的结果。平台已覆盖的限制沿用其合同。

树节点查询分别确认节点标识、显示文本、层级来源和查询范围；实际从实体取数时再确认对应实体/字段。固定节点树不要求虚构数据源实体、表格列或金额表达式。

## 生成后验证清单(交 kingdee-testing / kingdee-metadata-analyzer)
- 字段 key 与报表元数据一致(metadata-analyzer 复核)。
- 实体编码在目标环境可用。
- 过滤编码值在基础资料中存在。
- Java 编译无语法错误、适用的模块级 Gradle 测试通过；KingScript 按目标声明和脚本验证路径检查，不要求 TS 通过 Java 编译。
- 涉及金额时用全空、实填零及部分有值的输入核算兜零、转换或汇总结果及 BigDecimal 精度。涉及期间时核对两端的归属。性能按本次实际数据规模验证。
- 无实例字段导致的并发串数据。
- 树节点查询验证本次涉及的节点结果、层级与范围；涉及树表联动时，再核对选中对象与右表过滤的对应关系，不用表格 DataSet 验证代替节点结果验证。
- 使用 AlgoX 时，分别检查 `JobSession` 输入构造、输出与提交、结果读取；仅生成 `DataSetX` 不等于已有可返回的报表 `DataSet`，按 `architecture-patterns.md` 核对各阶段。
