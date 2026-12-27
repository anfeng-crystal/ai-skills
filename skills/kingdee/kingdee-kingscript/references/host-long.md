# KingScript 宿主长整型与业务标识

先核对值的来源、用途和目标方法签名。Java 的 `long` 和 `Long` 在脚本 SDK 可能声明为 `number | bigint | Long`。实际宿主在何处转换数值、目标 Java 重载是否保留全部位数，需要在目标运行版本验证。

| 值 | 处理 |
| --- | --- |
| 当前用户、组织 | 从服务端请求上下文读取，按各自来源报告缺失或桥接失败。用户 ID 转成业务人员或其他对象的主键前，核实关联关系。 |
| 实体或分录主键 | 按实体实际类型取值。目标 SDK 参数接受宿主长整型时优先原样传入。字符串型键保留原样。用于领域键、缓存或 JSON 时，先验证无损桥接再序列化。 |
| 正式单号或资料编码 | 按平台模板和编号规则回读字符串，保留前缀、分段及前导零。避免用 `Number()` 或 `parseInt()` 处理编码。 |
| 数量等业务数值 | 按字段类型、范围和精度校验。安全范围内的普通整数可以用 JS 数值校验。金额、大计数或宿主长整型数量先确认精度。 |

`typeof x === "number"` 和 `Number.isSafeInteger(x)` 不能单独判定原宿主值能否无损交给目标 Java 重载。已经转成不精确值时，`String(x)` 或 `BigInt(x)` 无法恢复原位数。回到仍保留精度的宿主来源，再核对目标版本实际支持的重载、文本获取或值对象。

## 原值透传示例

用目标 SDK 确认权限方法的用户参数接受宿主长整型。应用、表单和操作权限项从实际元数据确认。

```typescript
import { RequestContext } from "@cosmic/bos-core/kd/bos/context";
import { PermissionServiceHelper } from "@cosmic/bos-core/kd/bos/servicehelper/permission";

function hasOrgPermission(appId: string, entity: string, permissionItem: string, orgViewType: string): boolean {
    const ctx = RequestContext.get();
    return PermissionServiceHelper.checkPermission(ctx.getCurrUserId(), ctx.getOrgId(),
        orgViewType, appId, entity, permissionItem) === 1;
}
```

此例限目标业务组织等于当前组织且已确认组织视图的场景。所核 7.0 四参布尔重载不考虑隔离维度，六参组织重载返回数值。功能权限与目标记录范围另核。用户字段引用原生用户时直接用其真实主键，不能把额外人员映射或特殊操作权限套到普通新增。

按目标角色从实际操作入口验证权限及拒绝后的库值和下游状态。泛化的主键报错先从实际部署源映射定位，核对当前用户、组织、实体键与正式单号分别来自哪里。

## 本地风险检查

```sh
node scripts/check-project.mjs --typescript "<TypeScript 包目录>" --project "<工程>/tsconfig.json" --sdk "<SDK 声明根>" --check-host-long --review-native "<目标脚本.ts>"
```

`hostLongReview` 提示已解析到目标 SDK 的长整型和常见标识进入 JS 数值校验、强转或显式数值断言的位置。覆盖直接用法、常量别名和一层可解析的本地函数参数。输出类别、SDK 方法、来源位置和使用位置。提示不改变类型检查原退出码。复杂对象、动态字段、可重新赋值的别名、多层传递与宿主真实表示还需复核。

`nativeReview` 提示能解析到目标 SDK 的四参功能权限检查和事件内直接调用的新增写值、绑定状态或写值及 F7 追加过滤。先核对默认值、复制、原生状态控制、引用条件和对应操作权限。核新增与重开、换条件与清空、授权与拒绝，后台保存另验。动态调用、转发方法和继承配置需另查，提示不改变退出码。

