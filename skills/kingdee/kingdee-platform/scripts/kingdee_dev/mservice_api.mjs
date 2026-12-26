function mserviceApiColumns(grid) {
    const prefix = grid === "inputs" ? "input" : "output";
    return { field: prefix + "_field", type: prefix + "_data_type", description: prefix + "_description" };
}

async function createMserviceApiRegistration() {
    const list = await openList(context.entity);
    const loaded = await action(list, "", "loadData");
    if (!findObject(loaded, item => item.dataindex?.[context.entity + "_id"] != null && Array.isArray(item.rows))) {
        throw new Error("DEV 微服务登记列表未完成初始化");
    }
    const opened = await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]);
    const id = form(opened, context.entity);
    let closedBySave = false;
    try {
        const initial = await action(id, "", "loadData");
        const { service_type: serviceType, name, ...fields } = context.fields;
        await action(id, "", "updateValue", [], [{}, [{ k: "service_type", v: serviceType, r: -1 }]]);
        const header = { number: context.code, name: { zh_CN: name }, ...fields };
        await action(id, "", "updateValue", [], [{}, Object.entries(header).map(([k, v]) => ({ k, v, r: -1 }))]);
        if (context.category) await action(id, "group", "setItemByIdFromClient", [[context.category.id, 0]], [{}, []]);
        for (const [grid, rows] of Object.entries(context.entries)) {
            const columns = mserviceApiColumns(grid);
            await writeIntegrationEntries(id, initial, grid, rows.map(row =>
                Object.fromEntries(Object.entries(row).map(([key, value]) => [columns[key], value]))));
        }
        const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []], true);
        const duplicate = findObject(saved, item => [item.msg, item.content].some(value =>
            typeof value === "string" && value.includes("组合值与其他表单重复")));
        if (duplicate) throw new Error("DEV 已存在相同的微服务类别、云、应用、服务和方法组合");
        const failure = findObject(saved, item => ["showConfirm", "showFormValidMsg", "showErrMsg"].includes(item.a) ||
            typeof item.content === "string" && item.type === 1);
        if (failure) {
            throw new Error("DEV 未通过微服务登记保存校验");
        }
        closedBySave = saved.some(item => ["closeBrowserPage", "closeWindow"].includes(item.a));
        step("mservice-api-save-sent", { code: context.code });
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("mservice-api-close-unconfirmed", { code: context.code }));
        throw error;
    }
    if (!closedBySave) await closeWebApiEditor(id, true);
}

async function showMserviceApiRegistration() {
    const id = await openSavedTemplate(context.entity, context.id, context.code);
    try {
        const loaded = await action(id, "", "loadData");
        for (const [key, expected] of Object.entries(context.fields)) {
            const field = findObject(loaded, item => item.k === key);
            const actual = key === "name" ? field?.v?.zh_CN : field?.v;
            if (actual !== expected) throw new Error("DEV 原生登记回读字段不一致：" + key);
        }
        for (const [grid, expected] of Object.entries(context.entries)) {
            const data = findObject(loaded, item => item.k === grid && Array.isArray(item.data?.rows))?.data;
            if (!data || data.rows.length !== expected.length) throw new Error("DEV 原生登记分录数不一致：" + grid);
            const columns = mserviceApiColumns(grid);
            for (const [index, row] of data.rows.entries()) {
                if (Object.entries(columns).some(([key, column]) => (row[data.dataindex[column]] ?? "") !== expected[index][key])) {
                    throw new Error("DEV 原生登记分录值不一致：" + grid + " 第 " + (index + 1) + " 行");
                }
            }
        }
        step("mservice-api-platform-verified", { code: context.code });
    } finally {
        await closeWebApiEditor(id, true);
    }
}

async function operateMserviceApiRegistration() {
    if (mode === "mservice-api-create") return createMserviceApiRegistration();
    if (mode === "mservice-api-show") return showMserviceApiRegistration();
    if (mode === "mservice-api-import-parse") return parseWebApiImport("mservice-api");
    if (mode === "mservice-api-import-apply") return applyWebApiImport("mservice-api");
    if (mode === "mservice-api-history-compare" || mode === "mservice-api-history-restore") {
        return operateWebApiHistoryVersion("mservice-api");
    }
    if (mode === "mservice-api-history") {
        const { id, grid } = await openWebApiHistory();
        step("mservice-api-history-opened", { code: context.code, displayed: grid.rows.length });
        await action(id, "", "close");
        return;
    }
    const { list, selected } = await selectIntegrationListRow(context.entity, context);
    if (mode === "mservice-api-test") return testCustomApiRegistration(list, selected, "test", "mservice-api");
    if (mode === "mservice-api-export-zip") {
        const opened = await action(list, "toolbarap", "itemClick", ["export_batch", "export_batch"], [selected, []]);
        return downloadIntegrationZip(opened);
    }
    if (mode === "mservice-api-document") {
        const result = await action(list, "toolbarap", "itemClick", ["generate_doc", "generate_doc"], [selected, []]);
        const file = findObject(result, item => ["openUrl", "download"].includes(item.a) && typeof item.p?.[0] === "string");
        if (!file) throw new Error("DEV 未返回微服务登记的 PDF 地址");
        return downloadFile([{ a: "download", p: [file.p[0]] }], "api-pdf");
    }
    const item = context.action === "enable" ? "tblenable" : "tbldisable";
    const reply = await action(list, "toolbarap", "itemClick", [item, context.action], [selected, []]);
    if (findObject(reply, value => value.a === "showConfirm")) throw new Error("DEV 返回未核实的状态变更确认");
    step("mservice-api-status-sent", { code: context.code, operation: context.action });
}
