function encodeRuleScript(source) {
    const base64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    const editor = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-";
    return Buffer.from(source, "utf16le").swap16().toString("base64")
        .replace(/=+$/, "").replace(/./g, character => editor[base64.indexOf(character)]);
}

async function selectRuleReference(id, field, record, entity, controls = {}) {
    const opened = await action(id, field, "click", [], [controls, []]);
    const selector = findObject(opened, item => ["bos_listf7", "bos_treelistf7"].includes(item.formId));
    const picker = selector?.pageId;
    if (!picker) throw new Error("未加载 DEV 选择器：" + field);
    await action(picker, "", "loadData");
    const result = await action(picker, "filtercontainerap", "commonSearch",
        [[{ FieldName: ["number", "name"], Value: [record.code] }], [], entity],
        [{ filtercontainerap: { triggerSearch: true } }, []]);
    const idColumn = entity + "_id";
    const grid = findObject(result, item => item.dataindex?.[idColumn] != null && Array.isArray(item.rows));
    const index = grid?.dataindex;
    const matches = grid?.rows.filter(row => row[index.number] === record.code
        && String(row[index[idColumn]]) === record.id);
    if (matches?.length !== 1) throw new Error("选择器未找到唯一匹配的 DEV 记录：" + field);
    const [row] = matches;
    const selection = { billlistap: {
        fieldKey: "0", row: row[0], selRows: [row[0]], isClientNewRow: false, clientNewRows: "",
        selDatas: [[record.id, record.code, row[index.name], null, null]],
    } };
    await action(picker, "billlistap", "entryRowClick", [row[0]], [selection, []]);
    const reply = await action(picker, "btnok", "click", [], [selection, []]);
    const value = findObject(reply, item => item.k === field && Array.isArray(item.v));
    if (value?.v[0] !== record.code && String(value?.v[0]) !== record.id) {
        throw new Error("DEV 表单未回显指定记录：" + field);
    }
}

async function createValueRule() {
    const valueRuleForm = "isc_value_conver_rule";
    await navigateNativePage(origin + "/ierp/?formId=" + valueRuleForm);
    const selector = '[data-form-id="' + valueRuleForm + '"][data-page-id]';
    await page.waitForSelector("loc=css:" + selector, { state: "visible", timeout: remaining() });
    const id = rememberNativePage(await page.evaluate(value => document.querySelector(value).dataset.pageId, selector), valueRuleForm);
    const loaded = await action(id, "", "loadData");
    const defaultType = findObject(loaded, item => item.k === "rule_type")?.v;
    if (!defaultType) throw new Error("值转换规则编辑器没有返回规则类型");
    if (defaultType !== context.kind) {
        const response = await action(id, "", "updateValue", [], [{}, [{ k: "rule_type", v: context.kind, r: -1 }]]);
        if (findObject(response, item => item.k === "rule_type")?.v !== context.kind) {
            throw new Error("DEV 未切换到指定规则类型");
        }
    }
    await selectRuleReference(id, "source_data_source", context.source, "isc_data_source");
    await selectRuleReference(id, "target_data_source", context.target, "isc_data_source");
    if (context.mapping) await configureValueRuleMapping(id);
    else await editValueRuleContent(id, loaded);
    const values = { number: context.code, name: { zh_CN: context.name },
        iscached: context.cache, default_value: context.defaultValue };
    if (context.valueAttribute !== undefined) values.value_attribute = context.valueAttribute;
    if (context.implementation !== undefined) values.class_name = context.implementation;
    await action(id, "", "updateValue", [], [{}, Object.entries(values).map(([k, v]) => ({ k, v, r: -1 }))]);
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    const validation = findObject(saved, item => item.a === "showFormValidMsg");
    if (validation) {
        const fields = validation.p?.map(item => item.f).filter(key => /^[a-z_]+$/.test(key));
        throw new Error("值转换规则保存未通过原生校验" + (fields?.length ? "：" + fields.join("、") : ""));
    }
    step("value-rule-save-sent", { code: context.code, kind: context.kind });
}

