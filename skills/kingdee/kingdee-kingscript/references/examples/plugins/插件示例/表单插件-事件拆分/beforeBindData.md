# beforeBindData - 绑定数据前操作

## 事件合同与适用范围

实际插件签名为 `beforeBindData(e: $.java.util.EventObject): void`，事件源是当前视图。已核构件的 `FormView.updateView()` 每次都会先派发本事件，再绑定数据、派发 `afterBindData`；不能把它当作仅执行一次的新增事件，也不能在其中再调用 `updateView()`。父默认方法为空，保留 `super` 不代表平台替插件做了初始化。

官方正文把该事件定位在生成前端字段/控件指令前。实际字段修改标志还受外层初始化状态影响，不承诺“赋值必定变脏”或“初始化绝不变脏”。`setValue` 会进入字段类型、值改变和规则处理，多次赋值不是事务。需要直接改变客户端控件状态时另核绑定后事件，不能用本例换算逻辑推导控件状态时机。

## 业务场景与接入合同

保留“组织和币种取率 → 汇率头字段 → 每行本位币金额 → 本位币合计”的能力，但只用于**业务已明确允许自动初始化的新建数据包**。历史、人工汇率、复制/导入已有金额、查看/审核单据均保留原值；已存在汇率、默认值或单据状态不能单独证明可覆盖。普通新增字段初始化优先选择合适的创建事件；确需在首次绑定前使用已加载完整分录时才接入此工厂。

`ExchangeContract` 是项目接入接口，不是平台API。必须用实际元数据和既有业务规则实现：

- `canInitialize` 确认真实新增来源、人工/历史标志及可覆盖范围；失败不能放行。`basis` 从真实组织、币种基础资料主键和组织本位币配置取得基准，不以 `isbasecurrency=true` 推断唯一目标币别；主键按原类型无损编码。
- `basis.key` 含组织、源/目标币种、汇率类型、单据业务日期及时区、存储单位和换算方向；不使用运行时 `new Date()` 替代业务日期。它只描述输入，不能因本插件写目标金额而改变。`filters` 包含实际生效/失效区间、状态和全部业务范围，至多一个有效汇率；无记录、并列、零负值均拒绝，不使用首条或静默沿用旧率。
- 本例读取的是**平台汇率实体**，不是外部接口。`rateValue` 必须已满足“本位币存储单位/原币存储单位”的直接乘数合同；不同报价单位或倒数汇率须先实现并验证转换协议，不能只改字段名套用。同币同单位才取1。
- `assertCompleteEntry` 确认全部目标分录已加载；分批/懒加载、树形/子分录要单独实现。`inputIdentity` 含本页数据包身份、业务版本及有序稳定行身份，不以焦点行号或全部为0的新行主键代替。禁止用修改标志这种会随目标赋值变化的值作为输入身份。
- 本例采用配置精度、`HALF_UP`逐行舍入后求和；空原币金额必须明确选择按0换算或拒绝，不保留旧本位币金额参与合计。若项目采用汇总后舍入，应替换并验证整套计算合同。

## 换算工厂示例

先按合同生成全部计划值、核定输入和旧目标未变化，再写汇率、行金额、合计并核对最终结果。接入模块实现合同后导出 `createExchangeRatePlugin(contract)` 的返回实例；不要原样注册此工厂文件。

