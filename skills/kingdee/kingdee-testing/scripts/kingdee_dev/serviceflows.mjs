async function createServiceFlow() {
    const owner = "isc_service_flow";
    const list = await openList(owner);
    await page.waitForSelector('loc=css:[data-btn-key="tblnew"]', { state: "visible", timeout: remaining() });
    const id = form(await invokeNativeToolbar(list, { owner, view: "list", operation: "new" }), owner);
    try {
        await action(id, "", "loadData");
        await action(id, "", "updateValue", [], [{}, [
            { k: "number", v: context.code, r: -1 },
            { k: "name", v: { zh_CN: context.name, zh_TW: context.name }, r: -1 },
        ]]);
        for (const [index, parameter] of (context.parameters ?? []).entries()) {
            await invokeNativeToolbar(id, { owner, view: "form", operation: "add_variable" });
            await action(id, "", "updateValue", [], [{}, [{ k: "var_category", v: "isc_type_simple_value", r: index }]]);
            const selection = { fieldKey: "var_type", row: index, selRows: [index], selDatas: [],
                isClientNewRow: false, clientNewRows: "" };
            await selectRuleReference(id, "var_type", { id: parameter.typeId, code: parameter.typeCode },
                "isc_type_simple_value", { variables: selection });
            const fields = { var_name: parameter.name, var_desc: parameter.description, is_array: parameter.array,
                is_input_param: parameter.input, is_output_param: parameter.output };
            if (parameter.default) fields.default_value = parameter.default;
            await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: index }))]);
        }
        await saveAndCloseServiceFlow(id, owner);
        step("service-flow-create-requested", { code: context.code });
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("service-flow-close-unconfirmed", { code: context.code }));
        throw error;
    }
}

async function saveAndCloseServiceFlow(id, owner) {
    const result = await invokeNativeToolbar(id, { owner, view: "form", operation: "save" });
    const business = findObject(result, item => item.formId === "isc_biz_message" && typeof item.pageId === "string");
    if (business) {
        try {
            const detail = await action(business.pageId, "", "loadData");
            if (JSON.stringify(detail).includes("流程重复引入了相同资源")) {
                throw new Error("DEV 拒绝保存，流程重复引入了相同资源");
            }
            throw new Error("DEV 返回业务提示，未确认保存服务流程");
        } finally {
            await action(business.pageId, "", "close");
        }
    }
    const validation = findObject(result, item => item.a === "showFormValidMsg");
    const prompt = findObject(result, item => item.a === "showConfirm");
    if (validation || prompt) {
        const fields = validation?.p?.map(item => item.f).filter(key => /^[a-zA-Z_]+$/.test(key ?? "")) ?? [];
        const confirmation = findObject(prompt, item => typeof item.id === "string")?.id;
        step("service-flow-save-validation", { fields, confirmation });
        throw new Error("DEV 服务流程未通过原生保存校验");
    }
    if (!result.some(item => ["closeWindow", "closeBrowserPage"].includes(item.a))) await closeWebApiEditor(id, true);
}

async function copyServiceFlow() {
    const owner = "isc_service_flow";
    const { list, selected } = await selectIntegrationListRow(owner, context);
    const opened = await invokeNativeToolbar(list, { owner, view: "list", operation: "copy" }, [selected, []], false, 65000);
    const id = form(opened, owner);
    try {
        const loaded = await action(id, "", "loadData");
        const number = findObject(loaded, item => item.k === "number" && Object.hasOwn(item, "v"))?.v;
        if (number !== "") throw new Error("DEV 未返回新的原生复制草稿");
        const name = { zh_CN: context.targetName, zh_TW: context.targetName };
        await action(id, "", "updateValue", [], [{}, [
            { k: "number", v: context.targetCode, r: -1 }, { k: "name", v: name, r: -1 },
        ]]);
        await saveAndCloseServiceFlow(id, owner);
        step("service-flow-copy-requested", { source: context.code, code: context.targetCode });
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("service-flow-close-unconfirmed", { code: context.targetCode }));
        throw error;
    }
}

async function updateServiceFlow() {
    const { classification, ...fields } = context.properties;
    await editServiceFlow(async id => {
        if (classification) await action(id, "classification", "setItemByIdFromClient", [[classification, 0]], [{}, []]);
        if (Object.hasOwn(fields, "name")) fields.name = { zh_CN: fields.name, zh_TW: fields.name };
        if (Object.keys(fields).length) {
            await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
        }
    });
}

