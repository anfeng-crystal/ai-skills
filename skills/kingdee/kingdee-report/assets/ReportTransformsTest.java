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
