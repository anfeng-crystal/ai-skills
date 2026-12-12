# 实体查询、过滤与单据写入

## 选型与边界

- 单条、集合与 DataSet 查询优先用 `QueryServiceHelper`、`QFilter` 和实体字段。分组、去重可用 Algo。需在取数阶段完成聚合时，可用目标 SDK 支持的实体 OQL，例如 `ORM.create().queryDataSet(algoKey, oql, params)`。OQL 使用实体属性路径，筛选值按重载绑定。基础资料按需使用 `BusinessDataServiceHelper.loadFromCache`。
- 项目已有 `QueryUtils` / `AlgoUtils` 时优先复用。它们属于 `kd.cd.common` 项目封装，不是平台通用 API；方法与依赖先按目标工程核验。[封装参考](adv/query-dataset.md)保留查询、过滤、聚合、转换、数据集创建、行元数据及调试接口，不在此重复维护清单。
- 报表取数、复杂 JOIN/UNION、分组聚合及 Algo API 精确签名交 [kingdee-report](../../kingdee-report/SKILL.md)。

查询定义可查[官方 Cosmic V7.0.1 QueryServiceHelper](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/servicehelper/QueryServiceHelper.html)。本页原生签名以 7.0 依赖核验，不据文档版本推定该依赖的具体补丁号或其他版本兼容；生成目标代码仍按入口核对实际依赖。

## 平台查询入口

`kd.bos.servicehelper.QueryServiceHelper`：

```java
static DynamicObject queryOne(String entityName, String selectFields, QFilter[] filters)
static boolean exists(String entityName, QFilter[] filters)
static DynamicObjectCollection query(String entityName, String selectFields, QFilter[] filters)
static DynamicObjectCollection query(String entityName, String selectFields, QFilter[] filters, String orderBys)
static DynamicObjectCollection query(String entityName, String selectFields, QFilter[] filters, String orderBys, int top)
static DynamicObjectCollection query(String algoKey, String entityName, String selectFields, QFilter[] filters, String orderBys)
static DynamicObjectCollection query(String algoKey, String entityName, String selectFields, QFilter[] filters, String orderBys, int top)
static DataSet queryDataSet(String algoKey, String entityName, String selectFields, QFilter[] filters, String orderBys)
static DataSet queryDataSet(String algoKey, String entityName, String selectFields, QFilter[] filters, String orderBys, int top)
```

`algoKey` 是查询标识，`entityName` 才是实体编码；两者都是 `String`，传反仍可能编译成功。示例使用不同值，不能把两处都写成实体名来掩盖顺序。`selectFields` 是逗号分隔的字段字符串；字段、分录路径及状态编码须由目标元数据确认。

本地 7.0 的 `QueryServiceHelper.queryDataSet` 五参重载标为弃用，六参重载未标弃用。该版本 ORM 的五参调用等效于起始位置 0、`top = -1`。仅在确有条数限制时传正数，避免截断整批合计或导出。其他版本按目标依赖核验。

只判断存在时用 `exists`。列表和 F7 在原过滤事件追加条件，和已有组织、项目及数据权限取交集。按入口约定区分未选项目、全部项目可见和没有可见项目。确认无权限时返回空结果，待补查的关联键为空时跳过该次查询。

把适用的状态、期间和关联键传给各数据源，只取后续要用的列。先复用当前模型或操作数据包，缺少的关联键去重后批查，再按键回填原行。多字段匹配保留键的配对关系，例如按项目分别匹配该项目的人员。按目标参数上限、实测行数和内存决定分批大小。