async function configureValueRuleMapping(id) {
    const mapping = context.mapping;
    const options = [];
    if (mapping.plan) {
        await selectRuleReference(id, "data_copy_schema", mapping.plan, "isc_data_copy");
        options.push({ k: "run_data_copy_on_missed", v: Boolean(mapping.trigger), r: -1 });
    } else {
        await bindIntegrationObject(id, "source_data_schema", mapping.source);
        await bindIntegrationObject(id, "target_data_schema", mapping.target);
        options.push({ k: "isfuzzymatch", v: mapping.fuzzy, r: -1 });
    }
    await action(id, "", "updateValue", [], [{}, options]);
    if (mapping.trigger) await selectRuleReference(id, "data_copy_trigger", mapping.trigger, "isc_data_copy_trigger");
}

async function editValueRuleContent(id, loaded) {
    if (context.kind === "java") return;
    if (context.kind === "composite") {
        const entry = findObject(loaded, item => item.k === "sub_rules" && Array.isArray(item.data?.rows));
        if (!entry) throw new Error("DEV 未返回组合规则分录");
        for (const [row, rule] of context.subRules.entries()) {
            if (row >= entry.data.rows.length) {
                await action(id, "sub_rules", "handleGotoNextRow", [{ r: row - 1 }], [{}, []]);
            }
            const controls = { sub_rules: { fieldKey: "sub_rule", row, selRows: [row], selDatas: [],
                isClientNewRow: false, clientNewRows: "" } };
            await selectRuleReference(id, "sub_rule", rule, "isc_value_conver_rule", controls);
        }
        return;
    }
    if (context.kind === "sql") {
        const editor = form(await action(id, "sql_editor", "click", [], [{}, []]), "isc_sql_editor");
        await action(editor, "", "loadData");
        await action(editor, "", "updateValue", [], [{}, [{ k: "remark", v: context.remark, r: -1 }]]);
        const value = "&#base64#&" + Buffer.from(context.script).toString("base64");
        const result = await action(editor, "btnok", "click", [], [{ script: value }, []]);
        if (!result.some(item => item.a === "closeWindow")) throw new Error("SQL 编辑器未确认内容");
        return;
    }
    if (context.kind === "tlb") {
        const editor = form(await action(id, "tlb", "click", [], [{}, []]), "ide_largertextedit");
        await action(editor, "", "loadData");
        await action(editor, "", "updateValue", [], [{}, [{ k: "textareafield", v: context.script, r: -1 }]]);
        const result = await action(editor, "btnok", "click", [], [{}, []]);
        if (!result.some(item => item.a === "closeWindow")) throw new Error("转换表编辑器未确认内容");
        return;
    }
    const editor = form(await action(id, "view_script_btn", "click", [], [{}, []]), "isc_common_scriptv2");
    await action(editor, "", "loadData");
    await action(editor, "btn_ok", "click", [], [{}, []]);
    const payload = JSON.stringify({ script: encodeRuleScript(context.script), remark: context.remark });
    const confirmed = await action(editor, "", "customEvent", ["common_script_editorv2", "return_script_data", payload], [{}, []]);
    if (findObject(confirmed, item => item.k === "isc_script")?.v !== context.remark) {
        throw new Error("平台脚本编辑器未保存脚本备注，请按 TraceId 检查编辑校验");
    }
}

