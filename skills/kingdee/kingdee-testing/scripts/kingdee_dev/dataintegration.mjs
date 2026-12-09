async function operateDataIntegrationWizard() {
    const owner = "isc_data_copy";
    const list = await openList(owner);
    await action(list, "", "loadData");
    const result = await invokeNativeToolbar(list, { owner, view: "list", operation: "data_copy_guide", button: "data_copy_guide2" });
    const wizard = form(result, "isc_dc_guide");
    const loaded = await action(wizard, "", "loadData");
    const selections = ["billlistap", "billlistap1", "billlistap3", "billlistap11"];
    if (selections.some(key => !findObject(loaded, item => item.k === key && item.data))) {
        throw new Error("DEV 向导未返回完整的源和目标系统及对象选择器");
    }
    const missingSource = await action(wizard, "btnnext", "click", [], [{}, []], true);
    if (!JSON.stringify(missingSource).includes("请选择源对象")) {
        throw new Error("DEV 向导没有拒绝未选择源对象的操作");
    }
    step("data-integration-wizard-loaded", { form: "isc_dc_guide", selections, sourceRequired: true });
    if (!context.source) return;

    const base = wizardSubview([loaded, result], "base_info");
    await action(base, "", "loadData");
    await selectWizardSide(wizard, "src", "billlistap", "billlistap1", context.source);
    await action(wizard, "btnnext", "click", [], [{}, []]);
    const missingTarget = await action(wizard, "btnnext", "click", [], [{}, []], true);
    if (!JSON.stringify(missingTarget).includes("请选择目标对象")) {
        throw new Error("DEV 向导没有拒绝未选择目标对象的操作");
    }
    await selectWizardSide(wizard, "tar", "billlistap3", "billlistap11", context.target);
    const confirmed = await action(wizard, "btnnext", "click", [], [{}, []]);
    for (const [key, resource] of [["source_schema", context.source.entity], ["target_schema", context.target.entity]]) {
        const confirmation = findObject(confirmed, item => item.k === key &&
            (String(item.v?.id) === resource.id || (JSON.stringify(item.v) ?? "").includes(resource.code)));
        if (!confirmation) throw new Error("DEV 向导基本信息未回读指定对象：" + key);
    }
    step("data-integration-wizard-objects-confirmed", { source: context.source.entity.code,
        target: context.target.entity.code, targetRequired: true });
    if (!context.plan) return;

    const mapping = wizardSubview([loaded, result], "field_mapping");
    const initial = await action(mapping, "", "loadData");
    const plan = context.plan;
    await action(base, "", "updateValue", [], [{}, [
        { k: "number", v: plan.code, r: -1 }, { k: "name", v: { zh_CN: plan.name }, r: -1 },
        { k: "mode", v: plan.mode, r: -1 },
        ...Object.entries(plan.options).map(([k, v]) => ({ k, v, r: -1 })),
    ]]);
    await action(wizard, "btnnext", "click", [], [{}, []]);
    if (Object.keys(plan.options).length) {
        await action(mapping, "", "updateValue", [], [{},
            Object.entries(plan.options).map(([k, v]) => ({ k, v, r: -1 }))]);
    }
    await writeIntegrationPlanEntries(mapping, initial, plan);
    const actions = wizardSubview([loaded, result], "action");
    const actionInitial = await action(actions, "", "loadData");
    const actionStage = await action(wizard, "btnnext", "click", [], [{}, []]);
    step("data-integration-wizard-save-sent", { code: plan.code });
    if (plan.targetActions.length) {
        await writeIntegrationTargetActions(actions, [actionStage, actionInitial], plan.targetActions);
    }
    if (plan.targetActions.length || context.trigger) {
        await action(wizard, "btnnext", "click", [], [{}, []]);
        step("data-integration-wizard-actions-saved", { code: plan.code, actions: plan.targetActions.length });
    }
    if (context.trigger) await finishWizardTrigger(wizard, [loaded, result], context.trigger);
}

function wizardSubview(response, stepKey, formId = "isc_data_copy_guide") {
    const child = findObject(response, item => item.formId === formId &&
        typeof item.pageId === "string" && item.pageId.startsWith(stepKey));
    if (!child) throw new Error("DEV 向导未返回子页面：" + stepKey);
    return rememberNativePage(child.pageId, formId, false, child.appId);
}