批查先按会改变结果的条件分组。`queryByDate` 保留每组的业务日期，`loadWithPermission`、`queryWithPermAndBdCtrl` 等保留原权限项和基础资料控制，逐键限条时需保留每组的排序与上限。不能把逐键取第一条改成整批只取一条。对照[读写门禁](../rules/post-check.md#读写性能)核验调用数与逐键结果。

## 单据写入

- 当前保存操作按[输入方式](base/plugin/plugin-operation.md#字段准备取决于操作输入)准备校验和写入所需字段。写库前修改操作数据包，交给本次操作持久化。更新其他单据时，复用可保存的数据包，或按目标主键用 `BusinessDataServiceHelper.load` 批量加载。`QueryServiceHelper.query` 的扁平投影只用于读取。
- 保存需触发校验或操作插件时，沿用保存操作，如 `SaveServiceHelper.saveOperate`。提交、审核等动作沿用对应的 `OperationServiceHelper.executeOperate`。只需持久化的数据可用 `SaveServiceHelper.save`。按目标主键归集变更，在原事务边界内按实体和操作合并调用。没有变更且无需触发操作的目标可跳过。保留既有整批回滚或逐单成功的约定。
- 用有代表性的单据数和分录数，从原操作核对耗时、加载和保存次数、逐单结果及落库状态。超时先按业务键确认已生效项，对仍需处理的目标按原并发和幂等约定重试。[批量加载与保存示例](../assets/snippets/data/DynamicObjectCrudSample.java)

## 原生 DataSet 示例

示例同时计算已审核单据金额合计和高金额单据 ID；没有项目封装时使用此原生写法。多分支读取先复制，独占消费的结果不必无条件再复制。

```java
package kd.cd.common.demo;

import kd.bos.algo.DataSet;
import kd.bos.algo.Row;
import kd.bos.orm.query.QCP;
import kd.bos.orm.query.QFilter;
import kd.bos.servicehelper.QueryServiceHelper;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;

public class QueryDemo {
    public void execute() {
        QFilter filter = new QFilter("status", QCP.equals, "C");
        String algoKey = QueryDemo.class.getName() + "_approved";
        try (DataSet ds = QueryServiceHelper.queryDataSet(
                     algoKey, "my_bill", "id,totalamount", filter.toArray(), null, -1);
             DataSet dsForSum = ds.copy();
             DataSet filtered = ds.filter("totalamount > 1000")) {
            BigDecimal sum = BigDecimal.ZERO;
            for (Row row : dsForSum) {
                BigDecimal amount = row.getBigDecimal("totalamount");
                if (amount != null) {
                    sum = sum.add(amount);
                }
            }
            List<Object> ids = new ArrayList<>();
            for (Row row : filtered) {
                ids.add(row.get("id"));
            }
            // 在此使用 sum 和 ids；离开作用域释放本方法拥有的数据集。
        }
    }
}
```

### 小型查询

先构造限定业务范围的 `QFilter[] filters`，按本次需要的结果选一次调用。

| 需要的结果 | 调用 |
| --- | --- |
| 是否存在 | `QueryServiceHelper.exists("my_bill", filters)` |
| 唯一业务键对应的名称 | `QueryServiceHelper.queryOne("my_bill", "name", filters)`，从返回行取值，无行时按原业务处理 |
| 范围内的标识和名称 | `QueryServiceHelper.query("my_bill", "id,name", filters)` |

## 底层 DB 的适用条件

业务代码只在极复杂的环节考虑苍穹 `DB`。先指出尝试过的实体或操作服务写法，以及无法等价表达的逻辑或优化后仍达不到要求的实测瓶颈。使用 DB 时核对路由、物理映射、方言与数据权限，绑定参数。需要保存校验和插件联动的部分仍交给原操作。底层写入须限定目标键，核对影响行数、并发更新、事务和缓存一致性。环境读写沿用已有授权。签名见 [DB 与 DBRoute](base/sdk/sdk-orm-access.md)。

独立的数据核对、执行计划和索引变更按[数据库任务](../../kingdee-sql-and-data/SKILL.md)办理。日常单据和报表开发可用 SDK、应用日志和业务入口完成。

## 资源与性能

- 核对实际读取行数。多分录关联放大结果时，按业务粒度先聚合或拆开查询，再关联所需列。
- 方法独占的数据集用 `try-with-resources` 或 `finally` 关闭；需要返回给报表引擎的 DataSet 不在返回前关闭。多分支副本也要明确拥有者并释放。
- 行访问器不缓存成结果列表；保留所需字段值。金额使用 `BigDecimal`，空值按业务口径处理，不能一律假定等于零。
