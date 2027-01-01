package kd.cd.common;

import kd.bos.bill.OperationStatus;
import kd.bos.dataentity.OperateOption;
import kd.bos.dataentity.entity.DynamicObject;
import kd.bos.dataentity.resource.ResManager;
import kd.bos.dataentity.serialization.SerializationUtils;
import kd.bos.entity.datamodel.RowDataEntity;
import kd.bos.entity.datamodel.events.AfterAddRowEventArgs;
import kd.bos.entity.datamodel.events.AfterDeleteEntryEventArgs;
import kd.bos.entity.datamodel.events.AfterDeleteRowEventArgs;
import kd.bos.entity.datamodel.events.BizDataEventArgs;
import kd.bos.entity.datamodel.events.PropertyChangedArgs;
import kd.bos.entity.operate.result.OperationResult;
import kd.bos.form.CloseCallBack;
import kd.bos.form.ConfirmCallBackListener;
import kd.bos.form.FormShowParameter;
import kd.bos.form.IFormView;
import kd.bos.form.MessageBoxOptions;
import kd.bos.form.MessageBoxResult;
import kd.bos.form.ShowType;
import kd.bos.form.control.events.BeforeItemClickEvent;
import kd.bos.form.control.events.ItemClickEvent;
import kd.bos.form.events.AfterDoOperationEventArgs;
import kd.bos.form.events.BeforeClosedEvent;
import kd.bos.form.events.BeforeDoOperationEventArgs;
import kd.bos.form.events.ClosedCallBackEvent;
import kd.bos.form.events.MessageBoxClosedEvent;
import kd.bos.form.events.PreOpenFormEventArgs;
import kd.bos.form.field.events.BeforeF7SelectEvent;
import kd.bos.form.operate.AbstractOperate;
import kd.bos.list.ListShowParameter;
import kd.bos.orm.query.QCP;
import kd.bos.orm.query.QFilter;
import kd.cd.common.form.FormUtils;
import kd.cd.common.form.ShowParameterUtils;
import kd.cd.common.plugin.AbstractFormPluginExt;
import kd.cd.common.util.DynamicObjectUtils;
import kd.cd.core.util.CharSequenceUtils;
import kd.cd.core.util.CollectionUtils;

import java.util.EventObject;
import java.util.List;
import java.util.Set;

/**
 * 表单/单据/基础资料插件骨架模板。
 * 该类仅用于示例写法，生成后请按实际业务删除无用事件并替换占位常量。
 * <p>
 * 低频事件（分录移动/置顶/拖拽/合计、导入、定时器、自定义事件等）已省略，
 * 需要时请查阅 references/base/plugin/plugin-form.md 获取方法签名。
 * <pre>
 * 方法索引（按需保留，各方法下方有参数/用途说明）
 * 生命周期：initialize / registerListener / preOpenForm / beforeClosed
 * 数据：createNewData / afterCreateNewData / beforeBindData / afterBindData / afterCopyData
 * 菜单：beforeItemClick / itemClick；操作：beforeDoOperation / afterDoOperation
 * 字段：propertyChanged；回调：confirmCallBack / closedCallBack
 * F7：beforeF7Select；分录：afterAddRow / afterDeleteRow / afterDeleteEntry
 * </pre>
 * @template FormPluginTemplate
 * @extends AbstractFormPluginExt (kd.cd.common.plugin)
 * @highFreqEvents afterBindData, propertyChanged, beforeDoOperation, afterDoOperation, itemClick, closedCallBack
 * @medFreqEvents registerListener, beforeF7Select, confirmCallBack, afterCreateNewData, afterAddRow, beforeClosed
 * @relatedDocs references/adv/plugin-base.md, references/base/plugin/plugin-form.md
 */
public class FormPluginTemplate extends AbstractFormPluginExt {

    // 接收父页初值并触发联动的字段。
    private static final String KEY_1 = "key1";

    // 接收联动值的目标字段。
    private static final String KEY_2 = "key2";

    // 传递操作参数的控件标识。
    private static final String KEY_3 = "key3";