async function finishWizardTrigger(wizard, response, trigger) {
    const id = wizardSubview(response, "trigger", "isc_trigger_guide");
    const loaded = await action(id, "", "loadData");
    await selectTriggerType(id, loaded, trigger.type);
    const fields = { number: trigger.code, name: { zh_CN: trigger.name }, ...trigger.options };
    await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
    const saved = await action(wizard, "btnover", "click", [], [{}, []]);
    const prompt = findObject(saved, item => item.id === "createCompleted" &&
        typeof item.msg === "string" && item.msg.includes("集成方案保存成功"));
    if (!prompt) throw new Error("DEV 未确认向导启动方案已保存");
    const closed = await action(id, "", "close");
    if (!closed.some(item => item.a === "closeWindow")) throw new Error("DEV 未确认关闭向导中的启动方案页签");
    await action(wizard, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [{}, []]);
    step("data-integration-wizard-trigger-save-sent", { code: trigger.code });
}

async function selectWizardSide(wizard, side, systems, entities, resources) {
    await selectWizardRow(wizard, "search" + side + "source", systems, "isc_data_source_id", resources.system);
    await selectWizardRow(wizard, "search" + side + "meta", entities, "isc_metadata_schema_id", resources.entity);
}

async function selectWizardRow(wizard, search, list, idColumn, record) {
    const result = await action(wizard, search, "search", [[record.code]], [{ [search]: record.code }, []]);
    const data = findObject(result, item => item.k === list && Array.isArray(item.data?.rows))?.data;
    const rows = data?.rows.filter(row => row[data.dataindex.number] === record.code &&
        String(row[data.dataindex[idColumn]]) === record.id) ?? [];
    if (rows.length !== 1) throw new Error("DEV 向导未回显指定的系统或对象：" + record.code);
    const [row] = rows;
    const selection = { fieldKey: "0", row: row[0], selRows: [row[0]],
        selDatas: [[record.id, record.code, row[data.dataindex.name], null]], isClientNewRow: false, clientNewRows: "" };
    await action(wizard, list, "entryRowClick", [row[0], "__selectByCheckBox__"], [{ [list]: selection }, []]);
}

async function createDataIntegrationPlan() {
    const list = await openList("isc_data_copy");
    await action(list, "", "loadData");
    const id = form(await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]), "isc_data_copy");
    const initial = await action(id, "", "loadData");
    await selectRuleReference(id, "data_source", context.source, "isc_data_source");
    await selectRuleReference(id, "data_target", context.target, "isc_data_source");
    await bindIntegrationObject(id, "source_schema", context.sourceObject);
    await bindIntegrationObject(id, "target_schema", context.targetObject);
    await action(id, "", "updateValue", [], [{}, [
        { k: "number", v: context.code, r: -1 }, { k: "name", v: { zh_CN: context.name }, r: -1 },
        { k: "mode", v: context.mode, r: -1 },
        ...Object.entries(context.options).map(([k, v]) => ({ k, v, r: -1 })),
    ]]);
    await writeIntegrationPlanEntries(id, initial, context);
    if (context.targetActions.length) await writeIntegrationTargetActions(id, initial, context.targetActions);
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    const rejected = findObject(saved, item => item.a === "showFormValidMsg");
    if (rejected) {
        const fields = rejected.p?.map(item => item.f).filter(key => /^[a-z_]+$/.test(key));
        throw new Error("数据集成方案保存未通过原生校验" + (fields?.length ? "：" + fields.join("、") : ""));
    }
    step("data-integration-plan-save-sent", { code: context.code });
}

async function writeIntegrationTargetActions(id, initial, rows) {
    await writeIntegrationEntries(id, initial, "target_actions", rows.map(row => ({
        tar_action_label: row.operation + "/" + row.type,
        ...(row.params ? { tar_action_params: row.params } : {}),
    })));
}

async function writeIntegrationPlanEntries(id, initial, plan) {
    await writeIntegrationEntries(id, initial, "mapping_entries", plan.mappings.map(row => ({
        mapping_src_column: row.source, mapping_tar_column: row.target, fixed_value: row.fixed, candidate_key: row.candidate,
    })));
    for (const rule of plan.rules) {
        const selected = { mapping_entries: { fieldKey: "value_conver_rule", row: rule.row, selRows: [rule.row], selDatas: [],
            isClientNewRow: false, clientNewRows: "" } };
        await selectRuleReference(id, "value_conver_rule", rule, "isc_value_conver_rule", selected);
    }
    await writeIntegrationEntries(id, initial, "filter_entries", plan.filters.map(row => ({
        filter_column: row.field, filter_compare: row.comparison, filter_value_fixed: row.value,
    })));
    await writeIntegrationEntries(id, initial, "sort_entries", plan.sort.map(row => ({
        sort_field: row.field, sort_mode: row.direction,
    })));
}

async function writeIntegrationEntries(id, initial, grid, rows) {
    if (!rows.length) return;
    const current = findObject(initial, item => item.k === grid && Array.isArray(item.data?.rows));
    if (!current) throw new Error("DEV 未返回方案分录：" + grid);
    for (const [index, row] of rows.entries()) {
        if (index >= current.data.rows.length) {
            await action(id, grid, "handleGotoNextRow", [{ r: index - 1 }], [{}, []]);
        }
        const edits = Object.entries(row).map(([k, v]) => ({ k, v, r: index }));
        await action(id, "", "updateValue", [], [{}, edits]);
    }
}

