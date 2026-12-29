# Algo API 查询索引

按功能查找候选。用目标依赖、匹配版本的 SDK、Javadoc 或声明确认所用重载与返回类型，复用本次已有证据。不同补丁的接口可能有差异。

## 工厂 `kd.bos.algo.Algo`
```java
static Algo create(String algoKey)
static AlgoContext newContext()
DataSet createDataSet(Collection<Object[]> rowList, RowMeta rowMeta)
DataSet createDataSet(Iterator<Object[]> it, RowMeta rowMeta)
DataSet createDataSet(ResultSet rs, RowMeta rowMeta)
DataSet createDataSet(Input... inputs)            // OrmInput/CollectionInput
DataSetBuilder createDataSetBuilder(RowMeta rowMeta)
```

## 资源作用域 `kd.bos.algo.AlgoContext`
```java
interface AlgoContext extends java.io.Closeable, java.lang.AutoCloseable
void close()
```
`Algo.newContext()` 管理其作用域内创建的资源，适合在作用域内完成消费的情形。不能在 `query` 返回给报表引擎之前关闭结果所属的上下文。外部传入的 DataSet 另查资源边界（[sdk-algo](../runtime/kingdee-cosmic/references/base/sdk/sdk-algo.md)）。

## 查询 `kd.bos.servicehelper.QueryServiceHelper`
```java
static DataSet queryDataSet(String algoKey, String entityName,
        String selectFields, QFilter[] filters, String orderBy)
static DataSet queryDataSet(String algoKey, String entityName,
        String selectFields, QFilter[] filters, String orderBy, int top)
static DynamicObjectCollection query(String entityName,
        String selectFields, QFilter[] filters)
```
本地 7.0 的五参 `queryDataSet` 标为弃用。平台查询（[query-dataset](../runtime/kingdee-cosmic/references/query-dataset.md)）列出已核重载和版本差异。

`selectFields` 支持的形式包括`"field"`、`"field alias"`、`"material.number no"`(ORM 路径+别名)、`"'PCS' unit"`(字符串常量)、`"0.0 rate"`(数字常量)、`"CASE WHEN ... END x"`。

## DataSet `kd.bos.algo.DataSet`
按字段操作选择方法。
```java
DataSet addField(String expr, String alias)
DataSet addFields(String[] exprs, String[] aliases)
DataSet updateField(String field, String expr)
DataSet removeFields(String... fields)
DataSet addNullField(String alias)
```
关联返回 `JoinDataSet`，按 `.on(l,r).select(leftFields, rightFields).finish()` 选择输出列。
```java
JoinDataSet leftJoin(DataSet right)
JoinDataSet join(DataSet right)                  // 内连接
JoinDataSet join(DataSet right, JoinType type)
JoinDataSet rightJoin(DataSet right)
JoinDataSet fullJoin(DataSet right)
```
分组返回 `GroupbyDataSet`。
```java
GroupbyDataSet groupBy()
GroupbyDataSet groupBy(String[] groupFields)
GroupbyDataSet groupBy(String[] groupFields, boolean[] orderByDescs)
```
过滤、选择、合并与排序
```java
DataSet filter(String expr)
DataSet filter(String expr, Map<String,Object> params)
DataSet where(String expr)
DataSet select(String... exprs)
DataSet select(boolean distinct, String... exprs)
DataSet map(kd.bos.algo.MapFunction function)
DataSet union(DataSet other)
DataSet union(DataSet... dataSets)
DataSet orderBy(String[] fields)                 // "field desc"/"field asc"
DataSet top(int n)
DataSet topBy(int top, String[] orderBy)
DataSet distinct()
DataSet[] splitByFilter(String[] exprs, boolean includeOthers)
```
本地 7.0 的 `kd.bos.algo.MapFunction` 是抽象类。实现 `RowMeta getResultRowMeta()` 和 `Object[] map(Row row)`，保持列顺序和类型一致。[按需换算](architecture-patterns.md)演示输入生命周期。

状态与元数据
```java
RowMeta getRowMeta()
boolean isEmpty()
DataSet copy()                                   // 需保留原数据供后续消费时，遍历前复制
void close()
```