```typescript
import { AbstractBillPlugIn } from "@cosmic/bos-core/kd/bos/bill";
import { QueryServiceHelper } from "@cosmic/bos-core/kd/bos/servicehelper";
import { QFilter } from "@cosmic/bos-core/kd/bos/orm/query";
import { DynamicObject } from "@cosmic/bos-core/kd/bos/dataentity/entity";
import { BigDecimal } from "@cosmic/bos-script/java/math";

interface ExchangeBasis {
  // 无损编码的组织/原币/真实组织本位币/汇率类型/业务日期及时区/单位/方向。
  key: string;
  sameCurrencyAndUnit: boolean;
  filters: QFilter[];
}
interface ExchangeContract {
  entry: string; amount: string; localAmount: string; rate: string; total: string;
  rateEntity: string; rateValue: string; rateOrder: string;
  scale: number; nullAmount: "zero" | "reject";
  // 仅允许明确自动初始化的新单；人工、复制、导入、历史、查看/审核均false。
  canInitialize(plugin: AbstractBillPlugIn): boolean;
  // 只含换算输入，不能随本插件写入rate/localAmount/total而改变；缺基准抛错。
  basis(plugin: AbstractBillPlugIn): ExchangeBasis;
  // 当前完整数据包的身份、版本及有序稳定行身份；不能只返回行号或数据库0主键。
  inputIdentity(plugin: AbstractBillPlugIn): string;
  assertCompleteEntry(plugin: AbstractBillPlugIn): void;
  validate(plugin: AbstractBillPlugIn): void;
}

/** 金额只接受已核字段的BigDecimal；不能用JS number做金额计算。 */
function exchangeDecimal(value: unknown): BigDecimal | null {
  if (value == null) return null;
  if (!(value instanceof BigDecimal)) throw new Error("金额或汇率字段类型不符合合同");
  return value;
}

/** 新建数据包一次换算；绑定重入与失败由页面缓存隔离，不进行保存或递归刷新。 */
function createExchangeRatePlugin(c: ExchangeContract): AbstractBillPlugIn {
  return new class extends AbstractBillPlugIn {
    beforeBindData(e: $.java.util.EventObject): void {
      super.beforeBindData(e);
      const cache = this.getView().getPageCache();
      const guard = "example.exchange.init";
      // 本页面只允许一次自动初始化。重新加载另一单据亦不自动重算，需独立显式入口。
      if (cache.get(guard) != null) return;
      let writing = false;
      cache.put(guard, "active");
      try {
        c.validate(this);
        if (!Number.isInteger(c.scale) || c.scale < 0 || c.scale > 18 ||
            !["zero", "reject"].includes(c.nullAmount)) throw new Error("换算精度或空金额规则缺失");
        if (!c.canInitialize(this)) { cache.put(guard, "preserved"); return; }
        const b = c.basis(this);
        if (!b.key) throw new Error("换算基准缺失");
        const basisKey = b.key;
        c.assertCompleteEntry(this);
        const model = this.getModel();
        const count = model.getEntryRowCount(c.entry);
        const amounts: (BigDecimal | null)[] = [];
        const oldOutputs: (BigDecimal | null)[] = [];
        const identity = c.inputIdentity(this);
        if (!identity) throw new Error("单据和分录身份不完整");
        const oldRate = exchangeDecimal(model.getValue(c.rate));
        const oldTotal = exchangeDecimal(model.getValue(c.total));
        for (let i = 0; i < count; i++) {
          const a = exchangeDecimal(model.getValue(c.amount, i));
          if (a == null && c.nullAmount === "reject") throw new Error("原币金额未填完整");
          amounts.push(a); oldOutputs.push(exchangeDecimal(model.getValue(c.localAmount, i)));
        }
        const same = (a: BigDecimal | null, d: BigDecimal | null): boolean =>
          a == null ? d == null : d != null && a.compareTo(d) === 0;
        const assertInputs = (): void => {
          const now = c.basis(this);
          c.assertCompleteEntry(this);
          if (now == null || now.key !== basisKey || c.inputIdentity(this) !== identity ||
              model.getEntryRowCount(c.entry) !== count) throw new Error("换算期间单据或基准已改变");
          for (let i = 0; i < count; i++) {
            if (!same(amounts[i], exchangeDecimal(model.getValue(c.amount, i)))) throw new Error("换算期间原币金额已改变");
          }
        };
        let rate = BigDecimal.ONE;
        if (!b.sameCurrencyAndUnit) {
          if (!b.filters.length || !c.rateOrder) throw new Error("汇率有效区间和唯一性规则未配置");
          // filters必须已限组织、双方币种、类型、业务日期生效区间和有效状态；两条即歧义。
          const rows = QueryServiceHelper.query(c.rateEntity, c.rateValue + " as init_rate", b.filters, c.rateOrder, 2);
          if (rows == null || rows.size() !== 1) throw new Error("没有唯一适用汇率");
          const value = exchangeDecimal((rows.get(0) as DynamicObject).get("init_rate"));
          if (value == null || value.compareTo(BigDecimal.ZERO) <= 0) throw new Error("汇率必须为正数");
          rate = value;
        }
        // 合同规定rate为每一原币存储单位对应的本位币存储单位；逐行舍入后再相加。
        const planned = amounts.map(a => (a == null ? BigDecimal.ZERO : a).multiply(rate)
          .setScale(c.scale, BigDecimal.ROUND_HALF_UP));
        let total = BigDecimal.ZERO;
        for (const amount of planned) total = total.add(amount);
        assertInputs();
        if (!same(oldRate, exchangeDecimal(model.getValue(c.rate))) ||
            !same(oldTotal, exchangeDecimal(model.getValue(c.total))) ||
            oldOutputs.some((a, i) => !same(a, exchangeDecimal(model.getValue(c.localAmount, i))))) {
          throw new Error("换算期间目标金额已改变");
        }
        const write = (field: string, value: BigDecimal, row?: number): void => {
          assertInputs(); writing = true;
          if (row == null) model.setValue(field, value); else model.setValue(field, value, row);
          assertInputs();
        };
        write(c.rate, rate);
        for (let i = 0; i < count; i++) write(c.localAmount, planned[i], i);
        write(c.total, total);
        if (!same(rate, exchangeDecimal(model.getValue(c.rate))) ||
            !same(total, exchangeDecimal(model.getValue(c.total))) ||
            planned.some((a, i) => !same(a, exchangeDecimal(model.getValue(c.localAmount, i))))) {
          throw new Error("字段联动改变了换算结果");
        }
        cache.put(guard, "done");
      } catch (error) {
        cache.put(guard, "failed");
        // setValue联动可能已经部分生效，不自行写回旧值或自动重试。
        throw new Error(writing ? "汇率换算未完成，可能已有部分赋值，请关闭重开并核对后处理" :
          "汇率初始化未执行，请核对币种、组织、业务日期、金额和适用汇率");
      }
    }
  }();
}
export { createExchangeRatePlugin };
```

## 重入、失败和验证边界

页面缓存只用于本页面一次自动初始化，使用独占key，`active/preserved/done/failed` 均禁止绑定时再算；不是跨页面幂等或授权凭据。保留状态下后续新增行、换组织/币别/日期、用户改金额均应由独立明确的重算入口或既有规则处理，不依赖重复绑定。关闭重开会清该门禁，是否仍可初始化由真实单据状态与来源重新决定。

不在本事件里调用 `updateView`，不把总额再次从可能混有旧值的模型行累加。每次写入前后核输入与行顺序，最终检查全部输出；字段联动、插件、取消或异常可能造成部分赋值，示例抛出明确错误并禁止同页自动重试，不宣称回滚，也不能用再次写旧值代替事务。真实项目还须验证失败后保存的阻断/纠正路径以及与其他插件的执行顺序。

依据：[官方 beforeBindData 正文](https://vip.kingdee.com/knowledge/222740062122405120)。SDK声明与纯本地测试仅验证签名、计算及分支；KingScript桥接、完整平台初始化、真实汇率查询、权限和规则联动须在目标环境单独验证。
