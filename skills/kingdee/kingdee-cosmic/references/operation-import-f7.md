# 批量操作、引入与 F7

以下签名和默认流程以苍穹 7.0 依赖为例。先按目标工程核实实际声明、挂载和调用链，运行结论另查对应版本的执行证据。

## 同一批单据为什么有的入口漏校验

按入口列出操作标识、服务端插件和实参。`onAddValidators(AddValidatorsEventArgs e)` 通过 `e.addValidator(...)` 注册校验器，注册可能早于字段准备，不在这里读取完整单据。

| 调用方传入 | 需要核实的字段来源 |
| --- | --- |
| 一批主键 | 在 `onPreparePropertys(PreparePropertysEventArgs e)` 的 `e.getFieldKeys()` 中声明所需字段，再核对平台实际加载的值。 |
| 已组装的数据包 | 字段准备事件可能跳过。核对调用方交付的字段、类型和原始值，不能指望平台补齐。 |

在 `kd.bos.entity.validate.AbstractValidator.validate()` 里遍历 `getDataEntities()`，对每个 `ExtendedDataEntity` 用 `row.getDataEntity()` 取单据，违规时用 `addErrorMessage(row, message)` 关联当前对象，继续检查其余单据。若规则只拒绝缺失或负数，不能因一张单据违规就抛错中止整批。先核实字段是否已加载。属性默认值若已把空替换为零，连 `getBigDecimal(key, true)` 也无法还原原始输入。

普通校验报错后，服务端仍可能继续执行其他校验器。先查页面是否发起请求，再看前置条件、警告选项和执行日志。重复消息可能被过滤。

用缺值、负数、零和正数组成同一批，分别走两个入口。核实调用方是否设置 `OperateOptionConst.STRICTVALIDATION`。严格模式下有错误时本次操作可中止，非严格时其余单据仍可能因事务回滚而失败。按 `getSuccessPkIds()`、`getAllErrorOrValidateInfo()` 和实际保存结果逐单对照。

## 操作回调能否证明提交

在所核 7.0 的常规操作路径中，`beginOperationTransaction` 和 `endOperationTransaction` 位于主操作执行点前后、关闭事务句柄之前。空批或取消可能跳过主操作。部分异常在标记回滚后就派发 `rollbackOperation`。

`afterExecuteOperationTransaction` 属于操作后处理。部分错误记入结果后仍可到达这里。`TX.required` 复用外层事务时，内层关闭句柄也可能只减引用计数。后续外层回滚仍会影响本次写入，回调和参数不能证明最终提交。

需要等提交成功再动作时，在目标事务有效期间核实并登记 `TX.addCommitListener(CommitListener)`，区分 `onCommitted()` 和 `onRollbacked()`。外部通知另验幂等、重试和实际收件。

## 引入时为什么同名回调没执行

`kd.bos.form.plugin.impt.BatchImportPlugin` 实现 `IImportDataPlugin`，该基类没有 `afterImportData` 回调。先找实际接收者，再按参数和返回类型选方法。

| 声明者 | 声明 |
| --- | --- |
| `kd.bos.entity.plugin.IImportPlugin` | `void afterImportData(List<Object>, List<ImportLogger.ImportLog>)` |
| `kd.bos.entity.plugin.IImportServicePlugin` | 继承上一接口，另有 `List<String> afterImportData()` |
| `kd.bos.entity.datamodel.events.IDataModelListener` | 数据模型事件 `void afterImportData(ImportDataEventArgs)` |

分批引入先核实 `isForceBatch()`、`getBatchImportSize()` 和单据分组。构造期间可能已读取批大小，不要依赖稍后初始化的状态。

1. 保留父类 `beforeSave(...)` 对无效单据的过滤及后续图片校验。默认流程在仍有单据时进入 `protected ApiResult save(List<ImportBillData> rowdatas, ImportLogger logger)`。
2. 在真正保存前筛出非法单据。移除前用 `logger.log(data.getStartIndex(), message).fail()` 登记失败，用 `logger.signTotalRow(data.getEndIndex() - data.getStartIndex() + 1)` 统计占用行数。不要用批号和批大小推算原表行号。
3. 筛选后只调用一次 `super.save(rowdatas, logger)` 并原样返回结果。核对全拒绝时的空批行为，避免重复保存。用多行单据、混合批、跨批重复和不足一批的尾批对照原行范围、失败数与实际保存结果。

## F7 为什么查到了禁用记录，或勾选“显示禁用”后仍查不到

普通字段从 `beforeF7Select(BeforeF7SelectEvent)` 查起。“常用条件 → 更多”里的过滤容器从 `filterContainerBeforeF7Select(BeforeFilterF7SelectEvent)` 查起。沿打开参数追到目标列表实际挂载的 `setFilter(SetFilterEvent)`，再看绑定后的最终查询条件。

核对目标页的 `isshowdisabled`。当 `isF7ClickByFilter()` 为真且 `enable` 是有别名的 `BillStatusProp` 时，标准列表可能按勾选状态重建启用条件。用同一账号、组织和方案，对照勾选前后的条件及已知启用、禁用样例。保留权限和其他业务过滤，普通列表结果不能代替该 F7 入口的验证。