async function createDataIntegrationTrigger() {
    const list = await openList("isc_data_copy_trigger");
    await action(list, "", "loadData");
    const id = form(await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]), "isc_data_copy_trigger");
    const initial = await action(id, "", "loadData");
    await selectTriggerType(id, initial, context.type);
    await selectRuleReference(id, "data_copy", context.plan, "isc_data_copy");
    const fields = { number: context.code, name: { zh_CN: context.name }, ...context.options };
    await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    if (findObject(saved, item => item.a === "showFormValidMsg")) throw new Error("启动方案保存未通过原生校验");
    step("data-integration-trigger-save-sent", { code: context.code });
    // Closing the browser tab alone leaves the native edit lock active.
    const closed = await action(id, "", "close");
    if (!closed.some(item => item.a === "closeWindow")) throw new Error("DEV 未确认关闭已保存的启动方案页签");
}

async function selectTriggerType(id, loaded, type) {
    if (findObject(loaded, item => item.k === "trigger_type")?.v === type) return;
    const changed = await action(id, "", "updateValue", [], [{}, [{ k: "trigger_type", v: type, r: -1 }]]);
    if (findObject(changed, item => item.k === "trigger_type")?.v !== type) {
        throw new Error("DEV 未切换到指定启动类型");
    }
}

async function deleteTimestampLog() {
    const entity = "isc_data_ts_log";
    const list = await openList(entity);
    await page.waitForSelector('loc=css:[data-btn-key="baritemap"]', { state: "visible", timeout: remaining() });
    const gridFrom = response => findObject(response,
        item => item.dataindex?.isc_data_ts_log_id != null && Array.isArray(item.rows));
    const matches = grid => grid?.rows.filter(row => String(row[grid.dataindex.isc_data_ts_log_id]) === context.id
        && String(row[grid.dataindex.oid]) === context.sourceId) ?? [];
    let grid = gridFrom(await action(list, "", "loadData"));
    if (!matches(grid).length) {
        grid = gridFrom(await action(list, "filtercontainerap", "commonSearch",
            [[{ FieldName: ["oid"], Value: [context.sourceId] }], [], entity],
            [{ filtercontainerap: { triggerSearch: true } }, []]));
    }
    const rows = matches(grid);
    if (rows.length !== 1) throw new Error("原生列表未回显唯一的时间戳日志，删除未提交");
    const [row] = rows;
    const selected = { billlistap: { fieldKey: "0", row: row[0], selRows: [row[0]],
        selDatas: [[context.id, context.sourceId, null, null]], isClientNewRow: false, clientNewRows: "" } };
    await action(list, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], [selected, []]);
    const result = await action(list, "toolbarap", "itemClick", ["baritemap", "delete"], [selected, []]);
    if (findObject(result, item => item.a === "showConfirm")) {
        const prompt = findObject(result, item => item.id === "contentChange" &&
            item.msg === "删除选中的1张单据后将无法恢复，是否确认删除？");
        if (!prompt) throw new Error("DEV 返回尚未验证的时间戳日志删除确认");
        await action(list, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [selected, []]);
    }
    step("data-integration-timestamp-log-delete-sent", { id: context.id });
}

async function selectIntegrationListRow(entity, record) {
    const list = await openList(entity);
    const initial = await action(list, "", "loadData");
    const idColumn = entity + "_id";
    const findGrid = data => findObject(data, item => item.dataindex?.[idColumn] != null && Array.isArray(item.rows));
    let grid = findGrid(initial);
    const match = row => row[grid.dataindex.number] === record.code && String(row[grid.dataindex[idColumn]]) === record.id;
    const listForm = input.operationRoutes[entity]?.binding?.form;
    if (!grid?.rows.some(match) && listForm && listForm !== "bos_templatetreelist") {
        // The tree-list search can depend on which category is selected.
        if (!grid) throw new Error("DEV 未返回指定实体的列表数据");
        const pager = data => findObject(data, item => Number.isInteger(item.pagecount) && Number.isInteger(item.pageindex));
        const first = pager(initial);
        if (first?.pageindex !== 1) throw new Error("DEV 未返回列表的首页分页信息");
        for (let index = 2; index <= first.pagecount && !grid.rows.some(match); index += 1) {
            const next = await action(list, "billlistap", "setPageIndex", [index], [{}, []]);
            grid = findGrid(next);
            if (!grid || pager(next)?.pageindex !== index) throw new Error("DEV 未返回所请求的列表分页");
        }
    } else if (!grid?.rows.some(match)) {
        const found = await action(list, "filtercontainerap", "commonSearch",
            [[{ FieldName: ["number", "name"], Value: [record.code] }], [], entity],
            [{ filtercontainerap: { triggerSearch: true } }, []]);
        grid = findGrid(found);
    }
    const rows = grid?.rows.filter(match) || [];
    if (rows.length !== 1) throw new Error("DEV 资源列表没有回显唯一的目标记录");
    const [row] = rows;
    const selected = { billlistap: { fieldKey: "0", row: row[0], selRows: [row[0]],
        selDatas: [[record.id, record.code, row[grid.dataindex.name], null]],
        isClientNewRow: false, clientNewRows: "" } };
    await action(list, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], [selected, []]);
    return { list, selected };
}