    // 监听表单菜单的主工具栏。
    private static final String TB_MAIN = "tbmain";

    // 第一组附加菜单所在的工具栏。
    private static final String TB_MAIN_1 = "tbmain1";

    // 第二组附加菜单所在的工具栏。
    private static final String TB_MAIN_2 = "tbmain2";

    // 新建时读取选中行的分录。
    private static final String ENTRY_KEY_1 = "entrykey1";

    // 同时监听行点击的另一组分录。
    private static final String ENTRY_KEY_2 = "entrykey2";

    // 选值弹窗的表单标识。
    private static final String FORM_ID_F7 = "billformid1";

    // 模态窗的目标表单。
    private static final String FORM_ID_MODAL = "billformid2";

    // 识别子页面关闭事件的回调标识。
    private static final String CLOSE_ACTION_ID = "actionid";

    // 识别确认框返回结果的回调标识。
    private static final String CONFIRM_CALLBACK_ID = "callbackid1";

    // 父子页传递初值的参数名。
    private static final String CUSTOM_PARAM_KEY = "key";

    // 打开子页时传入的示例值。
    private static final String CUSTOM_PARAM_VALUE = "val2";

    // 子页确认后允许继续操作，回调时先重置。
    private static final String PAGE_CACHE_SUBMIT_FLAG = "submitflag";

    // 打开确认页前暂存的操作标识，供回调恢复操作。
    private static final String PAGE_CACHE_OPERATE_KEY = "operatekey";

    // 子页允许父页继续操作的返回值。
    private static final String RETURN_DATA_CONTINUE = "continueoperate";

    // 绑定前读取的单据编号。
    private static final String FIELD_BILL_NO = "billno";

    // 新增默认值和选值过滤共用的示例编码。
    private static final String FILTER_VALUE_A = "A";

    // 传给操作插件的示例参数值。
    private static final String OPTION_VAR_VALUE = "value1";

    // 表单提示的多语言资源应用。
    private static final String RES_APP_ID = "kd-cd-common-template";

    // ===== 生命周期事件 =====

    /**
     * 视图注入后的轻量初始化，可能随请求重建再次执行。
     * 缓存仅在键缺失时设默认值，保留页面此前恢复的业务状态。
     */
    @Override
    public void initialize() {
        super.initialize();
        if (this.getPageCache().get(PAGE_CACHE_SUBMIT_FLAG) == null) {
            this.getPageCache().put(PAGE_CACHE_SUBMIT_FLAG, "false");
        }
    }

    /**
     * 在当前控件实例上注册菜单、点击、F7、超链接及分录行监听。
     * EventObject 为通用参数；同一路径避免重复 add，不假定每页仅调用一次。
     */
    @Override
    public void registerListener(EventObject e) {
        super.registerListener(e);
        // 注册按钮、菜单、F7（基础资料/引用数据选择控件）等监听。
        this.addBeforeF7SelectListeners(KEY_1, KEY_2, KEY_3);
        this.addItemClickListeners(TB_MAIN, TB_MAIN_1, TB_MAIN_2);
        this.addClickListeners(KEY_1, KEY_2, KEY_3);
        this.addHyperClickListeners(KEY_1, KEY_2, KEY_3);
        this.addEntryRowClickListeners(ENTRY_KEY_1, ENTRY_KEY_2, KEY_3);
    }

    /** 表单打开前用 getFormShowParameter() 调整参数，按父页面 ID 判断传参来源。 */
    @Override
    public void preOpenForm(PreOpenFormEventArgs e) {
        super.preOpenForm(e);
        // 打开前参数处理示例。
        FormShowParameter fsp = e.getFormShowParameter();
        String parentPageId = fsp.getParentPageId();
        IFormView parentView = FormUtils.getViewByPageId(parentPageId);
        if (parentView != null) {
            Object value = parentView.getModel().getValue(KEY_1);
            fsp.setCustomParam(CUSTOM_PARAM_KEY, value);
        }
    }

