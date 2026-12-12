# afterBindData - 绑定后控件状态与合法恢复

## 基本信息

| 属性 | 说明 |
|------|------|
| 所属接口 | AbstractFormPlugin |
| 触发时机 | 服务端数据绑定及指令构建后回调；不是浏览器绘制完成通知 |
| 方法签名 | `afterBindData(e: $.java.util.EventObject): void` |
| source | 当前 IFormView |

## 依据与状态合同

[官方 afterBindData 正文](https://vip.kingdee.com/knowledge/222741078570036480?productLineId=29&isKnowledge=2&lang=zh-CN)用于绑定后控制可用/可见性，不在此修改字段值。实际7.0构件中，`FormView.updateView`在本事件之后仍会处理隐藏/锁定无权控件，`BillView`也有后续字段权限初始化；不能把本回调当最终权限结果。

`setEnable`不是“只解除本插件的锁”：头字段指令会把 `lockControl` 写入控件元状态，真实 `FieldEdit.checkEditFieldStatus`读取该值时可先于其VIEW/设计锁位分支。后续权限规则仍可能重新限制，不能因此宣称权限绕过；也不能因为稍后有权限处理，就对暂存单无条件启用所有字段。命名行owner的出站分组不证明客户端按AND合并。

原有业务保留：暂存时按既有允许范围编辑四个头字段；提交后仅备注参与可编辑计算；审核/关闭用VIEW并隐藏三操作按钮；源单区域按来源显隐；已关联下游的分录数量和物料锁定。A/B/C/D只是原示例映射，须按真实元数据传入四种状态值。

恢复必须重新取得**排除本例旧输出的当前既有状态**，包括设计期、角色/字段权限、工作流、其他规则、合法页面操作状态及有序稳定行身份。不得缓存第一次权限快照，不得用当前 `isEnabled` 作为恢复依据，不得因撤回就强制EDIT。`setBillStatus`发送页面状态指令，不更新业务 `billstatus`、不执行反审核或授权。普通整页重绑的clear只清部分视图状态，并不证明元状态/锁状态全部清除。

## 完整示例代码

以下工厂接口是项目接入合同，不是平台API。`header`依次为supplier/billdate/currency/remark，`buttons`为save/submit/audit；`existing`须每次读同一版本既有规则且不能被本例的指令改变。字段、四状态映射、真实关联数量空值规则及普通分录完整性在validate中核实；本例要求linkedqty为非负BigDecimal，合法空值须由项目合同先解释，不能默认为未关联。树形/子分录与未确认客户端行映射不套用本例。

```typescript
import { AbstractBillPlugIn, IBillView, BillOperationStatus } from "@cosmic/bos-core/kd/bos/bill";
import { BigDecimal } from "@cosmic/bos-script/java/math";

interface ExistingControlState {
  // 基于当前页面/单据/主体/权限修订，排除本例以前发出的状态指令。
  key: string; display: BillOperationStatus; editable: boolean;
  header: boolean[]; buttons: boolean[]; sourceVisible: boolean;
  rows: { id: string; qty: boolean; material: boolean }[];
}
interface StatusControlContract {
  states: { draft: string; submitted: string; audited: string; closed: string };
  validate(plugin: AbstractBillPlugIn): void;
  // 必须核普通billentry完整模型行及当前客户端映射，不以当前页代全单。
  assertCompleteRows(plugin: AbstractBillPlugIn): void;
  identity(plugin: AbstractBillPlugIn): string;
  existing(plugin: AbstractBillPlugIn): ExistingControlState;
}

/** 当前既有规则与业务状态取交集；同页重绑重新计算，不从本例旧锁定反推权限。 */
function createStatusControlPlugin(c: StatusControlContract): AbstractBillPlugIn {
  return new class extends AbstractBillPlugIn {
    afterBindData(e: $.java.util.EventObject): void {
      super.afterBindData(e);
      c.validate(this);
      const states = [c.states.draft, c.states.submitted, c.states.audited, c.states.closed];
      if (states.some(s => !s) || new Set(states).size !== 4) throw new Error("单据状态映射不完整");
      const statesKey = JSON.stringify(states);
      const model = this.getModel();
      const view = this.getView();
      // 将适配器可复用的对象和数组复制为原始值；比较不依赖共享对象引用。
      const read = () => {
        c.assertCompleteRows(this);
        if (JSON.stringify([c.states.draft, c.states.submitted, c.states.audited, c.states.closed]) !== statesKey) {
          throw new Error("状态映射在绑定期间改变");
        }
        const raw = c.existing(this);
        const count = model.getEntryRowCount("billentry");
        const id = c.identity(this);
        const status = model.getValue("billstatus");
        const source = model.getValue("sourcebillno");
        if (!id || !raw.key || typeof raw.editable !== "boolean" ||
            typeof raw.sourceVisible !== "boolean" || raw.header.length !== 4 || raw.buttons.length !== 3 ||
            [...raw.header, ...raw.buttons].some(x => typeof x !== "boolean") || raw.rows.length !== count ||
            typeof status !== "string" || !states.includes(status) ||
            (source != null && typeof source !== "string")) throw new Error("控件既有规则或单据范围缺失");
        const displayValue = raw.display.getValue();
        if (!BillOperationStatus.values().some(v => v.getValue() === displayValue)) throw new Error("页面状态无效");
        const rows = raw.rows.map((row, i) => {
          if (!row.id || typeof row.qty !== "boolean" || typeof row.material !== "boolean") throw new Error("行状态不完整");
          const linked = model.getValue("linkedqty", i);
          if (!(linked instanceof BigDecimal) || linked.compareTo(BigDecimal.ZERO) < 0) throw new Error("关联数量未确认");
          return {id: row.id, qty: row.qty, material: row.material, linked: linked.toString()};
        });
        if (new Set(rows.map(r => r.id)).size !== count) throw new Error("分录身份重复");
        if (JSON.stringify([c.states.draft, c.states.submitted, c.states.audited, c.states.closed]) !== statesKey) {
          throw new Error("状态映射在读取期间改变");
        }
        return {id, status, source: source == null ? "" : source, key: raw.key, displayValue,
          editable: raw.editable, header: raw.header.slice(), buttons: raw.buttons.slice(),
          sourceVisible: raw.sourceVisible, rows};
      };
      const input = read();
      const inputKey = JSON.stringify(input);
      const assertCurrent = (): void => {
        if (JSON.stringify(read()) !== inputKey) throw new Error("控件状态设置期间数据或既有规则已变化");
      };
      const readonly = input.status === states[2] || input.status === states[3];
      const canEdit = !readonly && input.editable && input.displayValue !== BillOperationStatus.VIEW.getValue();
      const draft = input.status === states[0];
      const submitted = input.status === states[1];
      const headerAllowed = [draft, draft, draft, draft || submitted];
      const buttonAllowed = [draft, draft, submitted];
      const headers = ["supplier", "billdate", "currency", "remark"];
      const buttons = ["bar_save", "bar_submit", "bar_audit"];
      // VIEW仅是页面操作状态；A/B恢复到合同当前允许值，不能固定写EDIT。
      assertCurrent();
      (view as IBillView).setBillStatus(readonly ? BillOperationStatus.VIEW : BillOperationStatus.forValue(input.displayValue));
      for (let i = 0; i < headers.length; i++) {
        assertCurrent(); view.setEnable(canEdit && headerAllowed[i] && input.header[i], headers[i]);
      }
      for (let i = 0; i < buttons.length; i++) {
        assertCurrent(); view.setVisible(buttonAllowed[i] && input.buttons[i], buttons[i]);
      }
      assertCurrent(); view.setVisible(input.source !== "" && input.sourceVisible, "panel_source");
      for (let i = 0; i < input.rows.length; i++) {
        const row = input.rows[i];
        const unlinked = new BigDecimal(row.linked).compareTo(BigDecimal.ZERO) === 0;
        assertCurrent(); view.setEnable(canEdit && unlinked && row.qty, i, "qty");
        assertCurrent(); view.setEnable(canEdit && unlinked && row.material, i, "material");
      }
      assertCurrent();
    }
  }();
}
export { createStatusControlPlugin };
```

## 边界与验证

- 每次绑定重算所有受控头/行/按钮状态，linkedqty正数变0只解除本例的关联限制，仍与当前既有允许值相交。业务状态C/D的VIEW会在合法A/B上下文按合同恢复，不自行授予编辑权限。
- 读取完整快照后再发指令，每步核身份、数据和规则修订；这是漂移检测，不是锁或事务。途中异常可留下部分界面状态，应停止本次处理并重新加载核验，不能声称自动回滚。后插件仍可覆盖指令。
- 按钮显隐不替代操作服务验权；前端可用状态也不替代后台保存、提交、审核校验。应联测同页切单、撤回/反审核、关联数量变更、分页/排序、角色撤权与多插件次序。
- 实际JAR/声明可核服务端调用及状态存储；本地类型/算法验证不证明KingScript桥接、目标页面或客户端最终表现。