async function setDataIntegrationTriggerStatus() {
    const owner = "isc_data_copy_trigger";
    const { list, selected } = await selectIntegrationListRow(owner, context);
    const operation = context.enable ? "enable" : "disable";
    const button = context.enable ? "tbldisable" : "tblenable";
    const changed = await invokeNativeToolbar(list, { owner, view: "list", operation, toolbar: "toolbarap", button }, [selected, []]);
    const prompt = findObject(changed, item => item.a === "showConfirm");
    if (prompt) throw new Error("DEV 返回尚未核对的状态变更确认");
    step("data-integration-trigger-status-sent", { code: context.code, operation });
}

async function runDataIntegrationTrigger() {
    const owner = "isc_data_copy_trigger";
    const { list, selected } = await selectIntegrationListRow(owner, context);
    const started = await invokeNativeToolbar(list, { owner, view: "list", operation: "execute", button: "btn_execute" }, [selected, []]);
    if (findObject(started, item => item.a === "showConfirm")) {
        const prompt = findObject(started, item => item.id === "contentChange"
            && item.msg === "即将启动数据集成方案进行数据同步，确定继续吗？");
        if (!prompt) throw new Error("DEV 返回尚未核对的执行确认");
        await action(list, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [selected, []]);
    }
    step("data-integration-trigger-run-sent", { code: context.code });
}

async function exportIntegrationResource() {
    const owner = context.entity;
    const operations = {
        isc_data_copy: ["exportschema", "exportschema"],
        isc_data_copy_trigger: ["exportschema", "exportschema"],
        isc_value_conver_rule: ["export_rule", "export_rule"],
        isc_apic_webapi: ["export_btn", "export"],
        isc_apic_script: ["export_btn", "export"],
        isc_apic_mservice: ["export_data", "export_data"],
        isc_apic_for_external_api: ["export_btn", "export"],
        isc_apic_by_sf: ["exprotapi", "exportapi"],
    };
    if (!Object.hasOwn(operations, owner)) throw new Error(`平台资源 ${owner} 尚未配置原生 DTS 导出入口`);
    const [button, operation] = operations[owner];
    const { list, selected } = await selectIntegrationListRow(owner, context);
    const result = await invokeNativeToolbar(list, { owner, view: "list", operation, button }, [selected, []]);
    const file = findObject(result, item => ["openUrl", "download"].includes(item.a) && typeof item.p?.[0] === "string");
    if (!file) throw new Error("平台未返回原生 DTS 文件地址");
    await downloadFile([{ a: "download", p: [file.p[0]] }], "dts");
}

async function downloadIntegrationZip(opened) {
    const progress = form(opened, "isc_export_progress");
    await action(progress, "", "loadData");
    for (;;) {
        const updated = await action(progress, "progressbarap", "getPercent");
        const file = findObject(updated, item => ["openUrl", "download"].includes(item.a) && typeof item.p?.[0] === "string");
        if (file) return downloadFile([{ a: "download", p: [file.p[0]] }], "metadata-zip");
        if (findObject(updated, item => item.a === "closeWindow" || item.percent === 100)) {
            throw new Error("DEV ZIP 导出已结束，平台未返回文件");
        }
        await new Promise(resolve => setTimeout(resolve, Math.min(remaining(), 650)));
    }
}

function validIntegrationDts(file, entity, code) {
    let matches = 0;
    for (const line of file.toString("utf8").split(/\r?\n/)) {
        const text = line.trim();
        if (!text) continue;
        if (!text.startsWith("({") || !text.endsWith("})")) return false;
        let row;
        try { row = JSON.parse(text.slice(1, -1)); } catch { return false; }
        if (!row?.$entityname || ("$isref" in row && typeof row.$isref !== "boolean")) return false;
        if (!row.$isref) {
            if (row.$entityname !== entity || row.number !== code) return false;
            if (entity === "isc_service_flow" && !row.define_json_tag) return false;
            matches += 1;
        }
    }
    return matches === 1;
}