async function operateValueRuleCache() {
    const id = await openSavedTemplate("isc_value_conver_rule", context.id, context.code);
    const list = form(await action(id, "tbmain", "itemClick", ["cache_value", "cache_value"], [{}, []]),
        "bos_list", "isc_value_convert_cache");
    const data = await action(list, "", "loadData");
    const grid = findObject(data, item => item.dataindex?.isc_value_convert_cache_id != null && Array.isArray(item.rows));
    if (!grid) throw new Error("平台未返回该规则的缓存结果列表");
    const index = grid.dataindex;
    const rows = grid.rows.filter(row => row[index.convert_rule_number] === context.code && row[index.src] === context.source);
    if (!context.cacheEntry && !rows.length) {
        step("value-rule-cache-list", { code: context.code, found: false });
        return;
    }
    const [row] = rows;
    if (rows.length !== 1 || String(row[index.isc_value_convert_cache_id]) !== context.cacheEntry?.id
        || row[index.tar] !== context.cacheEntry.output) {
        throw new Error("原生缓存列表与 DEV 回读不一致，或该源值超出当前页");
    }
    if (!context.delete) {
        step("value-rule-cache-list", { code: context.code, found: true, output: row[index.tar] });
        return;
    }
    const selected = { billlistap: { fieldKey: "0", row: row[0], selRows: [row[0]],
        selDatas: [[context.cacheEntry.id, context.source, row[index.tar], null]],
        isClientNewRow: false, clientNewRows: "" } };
    await action(list, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], [selected, []]);
    const result = await action(list, "toolbarap", "itemClick", ["delete", "delete"], [selected, []]);
    if (result.some(item => item.a === "showConfirm")) {
        const prompt = findObject(result, item => item.id === "contentChange" && item.msg === "确认删除？");
        if (!prompt) throw new Error("平台未返回指定缓存的删除确认");
        await action(list, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [selected, []]);
    }
    step("value-rule-cache-delete-sent", { code: context.code });
}

async function readValueRuleUsages() {
    const id = await openSavedTemplate("isc_value_conver_rule", context.id, context.code);
    const operations = { plan: ["find_dc_schema", "isc_data_copy"],
        composite: ["find_composite_rule", "isc_value_conver_rule"],
        "service-flow": ["find_service_flow", "isc_service_flow"] };
    const [menu, entity] = operations[context.kind];
    const opened = await action(id, "tbmain", "itemClick", [menu, menu], [{}, []]);
    const list = form(opened, "bos_list");
    const loaded = await action(list, "", "loadData");
    const grid = findObject(loaded, item => item.dataindex?.[entity + "_id"] != null && Array.isArray(item.rows));
    if (!grid || grid.dataindex.number == null) throw new Error("DEV 未返回值转换规则的关联列表");
    const codes = grid.rows.map(row => row[grid.dataindex.number]);
    if (context.expected.some(code => !codes.includes(code))) throw new Error("关联列表本页缺少预期的编码");
    step("value-rule-usages-readback", { code: context.code, kind: context.kind, codes });
}

async function reloadValueRuleScript() {
    const id = await openSavedTemplate("isc_value_conver_rule", context.id, context.code);
    const types = { sql: ["view_sql_btn", "isc_sql_editor", "script"],
        tlb: ["tlb", "ide_largertextedit", "textareafield"],
        script: ["view_script_btn", "isc_common_scriptv2", "common_script_editorv2"] };
    const [control, editorForm, field] = types[context.kind];
    const editor = form(await action(id, control, "click", [], [{}, []]), editorForm);
    const loaded = await action(editor, "", "loadData");
    const binding = findObject(loaded, item => item.k === field)?.v;
    const remark = context.kind === "script" ? binding?.remark : findObject(loaded, item => item.k === "remark")?.v;
    const body = context.kind === "script" ? binding?.script : binding;
    const expected = context.script.replace(/\r\n/g, "\n").trimEnd();
    const displayText = body?.startsWith("&#base64#&") ? Buffer.from(body.slice(10), "base64").toString("utf8") : body;
    const actual = displayText?.replace(/\r\n/g, "\n").trimEnd();
    if (context.remark !== null && remark !== context.remark || ![expected, encodeRuleScript(expected)].includes(actual)) {
        throw new Error("DEV 重开编辑器后，规则内容或备注与输入不一致");
    }
    step("value-rule-script-reloaded", { code: context.code });
}

async function openManualMapping(resultView) {
    const id = await openSavedTemplate("isc_value_conver_rule", context.id, context.code);
    const menu = resultView ? ["mapping_result", "view_data"] : ["data_map_btn", "data_map"];
    const mapping = form(await action(id, "tbmain", "itemClick", menu, [{}, []]), "isc_data_mapping");
    await action(mapping, "", "loadData");
    return mapping;
}

