# 报表架构与可运行示例

按计算需要选模式。[Java 示例](../assets/ReportTransforms.java)使用占位字段，接收已经按权限和业务范围过滤的 DataSet。在调用方持有的 Algo 上下文内构造并消费，返回前保持结果和依赖的作用域可用。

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

[Java 测试](../assets/ReportTransformsTest.java)在独立 JVM 中使用 7.0 SDK 的受管线程生命周期、本地日志和内存数据，覆盖重复键、空集、两种换算的行序和空值，以及仅取首行时的输入读取数与关闭。用项目提供的 SDK 与依赖类路径编译 `assets/ReportTransforms.java` 和 `assets/ReportTransformsTest.java`，运行 `ReportTransformsTest`。保留项目的 JVM 选项。测试中的日志工厂和进程退出只用于独立测试，不能放进业务插件。
