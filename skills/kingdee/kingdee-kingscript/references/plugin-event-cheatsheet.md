# KingScript 插件基类×事件 / SDK 导入速查

快速定位入口用；`sdk/` 与 `language/` 卡片提供检索和写法线索，最终 API、导入和事件参数类型须按 `../SKILL.md` 的已确认目标版本，由匹配的声明/SDK 确认；不凭本表或新版卡片猜目标签名。

## 插件基类 × 事件

操作插件逐事件确认宿主实际传值，详见[操作上下文、运行依赖与锁](host-long.md#操作上下文运行依赖与锁)。

| 插件类型 | 基类 | 导入路径 | 核心事件(触发序) |
|---|---|---|---|
| 动态表单 | `AbstractFormPlugin` | `@cosmic/bos-core/kd/bos/form/plugin` | registerListener → afterCreateNewData → afterBindData → propertyChanged → beforeDoOperation → afterDoOperation |
| 单据界面 | `AbstractBillPlugIn` | `@cosmic/bos-core/kd/bos/bill` | 同表单 + afterLoadData / loadData |
| 移动端单据 | `AbstractMobBillPlugIn` | `@cosmic/bos-core/kd/bos/bill` | 同单据(部分事件受限) |
| 标准列表 | `AbstractListPlugin` | `@cosmic/bos-core/kd/bos/list/plugin` | filterContainerInit → setFilter → beforeCreateListColumns → itemClick → beforePackageData |
| 左树右表列表 | `AbstractTreeListPlugin` | `@cosmic/bos-core/kd/bos/list/plugin` | 同标准列表 |
| 操作服务 | `AbstractOperationServicePlugIn` | `@cosmic/bos-core/kd/bos/entity/plugin` | onPreparePropertys → onAddValidators → beforeExecuteOperationTransaction → beginOperationTransaction → endOperationTransaction → afterExecuteOperationTransaction |
| 报表界面 | `AbstractReportFormPlugin` | `@cosmic/bos-core/kd/bos/report/plugin` | verifyQuery → beforeQuery → afterQuery → processRowData → packageData |
| 调度任务 | `AbstractTask` | `@cosmic/bos-core/kd/bos/schedule/executor` | execute（主执行入口） |

先查字段默认值、界面与实体服务规则、原生汇总、F7 和操作校验。仅对未覆盖部分选型。界面交互用表单或单据，列表过滤用列表，操作校验用实际共用操作，报表查询用报表。基类与注册场景必须匹配,单据不能用 `AbstractFormPlugin`。

## SDK 模块与导入映射

| 模块 | 内容 | 示例 |
|---|---|---|
| `@cosmic/bos-script` | Java 标准库/基本类型/集合/math | `import { ArrayList } from '@cosmic/bos-script/java/util'`;`import { BigDecimal } from '@cosmic/bos-script/java/math'` |
| `@cosmic/bos-util` | 公共工具(http/缓存/编码) | `import { HttpClient } from '@cosmic/bos-util/http'` |
| `@cosmic/bos-core` | 苍穹核心功能 | `import { BusinessDataServiceHelper } from '@cosmic/bos-core/kd/bos/servicehelper'` |

Java 包名只用于定位候选；实际 import 的模块、导出路径和类型别名以目标声明的 `export` 与模块解析入口为准，不能仅将 Java 命名空间中的 `.` 换成 `/`。已有经过目标类型检查的 import 可直接复用，不为机械套用本表而改写。

常用:`DynamicObject`(`bos-core/kd/bos/dataentity/entity`)、`EntityMetadataCache`(`bos-core/kd/bos/entity`)、`RequestContext`(`bos-core/kd/bos/context`)、`LogFactory`(`bos-core/kd/bos/logging`)。

## 语法关键约束

- 不支持 static 成员/静态方法/静态字段。
- 财务计算必须用 `BigDecimal`(`new BigDecimal("100.50")`),禁用 number;Date 比较用 `compareTo()`/`getTime()`,禁 `>`/`<`/`===`。
- 序列化:JS 原生用 JSON,Java 对象用 `SerializationUtils`。
- `let`/`const` 显式类型;方法明确返回类型;异常不静默吞,应抛出友好提示。
- 限流:`Query/BusinessDataServiceHelper` 每事务 ≤100 次查询、单次 ≤50000 行;`Save/DeleteServiceHelper` 每事务 ≤150 次 DML、单次 ≤10000 条;`AppCache/PageCache` 单 key/value ≤5M;禁直接用 `kd.bos.db.DB` / `kd.bos.orm.ORM`。
