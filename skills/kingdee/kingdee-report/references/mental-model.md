# 报表核心心智模型

以下平台类与调用链用于解释报表结构；生成或修改代码前按 `../SKILL.md` 核对目标版本与本次具体 API，不用未标版本的概览替代目标依赖证据。

## 1. 表格、树节点与界面交互

| 职责 | 插件候选 | 查询结果合同 |
|---|---|---|
| 表格取数 | `AbstractReportListDataPlugin` | `query(ReportQueryParam, Object) → DataSet` |
| 树节点查询 | `AbstractReportTreeDataPlugin` | `query(ReportQueryParam, String) → List<TreeNode>` |
| 报表界面交互 | `AbstractReportFormPlugin` | 核对对应界面事件，不替代前两类取数入口 |

树查询签名来自随包 Cosmic V8.0.1 SDK 索引候选；通过 `kingdee-sdk-helper` 查询可定位声明，仍须用目标依赖确认基类、签名与挂载。树查询节点参数、表格查询选中对象及其过滤映射分别核对，不凭概览假设首次参数、展开顺序或旧版本兼容性。

只要求构建左树时，不改已存在的右表查询；只排查点树后右表过滤时，检查选中对象到过滤条件的传递，不默认重建树。普通单据树形列表仍走 `kingdee-cosmic` 的列表路线。

表格取数再按实际需要组织：解析 `FilterInfo` → 构建 `QFilter[]` → 查询 DataSet → JOIN/UNION → `groupBy().sum().finish()` → `addField()` 计算列 → 返回最终 DataSet。只构造节点集合时，不新增未使用的 DataSet、金额计算或聚合辅助逻辑；以下数据访问、金额与 DataSet 规则按实际涉及的代码适用。

## 2. 三层数据访问(报表只读)
| 层级 | Helper | 用途 |
|---|---|---|
| 只读主力 | `QueryServiceHelper.queryDataSet()` | 返回 DataSet,支持 Algo 链式;约 90% 查询 |
| 只读小型 | `QueryServiceHelper.query()` | 返回 `DynamicObjectCollection`,辅助查找(期间/组织) |
| 缓存 | `BusinessDataServiceHelper.loadSingleFromCache()` | 只读基础资料缓存 |

铁律:报表禁用 `SaveServiceHelper` / `OperationServiceHelper`,不写库。

## 3. 无状态设计
实例字段会导致多用户并发串数据。所有数据用局部变量 + 方法参数传递;唯一例外 `private static final` 常量。

```java
// ❌ private Object lastOrgId; private Map<String,DataSet> cache;
// ✓ Object orgId = parseOrgId(param.getFilter()); DataSet ds = getMainDs(orgId, periodId);
```

## 4. BigDecimal 财务计算
- 禁 `double`/`float` 运算。
- 运算 `.add()/.subtract()/.multiply()/.divide(scale, RoundingMode)`。
- 比较永远用 `.compareTo()`,禁 `==` / `.equals()`。
- 用匹配到的来源记录判断该组是否有数据。有记录时，金额输入为 `null` 用 `BigDecimal.ZERO` 兜底，再汇总、比较或换算。选已有方法时核对金额全空与部分为空的返回值。整组无来源时按报表约定取行和展示，文本、日期按各自的缺值规则处理。
- 例如，约定整组无来源留空、金额显示两位小数时，无来源的金额列保留空值，有来源且金额全空或实填零时返回数值零，由金额列显示为 `0.00`。混有有效金额时按实际值汇总。

## 5. DataSet 单次消费
- DataSet 单次消费:遍历后即被消费。需遍历后再复用时先 `.copy()`(遍历副本,原 DataSet 仍可返回)。
- `Row` 是行访问器，不能把迭代所得的 `Row` 引用缓存成结果列表；需要保留时复制本次所需字段值。`count`、`cache` 等 Action 会消费并关闭相应 DataSet，返回给报表引擎的结果不能提前消费；分清输入、派生结果与最终返回值的资源所有权。
- AlgoKey 必须唯一:同插件多查询用 `this.getClass().getName() + "_suffix"` 区分。
- 表达式里 NULL 比较用 `IS NULL`,禁 `= null`。

本节 `Row`/Action 语义来自 [Algo简介](https://dev.kingdee.com/open/detail/sdk/2377816588901431296)（Cosmic V8.0.1，更新于 2026-06-16，2026-09-26 已读正文）。该页区分单 Java 进程 Algo 与分布式 AlgoX；不要据支持 MapReduce 就把 Algo 当成分布式执行。目标版本仍按入口核验，此页不替代逐个重载和报表引擎资源交接的目标合同。
