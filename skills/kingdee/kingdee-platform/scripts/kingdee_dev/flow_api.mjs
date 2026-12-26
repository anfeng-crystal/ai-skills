async function createFlowApi() {
    const owner = context.entity;
    const list = await openList(owner);
    const loaded = await action(list, "", "loadData");
    rememberNativeGrid(list, owner, loaded);
    const opened = await invokeNativeToolbar(list, { owner, view: "list", operation: "new" });
    const id = form(opened, owner);
    let closed = false;
    try {
        await action(id, "", "loadData");
        await selectRuleReference(id, "service_flow", context.flow, "isc_service_flow");
        if (context.category) await action(id, "group", "setItemByIdFromClient", [[context.category.id, 0]], [{}, []]);
        const { openapi_version, name, ...options } = context.fields;
        await action(id, "", "updateValue", [], [{}, [{ k: "openapi_version", v: openapi_version, r: -1 }]]);
        const fields = { number: context.code, name: { zh_CN: name }, ...options };
        await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
        const result = await invokeNativeToolbar(id, { owner, view: "form", operation: "save" });
        if (findObject(result, item => item.a === "showFormValidMsg" || item.a === "showConfirm")) {
            throw new Error("DEV 服务流程 API 登记未通过原生保存校验");
        }
        closed = result.some(item => ["closeWindow", "closeBrowserPage"].includes(item.a));
        step("flow-api-save-sent", { code: context.code });
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("flow-api-close-unconfirmed", { code: context.code }));
        throw error;
    }
    if (!closed) await closeWebApiEditor(id, true);
}

function nativeFlowApiBoolean(value) {
    if ([true, "true", "1", 1].includes(value)) return true;
    if ([false, "false", "0", 0].includes(value)) return false;
    return value;
}

async function verifyFlowApi() {
    const id = await openSavedTemplate(context.entity, context.id, context.code);
    try {
        const loaded = await action(id, "", "loadData");
        const value = key => findObject(loaded, item => item.k === key && Object.hasOwn(item, "v"))?.v;
        for (const [key, expected] of Object.entries(context.fields)) {
            const field = value(key);
            const actual = key === "name" ? field?.zh_CN : typeof expected === "boolean" ? nativeFlowApiBoolean(field) : field;
            if ((typeof expected === "string" && actual == null ? "" : actual) !== expected) {
                throw new Error("DEV 服务流程 API 原生字段不一致：" + key);
            }
        }
        for (const [key, reference] of [["service_flow", context.flow], ["group", context.category]]) {
            if (!reference) continue;
            const field = value(key);
            const identifiers = field && typeof field === "object" ? Object.values(field) : [field];
            if (!identifiers.some(identifier => String(identifier) === reference.id || identifier === reference.code)) {
                throw new Error("DEV 服务流程 API 原生引用不一致：" + key);
            }
        }
        const inherited = {};
        for (const [grid, prefix, flag] of [["param_entryentity", "param", "fis_input_param"],
            ["result_entryentity", "res", "fis_output_param"]]) {
            const data = findObject(loaded, item => item.k === grid && Array.isArray(item.data?.rows))?.data;
            const expected = context.parameters.filter(parameter => parameter[flag] === "1");
            if (data?.rows.length !== expected.length) throw new Error("DEV 继承的参数数量不一致：" + grid);
            for (const [index, row] of data.rows.entries()) {
                const name = row[data.dataindex[prefix + "_field"]];
                const array = nativeFlowApiBoolean(row[data.dataindex[prefix + "_multi"]]);
                if (name !== expected[index].fname || array !== (expected[index].fis_array === "1")) {
                    throw new Error("DEV 继承的参数名称或多值属性不一致：" + grid + " 第 " + (index + 1) + " 行");
                }
            }
            inherited[grid] = data.rows.length;
        }
        step("flow-api-platform-verified", { code: context.code, inherited });
    } finally {
        await closeWebApiEditor(id, true);
    }
}

async function operateFlowApi() {
    const owner = context.entity;
    const operation = mode.slice("flow-api-".length);
    if (operation === "create") return createFlowApi();
    if (operation === "show") return verifyFlowApi();
    if (operation === "import-parse") return parseWebApiImport("flow-api");
    if (operation === "import-apply") return applyWebApiImport("flow-api");
    if (operation === "history-compare") return operateWebApiHistoryVersion("flow-api");
    if (operation === "history") {
        const { id, grid } = await openWebApiHistory();
        step("flow-api-history-opened", { code: context.code, displayed: grid.rows.length });
        await action(id, "", "close");
        return;
    }
    const { list, selected } = await selectIntegrationListRow(owner, context);
    if (operation === "test") return testCustomApiRegistration(list, selected, "api_test", "flow-api");
    if (operation === "export-zip") {
        const response = await invokeNativeToolbar(list, { owner, view: "list", operation: "exportzip" }, [selected, []]);
        return downloadIntegrationZip(response);
    }
    if (operation === "document") {
        const word = context.documentFormat === "word";
        const command = word ? "generate_word" : "gen_pdf";
        const response = await invokeNativeToolbar(list, { owner, view: "list", operation: command }, [selected, []]);
        const file = findObject(response, item => ["openUrl", "download"].includes(item.a) && typeof item.p?.[0] === "string");
        if (!file) throw new Error("DEV 未返回指定服务流程 API 的文档地址");
        return downloadFile([{ a: "download", p: [file.p[0]] }], word ? "api-word" : "api-pdf");
    }
    if (operation !== "status" || !["enable", "disable"].includes(context.action)) {
        throw new Error("未知的服务流程 API 操作");
    }
    const response = await invokeNativeToolbar(list, { owner, view: "list", operation: context.action }, [selected, []]);
    if (findObject(response, item => item.a === "showConfirm")) throw new Error("DEV 返回未核实的状态变更确认");
    step("flow-api-status-sent", { code: context.code, operation: context.action });
}