用[发布源映射定位](../SKILL.md#现场报错与长整型)锁定实际部署及回调。按真实操作核对前后值与库值，覆盖超过 JS 安全范围且业务有效的身份或主键。

## 操作上下文、运行依赖与锁

`--review-native` 还列出下列位置。提示按文件和回调复核，共享函数按根因归并。

- `OPERATION_CONTEXT_DEREFERENCE` 指直接读取 `getOperationContext()` 返回对象，`OPERATION_CONTEXT_SOURCE` 和 `OPERATION_DATA_SOURCE` 提醒核对宿主传值。Java 的 protected 字段和 TS 声明都不能证明脚本宿主已注入。准备属性、事务开始和结束分开验证，优先用当前事件提供的单据、操作键及类型。按同版实测确认 `setContext` 和准备阶段是否已有数据。先判取消、空批、缺失和混合实体，不能用默认实体或空权限绕过。必要的上下文先验证再加锁。
- `DYNAMIC_ENTITY_READ` 按 SDK 重载的 `entityName` 标记动态查询。沿调用方还原实际依赖，确认运行对象、字段、物理表和用户组织授权。字面量、封装和间接调用另查代码与运行栈。
- `LOCK_ACQUIRE`、`LOCK_RELEASE`、`TRANSACTION_LISTENER` 标记锁与事务回调。逐项验证部分获锁失败、监听登记失败、校验抛错、正常提交、回滚与取消。失败时确保事务回滚，按实际持有范围清理，释放须幂等。需保护到提交的锁不得提前释放。先核持有者、事务和库值，再用同键、无关键复测，不直接强制解锁。

## 原生桥接验证

只审阅时沿用 `--review-native`。交付前在上面的同一命令加 `--fail-on-bridge-risk`。此项自动包含原生调用审查。宿主日期调用、日期字符串解析、过滤数组重载、直接解引用操作上下文、缺失事务监听方法五类风险使检查以 1 退出，按位置对照同版运行证据。其它配置复核保留提示。涉及宿主长整数时仍加 `--check-host-long` 并核其独立结果。

按需求写清动作、变化的数据和竞争的记录。引用保护、审核记账和一般录入分开判断。草稿没有占用要求时不提前扣减或预占，保留防止并发引用失效的保护。核对动作分支和取锁顺序，避免无关操作共用组织级锁。

`TRANSACTION_LISTENER` 的 `requiresCallbackTest` 提醒在注册方法返回后验证真实事务。核对正常提交、最后一行失败回滚、部分获锁和重复结束，检查数据和同一键的再次操作。脚本内直接调监听方法只覆盖方法本身。分别保留第一处异常和清理异常。无法确认业务锁已释放时先查该锁的终态，不能用数据库无写锁或取锁等待时间推断。

`--review-native` 另提示下列可静态定位的宿主边界。保持原类型检查状态和退出码。

| 风险位置 | 用目标 SDK 和原生引擎做的最小对照 |
| --- | --- |
| `TRANSACTION_LISTENER_CALLBACKS` | 脚本对象注册 `CommitListener` 时，逐个调用提交前后、回滚前后和 `onEnded`。TS 的可选方法和 Java 的接口默认实现都不足以证明代理会调用成功。按真实接口显式实现需要的回调，验证锁保护至事务结束、部分获锁失败的清理以及重复回调的幂等性。 |
| `HOST_DATE_ISO_TEXT` | 全局 `new Date` 使用带时区的 ISO 日期时间文本时，用原输入对照同版引擎接受的构造方式。验证业务日、时区与精度、空值、非法输入及区间边界。仅有日期字符串或本地自定义 `Date` 不在此提示范围。 |
| `HOST_DATE_JS_MEMBER` | 目标 SDK 的 `DynamicObject.getDate` 即使声明为 `Date`，运行仍可能返回 `java.sql.Timestamp`。直接调用或经常量别名调用 `getFullYear` 等 JavaScript 专有方法时，核对真实宿主类和支持的方法。按业务日、时区和精度验证转换结果。脚本自行创建的日期和 Java 日期已有的 `getTime` 不在此提示范围。 |
| `QFILTER_ARRAY_OVERLOAD` | 对 `QueryServiceHelper.exists` 同时核查主键参数与 `QFilter[]` 重载。用相同签名和真实 Java `QFilter` 对照脚本数组与目标 SDK 的 `toArray()` 返回值，确认命中的 JVM 参数类型。标量主键按原路径验，其他方法按各自重载取证。 |

先确认部署的 KingScriptEngine、SDK/JAR 和 JDK，目标为 JDK 8 时用同一版本系列的 JDK 8，记录 `java -version`。一次原生引擎进程内对照源输入和候选输入。仅用 Node.js 执行无法检验这些边界。按实际加载文件和摘要匹配最终源码与原厂编译产物。可用同签名接收器验证桥接，事务、配置中心、数据库或锁服务缺失时明确为离线验证。

用同一业务值分别核新增对象和持久化读回的实际 Java 类型，并按实际用到的事务开始、结束或回滚回调核对象来源和上下文。日期调用异常和后续回滚、监听或锁释放异常分别定位。现场按授权从原动作回读表单、库值及关联锁或结果，再复跑共享路径。