    /** 关闭前检查是否需要回传数据，校验失败可用 e.setCancel(true) 保留当前页。 */
    @Override
    public void beforeClosed(BeforeClosedEvent e) {
        super.beforeClosed(e);
        if ("true".equals(this.getView().getPageCache().get(PAGE_CACHE_SUBMIT_FLAG))) {
            this.getView().returnDataToParent(RETURN_DATA_CONTINUE);
            return;
        }
    }

    // ===== 数据创建/绑定事件 =====

    /**
     * 新建数据包阶段，可自定义构建逻辑；BizDataEventArgs 为数据事件参数。
     * 本例把打开参数转入页面缓存，供初始赋值使用。
     */
    @Override
    public void createNewData(BizDataEventArgs e) {
        super.createNewData(e);
        Object value = getView().getFormShowParameter().getCustomParams().get(CUSTOM_PARAM_KEY);
        if (value != null) {
            getView().getPageCache().put(CUSTOM_PARAM_KEY, String.valueOf(value));
        }
    }

    /**
     * 新数据包完成后设置字段默认值、处理分录初始数据。
     * 此时字段赋值不触发 propertyChanged；所需初始计算必须显式完成。
     */
    @Override
    public void afterCreateNewData(EventObject e) {
        super.afterCreateNewData(e);
        getModel().setValue(KEY_1, getView().getPageCache().get(CUSTOM_PARAM_KEY));
        getModel().setValue(KEY_2, FILTER_VALUE_A);
        List<DynamicObject> selectRowsEntity = getEntrySelectRowsEntity(ENTRY_KEY_1);
        if (CollectionUtils.isNotEmpty(selectRowsEntity)) {
            Set<Object> pks = DynamicObjectUtils.setOf(selectRowsEntity, "id");
            getView().getPageCache().put("selectedEntryIds", SerializationUtils.toJsonString(pks));
        }
    }

    /**
     * 生成前端刷新指令前，调整参与绑定的精度等视图属性。
     * 直接 setEnable/setVisible 放 afterBindData；此时改字段会置数据修改标志。
     * 新建默认值和初始计算放 afterCreateNewData，本例只记录绑定前值。
     */
    @Override
    public void beforeBindData(EventObject e) {
        super.beforeBindData(e);
        // 本例只记录绑定前数据；新建赋值与直接控件状态分别放在对应事件。
        log.info("beforeBindData: billNo={}", getModel().getValue(FIELD_BILL_NO));
    }

    /**
     * 服务端数据绑定后，根据已有数据设置可见、可编辑等界面状态。
     * 此回调不证明浏览器已经完成渲染，不在此补初始化字段赋值。
     */
    @Override
    public void afterBindData(EventObject e) {
        super.afterBindData(e);
        // 设置可见/隐藏状态。
        getView().setVisible(true, KEY_1, KEY_2, KEY_3);
        // 设置可编辑/锁定状态。
        getView().setEnable(false, KEY_1, KEY_2, KEY_3);
    }

    /** 复制后清除新单不应沿用的单号和日期。 */
    @Override
    public void afterCopyData(EventObject e) {
        super.afterCopyData(e);
        getModel().setValue(KEY_1, null);
        getModel().setValue(KEY_2, FILTER_VALUE_A);
    }

    // ===== 菜单/按钮事件 =====

    /** 菜单执行前按 getItemKey() 校验，必要时用 evt.setCancel(true) 取消。 */
    @Override
    public void beforeItemClick(BeforeItemClickEvent evt) {
        super.beforeItemClick(evt);
        String itemKey = evt.getItemKey();
        if (KEY_1.equals(itemKey)) {
            Object currentValue = getModel().getValue(KEY_1);
            if (currentValue == null) {
                evt.setCancel(true);
                getView().showErrorNotification(String.format(
                        ResManager.loadKDString("%s 不能为空", "FormPluginTemplate_0", RES_APP_ID),
                        KEY_1
                ));
            }
        } else if (KEY_2.equals(itemKey)) {
            getView().getPageCache().put("lastMenuKey", KEY_2);
        }
    }