async function editServiceFlowResources() {
    await editServiceFlow(async (id, owner, loaded) => {
        const grid = findObject(loaded, item => item.k === "resources" && Array.isArray(item.data?.rows));
        const aliasColumn = grid?.data.dataindex?.res_alias;
        if (aliasColumn == null || JSON.stringify(grid.data.rows.map(row => row[aliasColumn])) !== JSON.stringify(context.existing)) {
            throw new Error("DEV 服务流程资源表格与写入前回读不一致");
        }
        const expected = { owner, view: "form" };
        if (context.operation === "resource-delete") {
            const selected = await selectServiceFlowResourceRows(id, context.rows);
            await invokeNativeToolbar(id, { ...expected, operation: "delete_resource", button: "advconbaritemap3" }, selected);
            return;
        }
        for (const [index, resource] of context.resources.entries()) {
            const row = context.position + index;
            if (context.operation === "resource-add") {
                await invokeNativeToolbar(id, { ...expected, operation: "add_resource", button: "advconbaritemap2" });
            }
            if (context.operation === "resource-insert") {
                const selected = await selectServiceFlowResourceRows(id, [row]);
                await invokeNativeToolbar(id, { ...expected, operation: "insert_resource", button: "advconbaritemap5" }, selected);
            }
            await action(id, "", "updateValue", [], [{}, [
                { k: "res_category", v: resource.category, r: row },
                { k: "res_alias", v: resource.alias, r: row },
            ]]);
            const selected = { fieldKey: "res_ref", row, selRows: [row], selDatas: [],
                isClientNewRow: false, clientNewRows: "" };
            await selectRuleReference(id, "res_ref", resource, resource.category, { resources: selected });
        }
    });
}

async function selectServiceFlowResourceRows(id, rows) {
    const row = rows.at(-1);
    const selection = { resources: { fieldKey: "res_alias", row, selRows: rows, selDatas: [],
        isClientNewRow: false, clientNewRows: "" } };
    await action(id, "resources", "entryRowClick", [row], [selection, []]);
    return [selection, []];
}

async function editServiceFlow(write) {
    const owner = "isc_service_flow";
    const id = await openSavedTemplate(owner, context.id, context.code);
    try {
        const loaded = await action(id, "", "loadData");
        const editing = await invokeNativeToolbar(id, { owner, view: "form", operation: "modify" }, [{}, []], true);
        const prompt = findObject(editing, item => item.a === "showConfirm" || item.a === "showFormValidMsg");
        if (prompt) throw new Error("DEV 服务流程未进入修改状态");
        await write(id, owner, loaded);
        await saveAndCloseServiceFlow(id, owner);
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("service-flow-close-unconfirmed", { code: context.code }));
        throw error;
    }
}

async function linkServiceFlow() {
    const owner = "isc_service_flow";
    const editorForm = "isc_service_flow_editor";
    const id = await openSavedTemplate(owner, context.id, context.code);
    try {
        await action(id, "", "loadData");
        const opened = await invokeNativeToolbar(id, { owner, view: "form", operation: "service_flow_editor" });
        const editor = form(opened, editorForm);
        try {
            const loaded = await action(editor, "", "loadData");
            const control = findObject(loaded, item => item.k === "editor");
            const value = typeof control?.v === "string" ? JSON.parse(control.v) : control?.v;
            const graph = value?.define;
            const nodes = Object.values(graph?.nodes || {});
            const start = nodes.find(node => node.type === "ManualStarter");
            const end = nodes.find(node => node.type === "End");
            if (nodes.length !== 2 || !start || !end || Object.keys(graph.links || {}).length) {
                throw new Error("平台新流程未加载人工启动和结束的空白图");
            }
            const edge = { id: String(Number(graph.count) + 1), type: "NormalTransition",
                source: start.id, target: end.id, path: "bottom:0|top:0" };
            await action(editor, "", "customEvent", ["editor", "add_link", JSON.stringify(edge)], [{}, []]);
            await invokeNativeToolbar(editor, { owner: editorForm, view: "form", operation: "save" });
        } finally {
            await closeWebApiEditor(editor, true);
        }
    } finally {
        await closeWebApiEditor(id, true);
    }
}

