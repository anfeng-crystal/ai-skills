function externalApiColumns(grid) {
    const prefix = grid === "inputs" ? "input" : "output";
    const columns = { field: prefix + "_field", type: prefix + "_data_type", description: prefix + "_description",
        array: prefix + "_is_array" };
    if (grid === "inputs") Object.assign(columns, { required: "required", default: "default_value" });
    return columns;
}

async function openExternalApiDraft(copying) {
    if (copying) {
        const { list, selected } = await selectIntegrationListRow(context.entity, context);
        return form(await action(list, "toolbarap", "itemClick", ["tblcopy", "copy"], [selected, []]), context.entity);
    }
    const list = await openList(context.entity);
    const loaded = await action(list, "", "loadData");
    if (!findObject(loaded, item => item.dataindex?.[context.entity + "_id"] != null && Array.isArray(item.rows))) {
        throw new Error("DEV 外部系统 API 列表未完成初始化");
    }
    return form(await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]), context.entity);
}

async function writeExternalApiDraft(id, initial, copying) {
    if (copying) {
        const field = key => findObject(initial, item => item.k === key)?.v;
        if (field("number") || !["0", 0, false].includes(field("enable")) || field("is_publish") !== false) {
            throw new Error("DEV 未返回可保存为停用副本的原生复制表单");
        }
        const { code, name, service } = context.target;
        const fields = { number: code, name, service, not_publish: true };
        await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
        return;
    }
    await selectRuleReference(id, "group", context.source, "isc_data_source");
    if (context.category) await action(id, "schema_category", "setItemByIdFromClient", [[context.category.id, 0]], [{}, []]);
    const fields = { number: context.code, ...context.fields, name: { zh_CN: context.fields.name } };
    await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
    for (const [grid, rows] of Object.entries(context.entries)) {
        const columns = externalApiColumns(grid);
        const edits = rows.map(row => Object.fromEntries(Object.entries(row).map(([key, value]) => [columns[key], value])));
        await writeIntegrationEntries(id, initial, grid, edits);
    }
}

async function createExternalApiRegistration() {
    const copying = mode === "external-api-copy";
    const id = await openExternalApiDraft(copying);
    const code = copying ? context.target.code : context.code;
    let closedBySave = false;
    try {
        const initial = await action(id, "", "loadData");
        await writeExternalApiDraft(id, initial, copying);
        const result = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
        if (findObject(result, item => item.a === "showConfirm" || item.a === "showFormValidMsg")) {
            throw new Error("DEV 未通过外部系统 API 登记保存校验");
        }
        closedBySave = result.some(item => ["closeWindow", "closeBrowserPage"].includes(item.a));
        step("external-api-save-sent", { code });
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("external-api-close-unconfirmed", { code }));
        throw error;
    }
    if (!closedBySave) await closeWebApiEditor(id, true);
}

async function verifyExternalApiRegistration() {
    const id = await openSavedTemplate(context.entity, context.id, context.code);
    try {
        const loaded = await action(id, "", "loadData");
        for (const [key, expected] of Object.entries(context.fields)) {
            const value = findObject(loaded, element => element.k === key)?.v;
            if ((key === "name" ? value?.zh_CN : value) !== expected) throw new Error("DEV 原生登记字段不一致：" + key);
        }
        for (const [key, reference] of [["group", context.source], ["schema_category", context.category]]) {
            if (!reference) continue;
            const value = findObject(loaded, item => item.k === key)?.v;
            const identifiers = value && typeof value === "object" ? Object.values(value) : [value];
            if (!identifiers.some(identifier => String(identifier) === reference.id || identifier === reference.code)) {
                throw new Error("DEV 原生登记引用不一致：" + key);
            }
        }
        for (const [grid, expected] of Object.entries(context.entries)) {
            const data = findObject(loaded, item => item.k === grid && Array.isArray(item.data?.rows))?.data;
            if (data?.rows.length !== expected.length) throw new Error("DEV 原生登记分录数不一致：" + grid);
            const columns = externalApiColumns(grid);
            for (const [index, row] of data.rows.entries()) {
                if (Object.entries(columns).some(([key, column]) => (row[data.dataindex[column]] ?? "") !== expected[index][key])) {
                    throw new Error("DEV 原生登记分录值不一致：" + grid + " 第 " + (index + 1) + " 行");
                }
            }
        }
        step("external-api-platform-verified", { code: context.code });
    } finally {
        await closeWebApiEditor(id, true);
    }
}

async function operateExternalApiRegistration() {
    const prefix = "external-api";
    if (mode === prefix + "-create" || mode === prefix + "-copy") return createExternalApiRegistration();
    if (mode === prefix + "-show") return verifyExternalApiRegistration();
    if (mode === prefix + "-import-parse") return parseWebApiImport(prefix);
    if (mode === prefix + "-import-apply") return applyWebApiImport(prefix);
    if (mode === prefix + "-category-assign") return assignWebApiCategory();
    if (["history-compare", "history-restore"].some(operation => mode === prefix + "-" + operation)) {
        return operateWebApiHistoryVersion(prefix);
    }
    if (mode === prefix + "-history") {
        const { id, grid } = await openWebApiHistory();
        step(prefix + "-history-opened", { code: context.code, displayed: grid.rows.length });
        await action(id, "", "close");
        return;
    }
    const { list, selected } = await selectIntegrationListRow(context.entity, context);
    if (mode === prefix + "-test") return testCustomApiRegistration(list, selected, "do_test", prefix);
    if (mode === prefix + "-export-zip") {
        const opened = await action(list, "toolbarap", "itemClick", ["export_zip", "export_zip"], [selected, []]);
        return downloadIntegrationZip(opened);
    }
    if (mode === prefix + "-document") {
        const word = context.documentFormat === "word";
        const operation = word ? "generate_word" : "generate_doc";
        const result = await action(list, "toolbarap", "itemClick", [operation, operation], [selected, []]);
        const file = findObject(result, item => ["openUrl", "download"].includes(item.a) && typeof item.p?.[0] === "string");
        if (file) return downloadFile([{ a: "download", p: [file.p[0]] }], word ? "api-word" : "api-pdf");
        const message = findObject(result, item => item.formId === "isc_biz_message" && typeof item.pageId === "string");
        if (word && message) {
            const id = form(result, "isc_biz_message");
            try {
                const loaded = await action(id, "", "loadData");
                if (JSON.stringify(loaded).includes("暂不支持导出WORD文档")) {
                    throw new Error("DEV 开放平台 2.0 版本的 API 暂不支持导出 Word 文档");
                }
            } finally {
                await action(id, "", "close");
            }
        }
        throw new Error("DEV 未返回外部系统 API 的文档地址");
    }
    const item = context.action === "enable" ? "tblenable" : "tbldisable";
    const reply = await action(list, "toolbarap", "itemClick", [item, context.action], [selected, []]);
    if (findObject(reply, value => value.a === "showConfirm")) throw new Error("DEV 返回未核实的状态变更确认");
    step(prefix + "-status-sent", { code: context.code, operation: context.action });
}
