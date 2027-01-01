# 报表架构与可运行示例

按计算需要选模式。[Java 示例](#报表变换示例)使用占位字段，接收已经按权限和业务范围过滤的 DataSet。在调用方持有的 Algo 上下文内构造并消费，返回前保持结果和依赖的作用域可用。

## 模式 A　实体查询、关联与聚合

实体查询能表达的筛选、投影和聚合尽量在取数阶段完成，余下计算交 Algo。选择 `leftJoin` 或 `join` 前明确要保留哪侧未匹配行，以及**每行代表什么**。

示例 `balance` 按组织和类别汇总计划与实际。非空项目键 `keycol` 唯一确定维度 `dim1`、`dim2`。计划、实际都可有多行，先分别按项目合计，再左关联并按维度汇总。即使实际每项目只有一笔，直接关联多笔计划也会重复累计该笔实际。若同项目跨多个维度，需补齐双方的关联键或明确分摊口径。

计算列只能引用分组键与聚合输出。本例仅在计算差额时将缺项按零处理。

### 按来源行汇总

明细需要穿透时，`lineDetails` 保留来源头行主键、用户主键和展示名。主表按头行唯一，两路明细分别按同一组合键汇总后再左联。不同实体混合时还要包括能区分来源的实体标识。若同一行分属多个人，先按实际归属粒度分配，不能把整行汇总复制给每个人。

运行下方本地测试。`detailKeys` 用两笔明细和两笔调整验证不会相乘，检查跨单同序号、同单不同分录、同名不同用户、相邻大整数、零和未匹配。`emptyScope` 验证主表为空时关联方不能带出记录。测试只验证已筛选数据集的变换，目标授权、点击、导出和恢复仍须在原入口验证。

## 模式 B　逐行换算与动态列

条件定价、单位换算或动态列难以用表达式表示时，按输出列的顺序和类型定义 `RowMeta`。先按源单位、目标单位批量匹配唯一换算因子，避免在回调内逐行查询。示例假设数量和因子都有值。只换算数量，金额、单价及其空值沿用原口径。重新计价须先确认单位、精度与舍入规则。

- 输入能保持到消费结束时，用 `mapQuantities` 按需换算。每行返回独立数组，消费结果前保持源数据集与上下文可用。提前结束或换算异常也要释放调用方持有的资源。此处只减少换算阶段的预读，排序、分组或导出仍可能读取全部行。
- 结果必须脱离输入且行数有界时，用 `convertQuantities`。方法读完并关闭独占输入，再用指定 `algoKey` 构建结果。大结果集先评估内存占用。

独占输入在异常时也要关闭。返回结果由调用方消费。需再次使用输入时，在消费前复制并分别管理。进一步参考[社区列转行案例](https://vip.kingdee.com/article/212653611237578240)（作者 cosmic，开发环境 COSMIC V4.0.010.0，2022-04-14，仅参考字段映射）、官方 Cosmic V7.0.1 的 [Algo 高级接口](https://dev.kingdee.com/open/detail/sdk/2077750759931262976)（2025-10-27）与 [DataSet 关闭合同](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/algo/DataSet.html)。

## 模式 C　AlgoX 成本任务

仅在项目使用 `AlgoX`、`DataSetX` 和 `JobSession` 时采用，常见于成本卷算。以下仅构造输入，任务名、标题、查询标识、实体、投影及过滤均取自目标任务。

```java
import kd.bos.algox.AlgoX;
import kd.bos.algox.JobSession;
import kd.bos.algox.DataSetX;
import kd.bos.algo.input.OrmInput;

JobSession session = AlgoX.createSession(jobName, jobTitle);
DataSetX dsX = session.fromInput(
    new OrmInput(algoKey, entityName, selectFields, filters));
```

`createSession()` 返回 `JobSession`，输入经 `fromInput()` 形成 `DataSetX`。本地 7.0 的 `AlgoX` 和 `JobSession` 均无 `queryDataSetX()`。该片段还未配置输出、提交任务或取得最终 `DataSet`，不能直接作为 `query()` 返回结果。完整实现须再按目标版本核对输出、提交超时和结果读取合同。

版本依据见官方 V7.0.1 [AlgoX](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/algox/AlgoX.html) / [JobSession](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/algox/JobSession.html)。本地 7.0/JDK 8 编译通过，未执行集群任务。[案例来源、阶段边界与验证](https://chatgpt.com/space/page_437b17ab03748191b0b1187d41a1ac68)。

## 本地复核

[Java 测试](#独立测试)在独立 JVM 中使用 7.0 SDK 的受管线程生命周期、本地日志和内存数据，覆盖重复键、空集、两种换算的行序和空值，以及仅取首行时的输入读取数与关闭。用项目提供的 SDK 与依赖类路径编译 下方两段分别另存的 `ReportTransforms.java` 和 `ReportTransformsTest.java`，运行 `ReportTransformsTest`。保留项目的 JVM 选项。测试中的日志工厂和进程退出只用于独立测试，不能放进业务插件。

## 报表变换示例

```java
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import kd.bos.algo.Algo;
import kd.bos.algo.DataSet;
import kd.bos.algo.DataType;
import kd.bos.algo.MapFunction;
import kd.bos.algo.Row;
import kd.bos.algo.RowMeta;
import kd.bos.algo.RowMetaFactory;

/** 在报表引擎或调用方持有的 Algo 上下文内使用，结果交调用方消费。 */
public final class ReportTransforms {
    private ReportTransforms() { }

    /** keycol 是非空项目键，唯一确定 dim1、dim2。保留计划中的项目。 */
    public static DataSet balance(DataSet plans, DataSet actuals) {
        // 两侧都可能有多笔明细。直接关联会重复累计对方的数量。
        DataSet planned = plans.groupBy(new String[]{"keycol", "dim1", "dim2"}).sum("q1").finish();
        DataSet actual = actuals.groupBy(new String[]{"keycol"}).sum("q2").finish();
        DataSet totals = planned.leftJoin(actual)
                .on("keycol", "keycol")
                .select(new String[]{"dim1", "dim2", "q1"}, new String[]{"q2"})
                .finish()
                .groupBy(new String[]{"dim1", "dim2"}).sum("q1").sum("q2").finish();
        // 仅差额公式按零计算缺项，原汇总列保留聚合结果。
        return totals.addField("CASE WHEN q1 IS NULL THEN 0 ELSE q1 END"
                + " - CASE WHEN q2 IS NULL THEN 0 ELSE q2 END", "balqty");
    }

    /** 输入已按各自授权与业务口径过滤。每个来源头行组合在主表中只有一行。 */
    public static DataSet lineDetails(DataSet lines, DataSet events, DataSet adjustments) {
        String[] keys = {"docid", "lineid"};
        DataSet amounts = events.groupBy(keys).sum("amount").finish();
        DataSet corrections = adjustments.groupBy(keys).sum("adjustment").finish();
        // 先各自汇总，保留两把定位键和人员内码。展示名不参与匹配。
        return lines.leftJoin(amounts).on("docid", "docid").on("lineid", "lineid")
                .select(new String[]{"docid", "lineid", "userid", "displayname"}, new String[]{"amount"})
                .finish()
                .leftJoin(corrections).on("docid", "docid").on("lineid", "lineid")
                .select(new String[]{"docid", "lineid", "userid", "displayname", "amount"},
                        new String[]{"adjustment"})
                .finish();
    }

    /** 按需读取。消费结束前保持输入和所属上下文可用。 */
    public static DataSet mapQuantities(DataSet source) {
        return source.map(new QuantityConversion());
    }

    /** 结果必须脱离输入且行数有界时使用。独占并关闭输入。 */
    public static DataSet convertQuantities(DataSet source, String algoKey) {
        QuantityConversion conversion = new QuantityConversion();
        List<Object[]> rows = new ArrayList<>();
        try (DataSet input = source) {
            for (Row row : input) {
                rows.add(conversion.map(row));
            }
        }
        return Algo.create(algoKey).createDataSet(rows, conversion.getResultRowMeta());
    }

    /** 数量和因子必有值，金额和单价保持原口径。每行返回独立的输出数组。 */
    private static final class QuantityConversion extends MapFunction {
        @Override
        public RowMeta getResultRowMeta() {
            String[] names = {"dim1", "dim2", "qty", "amount", "unitprice"};
            DataType[] types = {DataType.StringType, DataType.StringType, DataType.BigDecimalType,
                    DataType.BigDecimalType, DataType.BigDecimalType};
            return RowMetaFactory.createRowMeta(names, types);
        }

        @Override
        public Object[] map(Row row) {
            BigDecimal qty = row.getBigDecimal("baseqty").multiply(row.getBigDecimal("conversionfactor"));
            return new Object[]{row.getString("dim1"), row.getString("dim2"), qty,
                    row.getBigDecimal("amount"), row.getBigDecimal("unitprice")};
        }
    }
}
```

## 独立测试

```java
import java.math.BigDecimal;
import java.util.Arrays;
import java.util.Iterator;
import java.util.stream.IntStream;
import kd.bos.algo.Algo;
import kd.bos.algo.AlgoContext;
import kd.bos.algo.DataSet;
import kd.bos.algo.DataType;
import kd.bos.algo.Row;
import kd.bos.algo.RowMeta;
import kd.bos.algo.RowMetaFactory;
import kd.bos.thread.ManagedThreadFeature;

public class ReportTransformsTest {
    // 独立 JVM 使用本地 SLF4J，避免平台日志工厂依赖配置中心。
    public static class LocalLogs extends kd.bos.logging.LogFactory {
        @Override
        protected kd.bos.logging.Log _getLog(String name) {
            return new kd.bos.logging.slf4j.Slf4JLoggerImpl(name);
        }
    }

    private static final DataType KEY = DataType.LongType;
    private static final DataType TEXT = DataType.StringType;
    private static final DataType DECIMAL = DataType.BigDecimalType;

    private static DataSet data(String key, String[] fields, DataType[] types, Object[]... rows) {
        RowMeta meta = RowMetaFactory.createRowMeta(fields, types);
        return Algo.create(key).createDataSet(Arrays.asList(rows), meta);
    }

    private static void check(boolean valid, String detail) {
        if (!valid) throw new AssertionError(detail);
    }

    private static void decimal(Row row, String field, String expected) {
        BigDecimal value = row.getBigDecimal(field);
        check(value != null && new BigDecimal(expected).compareTo(value) == 0,
              field + " expected=" + expected + " actual=" + value);
    }

    private static void columns(DataSet ds, String... expected) {
        String[] actual = ds.getRowMeta().getFieldNames();
        check(Arrays.equals(expected, actual), "columns " + Arrays.toString(actual));
    }

    private static void balances(String id) {
        Object[][] plans = {{1L, "A", "X", new BigDecimal("80")},
                            {1L, "A", "X", new BigDecimal("20")},
                            {2L, "A", "X", new BigDecimal("15")}};
        Object[][] actuals = {{1L, new BigDecimal("30")}};
        if ("multipleActuals".equals(id)) actuals = new Object[][]{{1L, new BigDecimal("20")},
            {1L, new BigDecimal("10")}, {3L, new BigDecimal("500")}};
        if ("emptyPlans".equals(id)) plans = new Object[0][];
        try (DataSet left = data("plans", new String[]{"keycol", "dim1", "dim2", "q1"},
                     new DataType[]{KEY, TEXT, TEXT, DECIMAL}, plans);
             DataSet right = data("actuals", new String[]{"keycol", "q2"}, new DataType[]{KEY, DECIMAL}, actuals);
             DataSet result = ReportTransforms.balance(left, right)) {
            columns(result, "dim1", "dim2", "q1", "q2", "balqty");
            if (!"emptyPlans".equals(id)) {
                check(result.hasNext(), "missing aggregate");
                Row row = result.next();
                check("A".equals(row.getString("dim1")) && "X".equals(row.getString("dim2")), "wrong group");
                decimal(row, "balqty", "85");
                decimal(row, "q1", "115");
                decimal(row, "q2", "30");
            }
            check(!result.hasNext(), "extra row");
        }
    }

    private static void details(boolean empty) {
        long first = 9007199254740992L, second = first + 1;
        Object[][] input = {{first, 1L, second, "A"}, {second, 1L, first, "A"}, {first, 2L, second, "A"}};
        DataType[] measures = {KEY, KEY, DECIMAL};
        try (DataSet lines = data("lines", new String[]{"docid", "lineid", "userid", "displayname"},
                    new DataType[]{KEY, KEY, KEY, TEXT}, empty ? new Object[0][] : input);
             DataSet events = data("events", new String[]{"docid", "lineid", "amount"}, measures,
                    new Object[]{first, 1L, BigDecimal.ONE}, new Object[]{first, 1L, BigDecimal.TEN},
                    new Object[]{second, 1L, BigDecimal.ZERO}, new Object[]{second, 2L, BigDecimal.TEN});
             DataSet changes = data("changes", new String[]{"docid", "lineid", "adjustment"}, measures,
                    new Object[]{first, 1L, BigDecimal.ONE}, new Object[]{first, 1L, BigDecimal.ONE.negate()});
             DataSet result = ReportTransforms.lineDetails(lines, events, changes)) {
            columns(result, "docid", "lineid", "userid", "displayname", "amount", "adjustment");
            java.util.Set<String> seen = new java.util.HashSet<>();
            for (Row row : result) {
                long doc = row.getLong("docid"), line = row.getLong("lineid");
                check(seen.add(doc + "/" + line), "multiplied detail");
                check("A".equals(row.getString("displayname")), "display changed");
                check(row.getLong("userid") == (doc == first ? second : first), "user conflated");
                if (doc == first && line == 1) {
                    decimal(row, "amount", "11");
                    decimal(row, "adjustment", "0");
                } else if (doc == second && line == 1) {
                    decimal(row, "amount", "0");
                    check(row.get("adjustment") == null, "missing adjustment changed");
                } else {
                    check(doc == first && line == 2, "unexpected source");
                    check(row.get("amount") == null && row.get("adjustment") == null, "wrong source");
                }
            }
            check(seen.size() == (empty ? 0 : 3), "missing or extra sources");
        }
    }

    private static void quantities(boolean lazy) {
        try (DataSet source = data("items",
                  new String[]{"dim1", "dim2", "baseqty", "conversionfactor", "amount", "unitprice"},
                  new DataType[]{TEXT, TEXT, DECIMAL, DECIMAL, DECIMAL, DECIMAL},
                  new Object[]{"A", "X", new BigDecimal("1.25"), new BigDecimal("2.4"), null, new BigDecimal("8.50")},
                  new Object[]{"B", "Y", BigDecimal.ZERO, BigDecimal.ONE, BigDecimal.ZERO, BigDecimal.TEN});
             DataSet result = lazy ? ReportTransforms.mapQuantities(source)
                                   : ReportTransforms.convertQuantities(source, "converted")) {
            columns(result, "dim1", "dim2", "qty", "amount", "unitprice");
            check(result.hasNext(), "missing A");
            Row first = result.next();
            check("A".equals(first.getString("dim1")) && "X".equals(first.getString("dim2")), "first key");
            decimal(first, "qty", "3.00");
            decimal(first, "unitprice", "8.50");
            check(first.get("amount") == null, "null converted to zero");
            check(result.hasNext(), "missing B");
            Row second = result.next();
            check("B".equals(second.getString("dim1")) && "Y".equals(second.getString("dim2")), "second key");
            decimal(second, "qty", "0");
            decimal(second, "amount", "0");
            decimal(second, "unitprice", "10");
            check(!result.hasNext(), "extra row");
        }
    }

    private static void preview(int size) {
        RowMeta meta = RowMetaFactory.createRowMeta(
                new String[]{"dim1", "dim2", "baseqty", "conversionfactor", "amount", "unitprice"},
                new DataType[]{TEXT, TEXT, DECIMAL, DECIMAL, DECIMAL, DECIMAL});
        int[] read = {0};
        Iterator<Object[]> rows = IntStream.range(0, size).mapToObj(i -> {
            read[0]++;
            return new Object[]{"X", Integer.toString(i), new BigDecimal("1.23456789123"),
                    new BigDecimal("1.1"), BigDecimal.ZERO, null};
        }).iterator();
        boolean[] closed = {false};
        try (DataSet source = Algo.create("preview").createDataSet(rows, meta)) {
            source.addListener(new DataSet.Listener() {
                @Override
                public void afterClosed() {
                    closed[0] = true;
                }
            });
            try (DataSet result = ReportTransforms.mapQuantities(source)) {
                columns(result, "dim1", "dim2", "qty", "amount", "unitprice");
                check(Arrays.equals(result.getRowMeta().getDataTypes(),
                        new DataType[]{TEXT, TEXT, DECIMAL, DECIMAL, DECIMAL}), "wrong column types");
                int initial = read[0];
                check(result.hasNext() == (size > 0), "wrong empty result");
                if (size > 0) {
                    Row first = result.next();
                    decimal(first, "qty", "1.358024680353");
                    check("0".equals(first.getString("dim2")) && first.get("unitprice") == null, "first row changed");
                }
                System.out.println("preview rows=" + size + " before=" + initial + " after=" + read[0]);
                check(initial == 0 && read[0] == Math.min(1, size), "unexpected eager read");
            }
        }
        check(closed[0], "input still open after preview");
    }

    public static void main(String[] args) {
        System.setProperty("logfactory.className", LocalLogs.class.getName());
        int failed = 0;
        ManagedThreadFeature lifecycle = new ManagedThreadFeature(false);
        lifecycle.start();
        try {
            for (String id : Arrays.asList("singleActual", "multipleActuals", "emptyPlans",
                    "quantityConversion", "mappedQuantities", "emptyPreview", "firstRow", "detailKeys", "emptyScope")) {
                try (AlgoContext context = Algo.newContext()) {
                    if ("quantityConversion".equals(id)) quantities(false);
                    else if ("mappedQuantities".equals(id)) quantities(true);
                    else if ("emptyPreview".equals(id)) preview(0);
                    else if ("firstRow".equals(id)) preview(10000);
                    else if ("detailKeys".equals(id) || "emptyScope".equals(id)) details("emptyScope".equals(id));
                    else balances(id);
                    System.out.println(id + " PASS");
                } catch (RuntimeException | AssertionError error) {
                    failed++;
                    System.out.println(id + " FAIL " + error);
                }
            }
        } finally {
            lifecycle.end();
        }
        System.exit(failed == 0 ? 0 : 1);
    }
}
```