async function operateServiceFlow() {
    const owner = "isc_service_flow";
    const list = await openList(owner);
    await page.waitForSelector('loc=css:[data-btn-key="start_flow"]', { state: "visible", timeout: remaining() });
    const loaded = await action(list, "", "loadData");
    const grid = findObject(loaded, item => Array.isArray(item.rows) && item.dataindex?.isc_service_flow_id != null);
    const index = grid?.dataindex;
    const matches = grid?.rows.filter(row =>
        row[index.number] === context.code && String(row[index.isc_service_flow_id]) === context.id);
    if (matches?.length !== 1) throw new Error("服务流程当前列表页没有匹配的唯一记录");
    const [row] = matches;
    const selection = { billlistap: {
        fieldKey: "0", row: row[0], selRows: [row[0]],
        selDatas: [[context.id, row[index.number], row[index.name], null]],
        isClientNewRow: false, clientNewRows: "",
    } };
    const posted = [selection, []];
    await action(list, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], posted);
    const operations = {
        release: "release",
        run: "start_flow",
        instances: "view_flow_inst",
        export: "export_flow",
        enable: "enable",
        disable: "disable",
    };
    const result = await invokeNativeToolbar(list, { owner, view: "list", operation: operations[context.operation] }, posted);
    if (context.operation === "run") {
        const prompt = findObject(result, item =>
            item.id === "contentChange" && item.msg === "即将启动选定的服务流程，确定继续吗？");
        if (!prompt) throw new Error("未收到启动指定服务流程的原生确认");
        const started = await action(list, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], posted);
        if (context.parameters?.length) await submitServiceFlowParameters(started);
    } else if (context.operation === "instances") {
        const instances = form(result, "bos_list");
        await action(instances, "", "loadData");
    } else if (context.operation === "export") {
        const file = findObject(result, item => item.a === "openUrl" && typeof item.p?.[0] === "string");
        if (!file) throw new Error("平台没有返回服务流程导出文件");
        await downloadFile([{ a: "download", p: [file.p[0]] }], "dts");
    } else if (findObject(result, item => item.a === "showConfirm")) {
        throw new Error("平台返回额外确认，请先核对指定流程当前状态");
    }
    step("service-flow-operation-requested", { code: context.code, operation: context.operation });
}

async function submitServiceFlowParameters(started) {
    const id = form(started, "isc_sf_manual_params");
    let closed = false;
    try {
        const loaded = await action(id, "", "loadData");
        const grid = findObject(loaded, item => item.k === "entryentity" && Array.isArray(item.data?.rows))?.data;
        if (grid?.rows.length !== context.parameters.length) throw new Error("DEV 原生入参数量与发布定义不一致");
        const edits = [];
        for (const parameter of context.parameters) {
            const matches = grid.rows.filter(row => row[grid.dataindex.name] === parameter.name);
            const [row] = matches;
            if (matches.length !== 1 || row[grid.dataindex.type]?.[0] !== parameter.type ||
                row[grid.dataindex.is_array] !== parameter.array) {
                throw new Error("DEV 原生入参名称、类型或多值属性不一致：" + parameter.name);
            }
            if (parameter.field) edits.push({ k: parameter.field, v: parameter.value, r: row[0] });
        }
        if (edits.length) await action(id, "", "updateValue", [], [{}, edits]);
        const result = await action(id, "btnok", "click", [], [{}, []]);
        closed = result.some(item => item.a === "closeWindow");
        const message = findObject(result, item => item.formId === "isc_biz_message" && typeof item.pageId === "string");
        if (message) {
            try {
                const detail = await action(message.pageId, "", "loadData");
                const mismatched = JSON.stringify(detail).includes("参数类型不匹配");
                throw new Error(mismatched ? "DEV 拒绝执行，参数类型不匹配" : "DEV 返回业务提示，未确认服务流程执行");
            } finally {
                await action(message.pageId, "", "close");
            }
        }
        if (!closed) throw new Error("DEV 未确认提交服务流程入参");
        step("service-flow-parameters-submitted", { code: context.code, supplied: edits.length });
    } finally {
        if (!closed) await closeWebApiEditor(id, true);
    }
}
