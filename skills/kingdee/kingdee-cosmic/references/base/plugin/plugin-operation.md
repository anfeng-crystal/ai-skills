# 单据操作插件

## TL;DR
- 适用：服务端单据操作插件，用于校验、状态转换和级联同步；各事件的事务边界不同。
- 先核对事件所处的操作阶段、调用方事务和真正的提交点。
- 项目已使用 Ext 基类时参见[项目封装](../../adv/plugin-base.md)。
- 继续读全文：当你要确认 `onPreparePropertys`、回滚边界、预置操作清单或常见误用时。

## 概述
服务端操作插件干预保存、提交、审核、删除等操作。调用方可能已经开启事务。

- 适用场景：单据操作的权限校验、数据校验、状态转换、级联数据同步
- 执行环境：**服务端**，事务边界见下方事件说明。

## 核心基类
- 基类：`kd.bos.entity.plugin.AbstractOperationServicePlugIn`
- 继承关系：`AbstractOperationServicePlugIn implements IOperationServicePlugIn, IOperationService`
- 执行位置：**服务端**。

## 核心事件与职责

逐回调确认实体类型、事件参数和当前事务。Java 基类的 protected 字段只有在宿主已初始化时才能用。与 KingScript 共享逻辑时分别验证实际传值。先核空批、取消、混合实体和权限，再申请必要范围的锁。检查部分获锁、登记监听失败、业务抛错、回滚和提交的释放路径，防止重复释放或提交前丢失互斥保护。失败后核实库值及锁持有者，再复测同键和无关键保存。

- `onPreparePropertys(PreparePropertysEventArgs e)` 在按主键加载时通过 `e.getFieldKeys()` 补齐所需字段。
- `onAddValidators(AddValidatorsEventArgs e)` 通过 `e.addValidator(...)` 注册校验器。按主键加载时，注册可能早于插件补字段，此时不要依赖完整单据。
- `beforeExecuteOperationTransaction(BeforeOperationArgs e)` 在本次操作申请事务句柄前做最后整理。
- `beginOperationTransaction(BeginOperationTransactionArgs e)` 在常规操作事务内、执行主操作前触发。
- `endOperationTransaction(EndOperationTransactionArgs e)` 位于主操作执行点之后、关闭句柄之前。取消或空批可跳过实际写入。
- `rollbackOperation(RollbackOperationArgs e)` 在部分异常分支标记回滚后即派发，不能证明物理回滚已经完成。
- `afterExecuteOperationTransaction(AfterOperationArgs e)` 是操作后处理。事务方法返回且后续流程允许时才派发。

## 插件内上下文方法

```java
// 引擎注入上下文后，在插件实例方法中使用
MainEntityType billType = this.billEntityType;  // kd.bos.entity.MainEntityType
Map<String, Object> meta = this.operateMeta;
OperationResult result = this.getOperationResult();

// 获取自定义参数
OperateOption options = this.getOption();  // kd.bos.dataentity.OperateOption
String customParam = options.getVariableValue("paramKey", "");

// 修改返回提示不等于执行校验、保存或回滚
result.setMessage("处理结果提示");
```

逐单错误使用 `addErrorInfo(OperateErrorInfo)`，业务校验优先使用校验器；`setSuccess(false)` 仅设置结果状态，不能代替事务异常或取消机制。以上类型、参数与结果方法以 [V7.0.1 操作插件](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/entity/plugin/IOperationServicePlugIn.html)及 [AbstractOperationResult](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/entity/operate/AbstractOperationResult.html) 为据，目标依赖仍须匹配。

## 示例代码

示例代码统一维护在模板文件中，直接参考：

- [OpPluginTemplate.java](../../../assets/OpPluginTemplate.java)

## 实践建议

1. **必须理解状态转换逻辑**
   - 单据状态有固定转换路径，不是任意转换
   - 同一操作绑定多个插件时避免重复状态转换

2. **按入口核对读写字段**
   - 区分下文的主键加载与直接传包。操作参数 `OperateOption` 的 key 与单据字段标识分开维护。

3. **注册与执行校验分开**
   - 在 `kd.bos.entity.validate.AbstractValidator` 的 `public void validate()` 中遍历 `getDataEntities()` 返回的 `ExtendedDataEntity[]`。用 `row.getDataEntity()` 取当前数据，用 `addErrorMessage(row, message)` 将错误归到对应单据。批量时记录当前数据索引。金额先核字段来源和默认值，见 [DynamicObject 的空值与零](../sdk/sdk-dynamic-object.md)。
   - 排查漏校验先确认页面已发请求。所核 7.0 服务端 `ValidationService` 遇普通错误仍可能执行后续校验器。检查前置条件、警告选项、分页和异常。重复消息可能被过滤，不能用提示条数推断调用次数。
   - `EntityOperateService` 在校验后按错误索引和 `OperateOptionConst.STRICTVALIDATION` 决定是否中止本次操作。核实调用方传值。非严格时仍可能回滚，用 `getSuccessPkIds()`、`getAllErrorOrValidateInfo()` 和回读结果逐单核实，不能只看 `isSuccess()`。
   - `beforeExecuteOperationTransaction` 更适合最后整理数据、轻量兜底校验与整体取消

4. **区分写库和提交**
   - 两个事件均位于本次操作的事务句柄内。核对实际写入、取消和异常分支。
   - 需要随主操作回滚的数据库更新必须参与该事务；外部服务、独立事务不因此获得回滚保护

