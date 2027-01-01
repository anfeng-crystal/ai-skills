# 引入引出插件

详细知识、官方来源与验证边界：[云端专题](https://chatgpt.com/space/page_c407fa7b3e2081918882cb0de6cb322f)。


## TL;DR
- 适用：Excel 导入流程扩展，包括导入前校验、保存拦截、日志和结果加工。
- 先抓：`BatchImportPlugin` 和导入生命周期，不要套用普通表单插件思路。
- 跳转：普通 UI 插件或批量按钮逻辑不看本页；模板优先参考 `BatchImportPluginTemplate`。
- 继续读全文：当你要确认导入事件、上下文对象或失败处理扩展点时。

## 概述
引入引出插件用于扩展 Excel 导入流程，包括批量策略、保存拦截、数据校验与日志记录。

> **适用边界**
> ✅ 本文档是原生兜底：引入引出场景直接使用，无封装层。
> ❌ 普通表单插件的导入事件已在 `FormPluginTemplate` 中省略，因为有独立的 `BatchImportPluginTemplate`。

## 核心基类


- 基类：`kd.bos.form.plugin.impt.BatchImportPlugin`
- 批处理基类实现 `Callable<Object>`、`IImportDataPlugin` 等接口，没有 `afterImportData` 回调。遇到同名方法，核对实际挂载和调用的重载。

| 声明接口 | 导入后回调 |
| --- | --- |
| `kd.bos.entity.plugin.IImportPlugin` | `void afterImportData(List<Object>, List<ImportLogger.ImportLog>)` |
| `kd.bos.entity.plugin.IImportServicePlugin` | 继承上一接口，另有 `List<String> afterImportData()` |
| `kd.bos.entity.datamodel.events.IDataModelListener` | `void afterImportData(ImportDataEventArgs)`，属于数据模型事件 |

## 核心事件

- `protected int getBatchImportSize()` 控制批量大小。基类构造时就可能调用，避免依赖尚未初始化的子类实例字段。
- `protected boolean isForceBatch()` 影响未满批时是否继续收集数据。一单可跨多行，末批也可能不足，不能按固定单据数推算批次。
- 默认流程先执行 `beforeSave(...)` 和图片校验，仍有单据才调用 `protected ApiResult save(List<ImportBillData> rowdatas, ImportLogger logger)`。批内校验只覆盖当前批，跨批去重时另核前后批次。

## 插件内上下文方法

- 行数据从 `ImportBillData.getData()` 取得，日志使用事件传入的 `ImportLogger`。
- 批次大小通过 `getBatchImportSize()` 配置；原生目标 7.0 基类没有 `getContext()`、`getLogger()`、`getBatchSize()`，不要由普通表单插件推演这些接口。
- `refreshHeartbeat()` 是任务心跳方法，`call()` 是框架任务入口；不是业务事件，也不要在 `save` 中递归调用 `call()`。

```java
Map<String, Object> billData = data.getData();
// 移除一张不合格单据前，记录原始行号与该单据覆盖的物理行数。
logger.log(data.getStartIndex(), "错误信息").fail();
logger.signTotalRow(data.getEndIndex() - data.getStartIndex() + 1);
// 在迭代器中移除该单据，完成本批筛选后，再 return super.save(rowdatas, logger)。
```

## 其他扩展点

- `beforeSave(...)`：保存前批次预校验；目标 7.0 默认实现还执行平台无效单据过滤，覆盖时保留对应父类处理。
- `resolveExcel()`：Excel 解析扩展。
- `importData()`：导入主流程扩展。
- `getDefaultImportType()` / `getDefaultKeyFields()`：默认导入配置扩展。

## 示例代码

以下为 `BatchImportPluginTemplate` 的示例。

```java
package kd.cd.common;

import kd.bos.entity.api.ApiResult;
import kd.bos.entity.plugin.ImportLogger;
import kd.bos.form.plugin.impt.BatchImportPlugin;
import kd.bos.form.plugin.impt.ImportBillData;

import java.util.Iterator;
import java.util.List;
import java.util.Map;

/**
 * 批量导入插件骨架模板（原生 BatchImportPlugin）。
 * 该类仅用于示例写法，生成后请按实际业务删除无用事件并替换占位常量。
 */
public class BatchImportPluginTemplate extends BatchImportPlugin {

    private static final int BATCH_SIZE = 200;
    private static final String FIELD_BILL_STATUS = "billstatus";
    private static final String FIELD_BILL_NO = "billno";
    private static final String FIELD_NAME = "name";

    // ===== 核心事件 =====

    /**
     * 触发时机: 导入引擎初始化批处理策略时。
     * 参数要点: 返回值决定单批处理行数。
     * 典型用途: 控制批量导入吞吐、内存占用与事务规模。
     */
    @Override
    protected int getBatchImportSize() {
        return BATCH_SIZE;
    }

    /**
     * 触发时机: 导入引擎判断是否强制批处理时。
     * 参数要点: 返回 true 表示按批次执行。
     * 典型用途: 大数据量导入时强制走批处理模式。
     */
    @Override
    protected boolean isForceBatch() {
        return true;
    }

    /**
     * 触发时机: 每批数据执行保存时。
     * 参数要点:
     * - rowdatas: 当前批次行数据。
     * - logger: 导入日志记录器，用于记录行级失败原因。
     * 典型用途: 批量校验、过滤非法数据、自定义保存逻辑。
     * 返回值: 原样返回默认保存结果；空批由默认实现返回 null，不会再次保存。
     */
    @Override
    protected ApiResult save(List<ImportBillData> rowdatas, ImportLogger logger) {
        Iterator<ImportBillData> iterator = rowdatas.iterator();
        while (iterator.hasNext()) {
            ImportBillData data = iterator.next();
            Map<String, Object> rowData = data.getData();
            Object name = rowData == null ? null : rowData.get(FIELD_NAME);
            String billStatus = rowData == null ? null : String.valueOf(rowData.get(FIELD_BILL_STATUS));
            String billNo = rowData == null ? null : String.valueOf(rowData.get(FIELD_BILL_NO));
            if (name == null) {
                logger.log(data.getStartIndex(), "名称不能为空").fail();
                logger.signTotalRow(data.getEndIndex() - data.getStartIndex() + 1);
                iterator.remove();
                continue;
            }
            if ("A".equalsIgnoreCase(billStatus)) {
                logger.log(data.getStartIndex(), "单据" + billNo + "为暂存状态，不允许导入").fail();
                logger.signTotalRow(data.getEndIndex() - data.getStartIndex() + 1);
                iterator.remove();
            }
        }
        return super.save(rowdatas, logger);
    }
}
```

## 实践建议

1. 导入校验优先集中在 `save(...)`。
2. 验证分批时覆盖跨行单据、混合成败、整批被拒及不足一批的尾单，分别核对原行号、错误统计和实际保存结果。
3. 自定义移除失败单据时，先按 `getStartIndex()` 记录失败，再以 `getEndIndex() - getStartIndex() + 1` 调用 `signTotalRow`；不能把导入批次重排后的序号当 Excel 原行号。保留行范围，否则被移除单据不会进入后续默认结果统计。
4. `super.save(...)` 会执行实际保存。先校验并过滤，再调用一次并原样返回结果；不能先调用它再删非法行，也不能丢弃结果后返回 `null`。
5. 本地 7.0 的默认 `save` 对空批直接返回 `null`，`buildResult` 跳过该结果；这个 `null` 不表示框架将再次默认保存。全部被拒绝时由前面逐单日志说明原因，模板继续调用默认保存方法让它处理空批。

## 常见坑位

- 用其他插件类型的上下文 getter 代替实际入参，或把框架任务入口当业务回调。
- 直接抛异常中断整批导入，导致可导入数据也丢失。
- 不记录失败日志，用户无法定位错误行。
- 批次过大导致内存抖动或请求超时。
## 依据与范围

[save 事件](https://vip.kingdee.com/knowledge/226286566404892160)（2026-07-31 12:00）展示先过滤再返回默认保存结果；正文 3.2 的“非暂存”描述与案例及代码相反，不照搬该句。[插件基类](https://vip.kingdee.com/knowledge/226283585832256256)（2024-04-17 20:53）说明批次、保存和导入主流程。两篇正文未标注精确 SDK 版本；上述调用顺序、空批和统计行为另由实际 7.0 JAR 核验。模板已做 Java 8 编译检查，未执行真实导入、WebAPI 保存或错误文件生成。