    /** 菜单执行后按菜单项标识打开表单、列表或确认框。 */
    @Override
    public void itemClick(ItemClickEvent evt) {
        super.itemClick(evt);
        String itemKey = evt.getItemKey();
        if (KEY_1.equals(itemKey)) {
            // f7弹窗
            ListShowParameter lsp = ShowParameterUtils.getF7List(FORM_ID_F7, true);
            getView().showForm(lsp);
            // 普通单据/动态表单弹窗
            FormShowParameter fsp = ShowParameterUtils.getForm(FORM_ID_MODAL, OperationStatus.ADDNEW, ShowType.Modal, "500px", "300px");
            fsp.setCustomParam(CUSTOM_PARAM_KEY, CUSTOM_PARAM_VALUE);
            fsp.setCloseCallBack(new CloseCallBack(this, CLOSE_ACTION_ID));
            getView().showForm(fsp);
            // 确认框弹窗
            ConfirmCallBackListener confirmCallBackListener = new ConfirmCallBackListener(CONFIRM_CALLBACK_ID, this);
            this.getView().showConfirm(
                    ResManager.loadKDString("xxxxxx，请确认是否使用xxx功能", "FormPluginTemplate_1", RES_APP_ID),
                    MessageBoxOptions.YesNo,
                    confirmCallBackListener
            );
        } else if (KEY_2.equals(itemKey)) {
            getView().showTipNotification(String.format(
                    ResManager.loadKDString("点击了菜单：%s", "FormPluginTemplate_2", RES_APP_ID),
                    KEY_2
            ));
        }
    }

    // ===== 操作事件 =====

    /** 系统校验前按操作类型补充参数或取消操作。复杂校验交给校验器。 */
    @Override
    public void beforeDoOperation(BeforeDoOperationEventArgs args) {
        super.beforeDoOperation(args);
        String opKey = getOpKey(args);
        if (KEY_1.equals(opKey)) {
            if (getValue(KEY_1) == null) {
                args.setCancel(true);
                getView().showErrorNotification(String.format(
                        ResManager.loadKDString("%s 未填写，不能执行操作", "FormPluginTemplate_3", RES_APP_ID),
                        KEY_1
                ));
            }
        } else if (KEY_2.equals(opKey)) {
            AbstractOperate operate = getOperate(args);
            OperateOption option = operate.getOption();
            option.setVariableValue(KEY_3, OPTION_VAR_VALUE);
            getView().getPageCache().put(PAGE_CACHE_OPERATE_KEY, opKey);
        }
    }

    /** 操作完成后核实 getOperationResult()，成功后再刷新或关闭。 */
    @Override
    public void afterDoOperation(AfterDoOperationEventArgs args) {
        super.afterDoOperation(args);
        String opKey = getOpKey(args);
        OperationResult operationResult = args.getOperationResult();
        if (KEY_1.equals(opKey) && operationResult.isSuccess()) {
            getView().showSuccessNotification(String.format(
                    ResManager.loadKDString("操作成功：%s", "FormPluginTemplate_4", RES_APP_ID),
                    KEY_1
            ));
        } else if (KEY_2.equals(opKey) && operationResult.isSuccess()) {
            getView().showTipNotification(String.format(
                    ResManager.loadKDString("操作完成：%s", "FormPluginTemplate_5", RES_APP_ID),
                    KEY_2
            ));
        }
    }

    // ===== 字段变化事件 =====

    /** 模型更新后按字段处理联动。批量变更须遍历 e.getChangeSet()，逐项核对行号及新旧值。简单联动优先用公式。 */
    @Override
    public void propertyChanged(PropertyChangedArgs e) {
        super.propertyChanged(e);
        // 字段联动：值改变后触发（保持轻量，避免重查询）。
        // 下例保留项目 helper 用法；适配批量联动前核对 helper 合同，并逐条处理完整变更集合。
        // 当前分录与父分录行号按实体结构选择，不能相互替代。
        String name = e.getProperty().getName();
        int changedRowIndex = getChangedRowIndex(e);
        // 父分录变更行 index。
        int parentChangedRowIndex = getParentChangedRowIndex(e);
        // 变更后值（按需使用）。
        Object changedNewValue = getChangedNewValue(e);
        // 变更前值（按需使用）。
        Object changedOldValue = getChangedOldValue(e);
        if (KEY_1.equals(name)) {
            Object value = getValue(KEY_1, changedRowIndex);
            getModel().setValue(KEY_2, value, parentChangedRowIndex);
        } else if (KEY_2.equals(name)) {
            getView().showTipNotification(String.format(
                    ResManager.loadKDString("字段 %1$s 已变更，新值=%2$s, 旧值=%3$s", "FormPluginTemplate_6", RES_APP_ID),
                    KEY_2,
                    changedNewValue,
                    changedOldValue
            ));
        }
    }

