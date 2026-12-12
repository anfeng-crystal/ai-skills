# 苍穹 Java 报表开发

表格、树节点、过滤交互和导出先按 [kingdee-report](../../kingdee-report/SKILL.md) 确认实际入口。只需查 Java 挂载时直接选下列资料。

| 需求 | 入口 |
| --- | --- |
| 调整查询区、表头筛选、列格式或导出 | [报表界面插件](base/plugin/plugin-report-form.md) |
| 取数、动态列、左树选中对象 | [报表取数插件](base/plugin/plugin-report-data.md)和[原生模板](../assets/ReportListDataPluginTemplate.java) |
| 实体取数、关联、聚合、逐行转换或项目已有 AlgoX 作业 | [架构选型](../../kingdee-report/references/architecture-patterns.md) |
| FilterInfo 单选、多选、日期、通用筛选项，QFilter、RowMeta、字段类型和 import | [报表 API](../../kingdee-report/references/algo-api.md) |
| HashJoin、缓存、排序、分支消费和释放 | [Algo 示例](base/sdk/sdk-algo.md)和[项目封装](adv/query-dataset.md) |
| 多源金额、空值和粒度 | [计算约定](../../kingdee-report/references/mental-model.md)和[订单与发票示例](../assets/snippets/query/DataSetQueryStatSample.java) |
| 交付 | [报表验收](../../kingdee-report/references/codegen-checklist.md)和[读写门禁](../rules/post-check.md#读写性能) |

## 从筛选到结果

查询保持只读。需求不涉及写操作时，报表查询链不得调用保存、提交或审核。把本次筛选值、关联表和 DataSet 留在调用内，静态常量只放不可变值。

- 先核实[字段和挂载](../../kingdee-metadata-analyzer/SKILL.md)。从 `FilterInfo` 取值时区分缺少筛选项、未选和已选空集。基础资料按字段类型传主键或编码。保留原组织、项目和数据权限，未授权范围不能因缺省条件而放开。
- 将固定和可选条件合并为各来源的 `QFilter[]`，按[平台查询](query-dataset.md)投影必要字段。各查询用独立 `algoKey`。两个来源按同一粒度计算，例如按供应商汇总订单和发票分别求和再关联，避免逐订单重复扣减发票。
- 金额使用 `BigDecimal`，按业务口径决定空值、精度和舍入。数值转换失败要保留错误。只有需要再次消费时才提前复制，返回给引擎的 DataSet 保持可读。

## 无结果时保留列结构

入口要求合法空集时，使用与正常结果相同的 `RowMeta`。此方法接收当前查询标识和已确认的输出结构。用到 `kd.bos.algo` 中的 `Algo`、`DataSet`、`RowMeta` 和 `java.util.Collections`。

```java
private static DataSet emptyDs(String algoKey, RowMeta outputMeta) {
    return Algo.create(algoKey).createDataSet(Collections.<Object[]>emptyList(), outputMeta);
}
```

## 自定义分组与聚合

下列入口及空集方法按 7.0 依赖核对，其他版本按目标 SDK 确认。简单求和用 `groupBy(...).sum(...).finish()`。确需自定义逻辑时，再检查下列差异。

- `GroupbyDataSet.reduceGroup` 接受 `ReduceGroupFunction` 或 `ReduceGroupFunctionWithCollector`。两者均是抽象类，须实现 `getResultRowMeta()`。前者的 `reduce(Iterator<Row>)` 返回 `Iterator<Object[]>`，后者在 `reduce(Iterator<Row>, Collector)` 中用 `collect(Object[])` 输出。结果列的顺序、数量和类型须匹配元数据。
- `GroupbyDataSet.agg(CustomAggFunction<?> func, String expr, String alias)` 配置聚合后调用 `finish()`。构造 `CustomAggFunction<T>` 时指定函数名、结果类型，实现 `newAggValue`、`addValue`、`combineAggValue` 和 `getResult`。用分区合并与整组计算核对结果。
- `join(DataSet, JoinType)` 支持 `INNER`、`LEFT`、`RIGHT`、`FULL`、`CROSS`。按未匹配行的保留约定选类型，核对同名字段和关联倍数。
