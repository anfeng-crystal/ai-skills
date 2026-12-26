async function createCustomApiRegistration() {
    const list = await openList(context.entity);
    await action(list, "", "loadData");
    const opened = await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]);
    const id = form(opened, context.entity);
    const initial = await action(id, "", "loadData");
    try {
        const fields = { number: context.code, ...context.fields, name: { zh_CN: context.fields.name } };
        await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
        if (context.category) {
            await action(id, "group", "setItemByIdFromClient", [[context.category.id, 0]], [{}, []]);
        }
        for (const [grid, rows] of Object.entries(context.entries)) {
            const prefix = grid === "inputs" ? "input" : "output";
            const column = key => ({ array: prefix + "_is_array", type: prefix + "_data_type",
                required: "required", default: "default_value" })[key] ?? prefix + "_" + key;
            const edits = rows.map(row => Object.fromEntries(Object.entries(row).map(([k, v]) => [column(k), v])));
            await writeIntegrationEntries(id, initial, grid, edits);
        }
        for (const [row, resource] of context.resources.entries()) {
            await action(id, "resources", "handleGotoNextRow", [{ r: row - 1 }], [{}, []]);
            await action(id, "", "updateValue", [], [{}, [{ k: "res_category", v: resource.category, r: row },
                { k: "res_alias", v: resource.alias, r: row }]]);
            await action(id, "res_ref", "setItemByIdFromClient", [[resource.id, row]], [{}, []]);
        }
        const editor = form(await action(id, "script", "click", [], [{}, []]), "ide_largertextedit");
        await action(editor, "", "loadData");
        await action(editor, "", "updateValue", [], [{}, [{ k: "textareafield", v: context.script, r: -1 }]]);
        const applied = await action(editor, "btnok", "click", [], [{}, []]);
        if (!applied.some(item => item.a === "closeWindow")) throw new Error("DEV 脚本编辑器未确认提交");
        const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
        if (findObject(saved, item => ["showFormValidMsg", "showConfirm"].includes(item.a))) {
            throw new Error("DEV 自定义 API 未通过原生保存校验");
        }
        step("custom-api-save-sent", { code: context.code });
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("custom-api-close-unconfirmed", { code: context.code }));
        throw error;
    }
    await closeWebApiEditor(id);
}

async function operateCustomApiRegistration() {
    if (mode === "custom-api-create") return createCustomApiRegistration();
    if (mode === "custom-api-status") {
        const { list, selected } = await selectIntegrationListRow(context.entity, context);
        const item = context.action === "enable" ? "tblenable" : "tbldisable";
        const reply = await action(list, "toolbarap", "itemClick", [item, context.action], [selected, []]);
        if (findObject(reply, value => value.a === "showConfirm")) throw new Error("DEV 返回了未核实的状态变更确认");
        step("custom-api-status-sent", { code: context.code, operation: context.action });
        return;
    }
    if (mode === "custom-api-test" || mode === "custom-api-document") {
        const { list, selected } = await selectIntegrationListRow(context.entity, context);
        if (mode === "custom-api-test") return testCustomApiRegistration(list, selected);
        const reply = await action(list, "toolbarap", "itemClick", ["generate_doc", "generate_doc"], [selected, []]);
        const file = findObject(reply, item => ["openUrl", "download"].includes(item.a) && typeof item.p?.[0] === "string");
        if (!file) throw new Error("DEV 未返回自定义 API 的 PDF 地址");
        return downloadFile([{ a: "download", p: [file.p[0]] }], "api-pdf");
    }
    const id = await openSavedTemplate(context.entity, context.id, context.code);
    try {
        await action(id, "", "loadData");
        const editor = form(await action(id, "script", "click", [], [{}, []]), "ide_largertextedit");
        let script;
        try {
            const loaded = await action(editor, "", "loadData");
            script = findObject(loaded, value => value.k === "textareafield")?.v;
        } finally {
            await action(editor, "", "close");
        }
        const digest = typeof script === "string" ? crypto.createHash("sha256").update(script).digest("hex") : null;
        if (digest !== context.scriptSha256) throw new Error("DEV 脚本编辑器的加载值与数据库不一致");
        step("custom-api-script-reloaded", { code: context.code, sha256: digest });
    } finally {
        await closeWebApiEditor(id);
    }
}

async function testCustomApiRegistration(list, selected, operation = "do_test", eventPrefix = "custom-api") {
    const owner = context.entity;
    const opened = await invokeNativeToolbar(list, { owner, view: "list", operation, button: operation }, [selected, []], true);
    const matchError = result => context.expectedError && findObject(result, value =>
        [value.content, value.msg].some(text => typeof text === "string" && text.includes(context.expectedError)));
    if (matchError(opened)) {
        step(eventPrefix + "-test-rejected", { code: context.code, stage: "open", matched: true });
        return;
    }
    const tester = form(opened, "isc_api_test");
    try {
        await action(tester, "", "loadData");
        if (context.testPassword) {
            await action(tester, "", "updateValue", [], [{}, [{ k: "password", v: context.testPassword, r: -1 }]]);
        }
        const sent = { input: codeEditValue(JSON.stringify(context.testInput)) };
        const response = await action(tester, "btnok", "click", [], [sent, []], true);
        const output = findObject(response, value => value.k === "output" && typeof value.v === "string")?.v;
        const decoded = output?.startsWith("&#base64#&") ? Buffer.from(output.slice(10), "base64").toString("utf8") : output;
        if (context.expectedError) {
            if (!matchError(response) && !decoded?.includes(context.expectedError)) {
                throw new Error("DEV 原生测试没有返回预期错误");
            }
            step(eventPrefix + "-test-rejected", { code: context.code, stage: "execute", matched: true });
            return;
        }
        let parsed;
        try { parsed = JSON.parse(decoded); }
        catch { throw new Error("DEV 自定义 API 测试未返回有效 JSON，请按 TraceId 检查测试结果"); }
        if (!containsJson(parsed, context.expected)) throw new Error("DEV 自定义 API 测试响应与预期不符");
        step(eventPrefix + "-test-verified", { code: context.code, passed: true });
    } finally {
        await action(tester, "", "close");
    }
}