    // ===== 回调/弹框事件 =====

    /** 按回调 ID 区分确认框，读取用户选择。 */
    @Override
    public void confirmCallBack(MessageBoxClosedEvent evt) {
        super.confirmCallBack(evt);
        String callBackId = evt.getCallBackId();
        if (CONFIRM_CALLBACK_ID.equals(callBackId)) {
            if (MessageBoxResult.Yes.equals(evt.getResult())) {
                getView().showSuccessNotification(ResManager.loadKDString("用户已确认执行后续逻辑", "FormPluginTemplate_7", RES_APP_ID));
            }
        }
    }

    /** 子页面关闭后按动作标识读取返回数据。 */
    @Override
    public void closedCallBack(ClosedCallBackEvent e) {
        super.closedCallBack(e);
        // 子页面关闭回调。
        String actionId = e.getActionId();
        if (CLOSE_ACTION_ID.equals(actionId)) {
            this.getView().getPageCache().put(PAGE_CACHE_SUBMIT_FLAG, "false");
            String returnData = (String) e.getReturnData();
            // 字符串判空
            if (CharSequenceUtils.equals(RETURN_DATA_CONTINUE, returnData)) {
                this.getView().getPageCache().put(PAGE_CACHE_SUBMIT_FLAG, "true");
                String operateKey = this.getView().getPageCache().get(PAGE_CACHE_OPERATE_KEY);
                this.getView().invokeOperation(operateKey);
            }
        }
    }

    // ===== F7 过滤事件 =====

    /** 基础资料选择前按字段向 getCustomQFilters() 追加过滤。 */
    @Override
    public void beforeF7Select(BeforeF7SelectEvent e) {
        super.beforeF7Select(e);
        // F7（基础资料/引用数据选择控件）打开前设置过滤条件。
        String name = e.getProperty().getName();
        if (KEY_1.equals(name)) {
            List<QFilter> customQFilters = e.getCustomQFilters();
            QFilter newFilter = new QFilter(KEY_1, QCP.equals, FILTER_VALUE_A);
            customQFilters.add(newFilter);
        } else if (KEY_2.equals(name)) {
            e.getCustomQFilters().add(new QFilter(KEY_2, QCP.not_equals, "forbid"));
        }
    }

    // ===== 分录增删改事件 =====

    /** 新增分录按 getRowDataEntities() 中的实际行号初始化。getInsertRow() 可能为 -1。 */
    @Override
    public void afterAddRow(AfterAddRowEventArgs e) {
        super.afterAddRow(e);
        for (RowDataEntity row : e.getRowDataEntities()) {
            int rowIndex = row.getRowIndex();
            getModel().setValue(KEY_1, 1, rowIndex);
            getModel().setValue(KEY_2, FILTER_VALUE_A, rowIndex);
        }
    }

    /** 删除行后按 getRowIndexs() 返回的行号处理清理与汇总。 */
    @Override
    public void afterDeleteRow(AfterDeleteRowEventArgs e) {
        super.afterDeleteRow(e);
        int[] rowIndexs = e.getRowIndexs();
        getView().showTipNotification(String.format(
                ResManager.loadKDString("已删除了：%s行分录", "FormPluginTemplate_8", RES_APP_ID),
                rowIndexs.length
        ));
    }

    /** 清空分录后按 getEntryKey() 确认受影响的分录。 */
    @Override
    public void afterDeleteEntry(AfterDeleteEntryEventArgs e) {
        super.afterDeleteEntry(e);
        getModel().setValue(KEY_3, 0);
    }

}