async function syncManualMapping() {
    const id = await openManualMapping(false);
    const source = context.side === "source";
    const side = source ? "src" : "tar";
    await action(id, "confirm_" + side + "_block", "click", [], [{}, []]);
    const fields = Object.entries(context.fields).map(([key, v]) => ({ k: side + "_" + key, v, r: -1 }));
    if (fields.length) await action(id, "", "updateValue", [], [{}, fields]);
    await action(id, "next_button", "click", [], [{}, []]);
    const toolbar = source ? "toolbarap" : "toolbarap3";
    const item = source ? "sync_src_btn" : "sync_src_btn1";
    const result = await action(id, toolbar, "itemClick", [item, "sync_" + side], [{}, []]);
    if (findObject(result, item => item.a === "showFormValidMsg")) throw new Error("映射模型未通过同步校验");
    step("value-mapping-sync-sent", { code: context.code, side: context.side });
}

async function addManualMapping() {
    const id = await openManualMapping(true);
    const opened = await action(id, "toolbarap2", "itemClick", ["add_btn", "map_add"], [{}, []]);
    const editor = form(opened, "isc_mapping_data");
    await action(editor, "", "loadData");
    const source = context.sourceData;
    const input = { source_id: source.oid, source_number: source.code, source_name: source.name || "" };
    await action(editor, "", "updateValue", [], [{}, Object.entries(input).map(([k, v]) => ({ k, v, r: -1 }))]);
    await selectRuleReference(editor, "target_data", context.targetData, "isc_basic_data");
    const saved = await action(editor, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    if (findObject(saved, item => item.a === "showFormValidMsg")) throw new Error("人工映射未通过保存校验");
    step("value-mapping-pair-save-sent", { code: context.code });
}

async function runManualAutoMapping() {
    const id = await openManualMapping(true);
    const result = await action(id, "toolbarap2", "itemClick", ["auto_mapping_btn", "auto_mapping"], [{}, []]);
    if (findObject(result, item => item.a === "showConfirm")) throw new Error("平台要求确认未同步的数据，请先同步模型");
    const job = form(result, "isc_job_executor");
    await action(job, "", "loadData");
    while (true) {
        const progress = await action(job, "job_progress", "getPercent");
        const state = findObject(progress, item => typeof item.percent === "number" && typeof item.text === "string");
        if (state?.percent === 100 && state.text === "已完成") {
            step("value-mapping-auto-completed", { code: context.code });
            return;
        }
        if (["已失败", "已撤销"].includes(state?.text)) throw new Error("DEV 自动匹配任务未成功完成");
        await new Promise(resolve => setTimeout(resolve, Math.min(remaining(), 850)));
    }
}

async function testValueRule() {
    const id = await openSavedTemplate("isc_value_conver_rule", context.id, context.code);
    const started = await action(id, "tbmain", "itemClick", ["btn_test", "test"], [{}, []]);
    const tester = form(started, "isc_val_conver_rule_test");
    await action(tester, "", "loadData");
    await action(tester, "", "updateValue", [], [{}, [{ k: "input", v: context.caseInput, r: -1 }]]);
    const result = await action(tester, "btn_convert", "click", [], [{}, []], true);
    const output = findObject(result, item => item.k === "output")?.v;
    const exception = findObject(result, item => item.k === "output_tag" && typeof item.v === "string" && item.v);
    if (exception || output === "请点击右侧按钮查看详细信息。") {
        if (context.expectedError) {
            const details = form(await action(tester, "output", "click", [], [{}, []]), "ide_largertextedit");
            const loaded = await action(details, "", "loadData");
            const message = findObject(loaded, item => item.k === "textareafield")?.v;
            if (typeof message === "string" && message.includes(context.expectedError)) {
                step("value-rule-expected-error", { code: context.code, matched: true });
                return;
            }
        }
        throw new Error("平台未返回转换值，请按 TraceId 检查执行异常");
    }
    if (output == null || context.expectedError) throw new Error("原生转换结果与期望的执行状态不符");
    step("value-rule-result", { code: context.code, output: String(output) });
}