## GroupbyDataSet `kd.bos.algo.GroupbyDataSet`
```java
GroupbyDataSet sum(String field)
GroupbyDataSet max(String field)
GroupbyDataSet min(String field)
GroupbyDataSet avg(String field)
GroupbyDataSet count()                           // COUNT(1)，输出列为 count
GroupbyDataSet count(String alias)               // COUNT(1)，参数是输出别名，不是计数字段
GroupbyDataSet countDistinct(String[] exprs)
GroupbyDataSet countDistinct(String[] exprs, String alias)
GroupbyDataSet maxP(String orderField, String valueField)   // 按 orderField 最大行的 valueField
GroupbyDataSet minP(String orderField, String valueField)
GroupbyDataSet groupConcat(String srcField, String alias, String separator)
GroupbyDataSet agg(CustomAggFunction<?> func, String expr, String alias)
DataSet finish()
```

计数与自定义聚合签名见 [Cosmic V7.0.1 GroupbyDataSet](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/algo/GroupbyDataSet.html)。`groupBy().count("amount")` 仍统计组内行数，只把输出列命名为 `amount`；[DataSet.count(String field, boolean distinct)](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/algo/DataSet.html) 才按指定字段统计非 NULL 值，返回 `int` 并消费数据集，不能将两者互换。

## Row `kd.bos.algo.Row`
```java
BigDecimal getBigDecimal(String field)           // 数值取值最常用
String getString(String field)
Boolean getBoolean(String field)
Date getDate(String field)
Integer getInteger(String field)
Long getLong(String field)
Object get(String field)
```

## RowMeta / RowMetaFactory / DataType
```java
static RowMeta RowMetaFactory.createRowMeta(String[] fieldNames, DataType[] dataTypes)
String[] RowMeta.getFieldNames()
int RowMeta.getFieldIndex(String nameOrAlias)
// DataType 常量:StringType / BigDecimalType / IntegerType / LongType /
//   DoubleType / BooleanType / DateType / TimestampType
DataType DataType.createBigDecimalType(int precision, int scale)
```

## FilterInfo `kd.bos.entity.report.FilterInfo`
```java
DynamicObject getDynamicObject(String field)             // F7 单选
DynamicObjectCollection getDynamicObjectCollection(String field) // F7 多选
Date getDate(String field)
String getString(String field)
boolean getBoolean(String field)
long getLong(String field)
List<FilterItemInfo> getFilterItems()
FilterItemInfo getFilterItem(String field)               // .getValue()/.getCompareType()/.getPropName()
```

## QFilter `kd.bos.orm.query.QFilter`
```java
new QFilter(String field, String op, Object value)       // op: "=","!=","in",">",">=","<","<=","like"
QFilter and(String field, String op, Object value)
QFilter and(QFilter other)
QFilter or(QFilter other)
```
用 `List<QFilter>` 收集适用的可选条件，最后调用 `.toArray(new QFilter[0])`。权限范围为空与未选择可选条件分别处理。

## 按需导入
```java
import kd.bos.algo.Algo;
import kd.bos.algo.AlgoContext;
import kd.bos.algo.DataSet;
import kd.bos.algo.DataType;
import kd.bos.algo.GroupbyDataSet;
import kd.bos.algo.JoinDataSet;
import kd.bos.algo.Row;
import kd.bos.algo.RowMeta;
import kd.bos.algo.RowMetaFactory;
import kd.bos.algo.input.CollectionInput;
import kd.bos.entity.report.AbstractReportListDataPlugin;
import kd.bos.entity.report.FilterInfo;
import kd.bos.entity.report.FilterItemInfo;
import kd.bos.entity.report.ReportQueryParam;
import kd.bos.orm.query.QFilter;
import kd.bos.servicehelper.QueryServiceHelper;
import kd.bos.servicehelper.BusinessDataServiceHelper;
import kd.bos.dataentity.entity.DynamicObject;
import kd.bos.dataentity.entity.DynamicObjectCollection;
import kd.bos.logging.Log;
import kd.bos.logging.LogFactory;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.*;
```