5. **区分操作返回和事务提交**
   - 所核 7.0 的 `EntityOperateService` 走 `TX.required` 时可复用外层事务。内层关闭句柄可能只减引用计数，外层稍后仍可回滚。部分异常标记回滚、记录失败后正常返回，仍可能触发 after。
   - 须等提交成功才做的事，在目标事务有效时按实际版本登记 `TX.addCommitListener(CommitListener)`，区分 `onCommitted()` 和 `onRollbacked()`。原子更新留在同一事务。外部通知另核幂等、重试和收件结果。

## 字段准备取决于操作输入

按主键加载时在 `onPreparePropertys` 声明后续读写字段；直接传数据包的入口可能不触发此事件，检查调用方字段和类型。默认值、校验和权限逻辑必须放在覆盖实际入口的相应事件中。维护界面成功不能代替列表批量路径验证，缺字段不能用补 `null` 掩盖。

依据：[官方事件说明](https://vip.kingdee.com/knowledge/specialDetail/218022218066869248?category=238612178977499648&id=225567617954456832&type=Knowledge&productLineId=29&lang=zh-CN)；特殊操作按目标实现核验。[云端知识：入口差异、OperateOption 与真实 SDK 验证](https://chatgpt.com/space/page_0593e0f4842881918712cf78287b31fb)。

## 基础资料异步删除：区分操作返回与物理删除

官方《基础资料异步删除》标注 V5.0 新特性。先核目标基础资料是否开启同名单据参数、是否带状态字段及实际运行版本，不能按按钮名称推断执行方式。

| 配置/阶段 | 官方描述的结果 |
|---|---|
| 开关关闭 | 同步检查引用；有引用不能删，无引用才物理删除 |
| 开关开启、带状态资料接收删除 | 先禁用并记录删除标记；页面返回不等于物理记录已经消失 |
| 后台检查无引用 | 后续执行物理清除 |
| 后台检查存在引用 | 保留禁用状态且不允许启用；不能仅因记录仍在就判断任务卡住 |

后台异步删除不能从表单 `afterDoOperation` 推断完成，也不要再删一次。资料中的 `AfterTransAction` 不能直接作为 Java 方法名。目标 7.0 服务端签名如下。

| 所在对象 | 真实调用 |
|---|---|
| `AbstractOperationServicePlugIn` | `afterExecuteOperationTransaction(AfterOperationArgs e)` |
| `AfterOperationArgs`（继承 `OperationArgs`） | `e.getOperationKey()`；不是表单事件的 `getOperateKey()` |
| 操作插件实例 | `this.getOperationResult()`；不是 `e.getOperationResult()` |
| `AfterOperationArgs` | `e.getDataEntities()` 和 `e.getSelectedRows()` 分别核对，不能视为已提交项清单 |

核实真实操作、任务阶段和后台结果，再查引用关系、状态或删除标志与目标记录。返回成功和回调参数都不能单独证明异步删除完成。

“禁用资料不可删除”的业务校验可能阻止该后台任务继续删除。先定位具体校验及其业务用途，形成只影响已授权场景的调整方案；不能为修异步删除直接取消所有禁用校验、清引用或绕过平台强删。只读诊断先检查参数、已有校验和任务证据，不以批量删除试探原因。

依据：[基础资料异步删除](https://vip.kingdee.com/knowledge/319851087677120256?productLineId=29&isKnowledge=2&lang=zh-CN)，更新于 2026-07-30 12:23，2026-10-02 已登录读正文；[操作插件 V7.0.1](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/entity/plugin/IOperationServicePlugIn.html)、[AfterOperationArgs V7.0.1](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/entity/plugin/args/AfterOperationArgs.html)、[OperationArgs V7.0.1](https://dev.kingdee.com/sdk/Cosmic%20V7.0.1/javadoc/kd/bos/entity/plugin/args/OperationArgs.html)。文章的异步行为与本地 API 编译证据分别成立，未据此声明目标环境已运行验证。

## 常见坑位

### ❌ 把所有校验都堆进beforeExecuteOperationTransaction
- 这样会弱化校验器机制，后续复用和错误定位都更差
- 在 `onAddValidators` 注册校验器，在 `validate()` 执行业务规则，事务前事件只保留少量兜底检查。

### ❌ 把endOperationTransaction当成提交后
- 此事件仍在事务内，失败可进入回滚；已写库不等于已提交
- 即使到了 `afterExecuteOperationTransaction`，也要区分已完成的独立事务与仍待外层决定的事务。

### ❌ 多个操作绑定同一状态转换
```java
// 错误：一级审批和会审都在同意时调用审核通过操作
// 导致单据从"已提交"试图再转为"已审核"->失败

// 正确：应在工作流配置中区分不同路径，操作插件不重复
```

### ❌ 在afterExecuteOperationTransaction里修改单据
- 操作后仅修改内存对象不会自动持久化。
- 主操作需要保存的字段应在写库前准备；后续另行保存是独立动作，须明确其事务与失败处理

### ❌ 把空值直接判为漏加载
先核对调用入口、字段准备和实际数据包，区分字段未加载与业务值为空。

### ❌ 在操作插件里查询与操作无关的数据
- 操作插件应只关注当前操作的单据数据
- 复杂查询逻辑优先写在服务层

## 预置操作清单

系统预置的可绑定操作（其他操作不支持操作插件）：

| 操作 | 功能 |
|------|------|
| save | 保存单据到数据库 |
| saveandnew | 保存后清空界面进入新增 |
| statusconvert | 切换单据状态 |
| submit | 提交单据（状态→已提交） |
| submitandnew | 提交后新增 |
| unsubmit | 撤销提交（回到暂存） |
| audit | 审核（状态→已审核） |
| unaudit | 反审核（状态→暂存） |
| disable | 禁用 |
| enable | 启用 |
| invalid | 作废 |
| valid | 生效 |
| delete | 删除 |
| donothing | 空操作（用于触发事件流程） |
