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
