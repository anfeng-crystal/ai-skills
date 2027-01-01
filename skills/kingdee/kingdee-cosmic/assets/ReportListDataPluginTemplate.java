package kd.cd.common;

import kd.bos.algo.DataSet;
import kd.bos.entity.report.*;
import kd.bos.orm.query.QFilter;
import kd.bos.servicehelper.QueryServiceHelper;

import java.util.List;

/**
 * 报表取数插件骨架模板（原生 AbstractReportListDataPlugin）。
 * 该类仅用于示例写法，生成后请按实际业务删除无用事件并替换占位常量。
 */
public class ReportListDataPluginTemplate extends AbstractReportListDataPlugin {

    /**
     * 触发时机: 在需要了解当前插件可访问上下文能力时调用。
     * 参数要点: 无入参；仅展示当前插件可通过 this. 访问的方法能力。
     * 典型用途: 作为模板提示，指导在各事件内选择正确的上下文 API。
     */
    private void getContextSample() {
        // this.getQueryParam();
        // this.getSelectedObj();
        // this.setProgress(30);
    }

    // 标识报表取数请求。
    private static final String QUERY_KEY = "report-query";

    // 报表明细的来源实体。
    private static final String ENTITY_NAME = "entity_name";

    // 明细查询返回的主键、单号和名称。
    private static final String SELECT_FIELDS = "id,billno,name";

    // 明细按主键降序排列。
    private static final String ORDER_BY = "id desc";

    // 报表中的单据编号。
    private static final String FIELD_BILL_NO = "billno";

    // ===== 核心事件 =====

    /**
     * 触发时机: 报表发起查询时。
     * 参数要点:
     * - queryParam.getFilter() 为过滤面板条件。
     * - selectedObj 为左侧树或左表选中对象。
     * 典型用途: 按查询条件与左侧选中对象组装 DataSet。
     */
    @Override
    public DataSet query(ReportQueryParam queryParam, Object selectedObj) {
        FilterInfo filter = queryParam.getFilter();
        QFilter[] filters = filter == null ? null : filter.getQFilters().toArray(new QFilter[0]);
        this.setProgress(20);
        // 只在业务明确要求 Top N 时限制行数，避免列表与完整导出丢行。
        return QueryServiceHelper.queryDataSet(QUERY_KEY, ENTITY_NAME, SELECT_FIELDS, filters, ORDER_BY, -1);
    }

    /**
     * 触发时机: 报表初始化列定义后。
     * 参数要点: columns 为系统生成的列集合，可能包含列分组；仅对 ReportColumn 调整字段属性。
     * 典型用途: 动态隐藏列、修改列宽、冻结列或调整显示顺序。
     */
    @Override
    public List<AbstractReportColumn> getColumns(List<AbstractReportColumn> columns) {
        for (AbstractReportColumn column : columns) {
            if (!(column instanceof ReportColumn)) {
                continue;
            }
            ReportColumn rColumn = (ReportColumn) column;
            if ("textfield".equals(rColumn.getFieldKey())) {
                rColumn.setFreeze(true);
            }
        }
        return columns;
    }
}
