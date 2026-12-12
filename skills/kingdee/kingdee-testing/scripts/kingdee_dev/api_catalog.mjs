// Only the queryOpenApi definition validated by the CLI may reach the native form.
async function operateApiCatalog() {
    const { operation, ownerId, api } = context;
    if (!["dev", "prod"].includes(input.environment) || api?.code !== "queryOpenApi" || !ownerId ||
        await verifiedBrowserUser(page, origin, input.account, remaining()) !== ownerId) {
        rejectApiApp("查询清单应用与当前用户不匹配");
    }
    if (operation === "import") return importApiCatalog();
    if (operation === "grant" || operation === "revoke") return changeCatalogGrant(operation === "grant");
    if (operation === "disable" || operation === "delete") return removeCatalogApi(operation);
    rejectApiApp("不支持的清单操作");
}

async function importApiCatalog() {
    const list = await openList("openapi_apilist", "openapi_apilist_tmp");
    const opened = await invokeNativeToolbar(list, { owner: "openapi_apilist", view: "list", operation: "importapi" });
    const wizard = form(opened, "openapi_import");
    const loaded = await action(wizard, "", "loadData");
    if (!["override", "ignore"].includes(apiAppValue(loaded, "importmodel"))) rejectApiApp("无法识别导入策略");
    checkApiAppResponse(await upload(wizard, "openapi_import", "attachmentpanelap", path,
        "application/octet-stream", input.sha256));
    // loadData would reset the wizard to overwrite. Submit the verified choice with the click as well.
    const ignore = [{}, [{ k: "importmodel", v: "ignore", r: -1 }]];
    const selected = await action(wizard, "", "updateValue", [], ignore);
    if (apiAppValue(selected, "importmodel") !== "ignore") rejectApiApp("未确认忽略已有登记");
    const progress = form(await action(wizard, "btnok", "click", [], ignore), "openapi_importing_asyn");
    await action(progress, "", "loadData");
    while (true) {
        const result = await action(progress, "job_progress", "getPercent");
        if (findObject(result, x => x.percent === 100)) {
            if (!findObject(result, x => x.a === "addClientCallBack" && JSON.stringify(x.p).includes("TASKCOMPLETE"))) {
                rejectApiApp("导入终态缺少任务回调");
            }
            break;
        }
        await new Promise(resolve => setTimeout(resolve, remaining(800)));
    }
    // A completed job may have ignored a concurrent import. Only an explicit one-row insert is ours.
    const result = await action(progress, "", "clientCallBack", ["TASKCOMPLETE"]);
    const summaries = [...JSON.stringify(result).matchAll(/成功API：(\d+)个，失败API：(\d+)个，忽略API：(\d+)个/g)];
    if (summaries.length !== 1) rejectApiApp("清单导入结果不唯一，保留未确认归属的登记");
    const [imported, failed, ignored] = summaries[0].slice(1).map(Number);
    const passed = imported === 1 && failed === 0 && ignored === 0;
    step("api-catalog-action", { action: "import", imported, failed, ignored, passed });
    if (!passed) rejectApiApp("本次导入未唯一新增目标接口");
}

function catalogEntry(data, expected) {
    const grid = findObject(data, x => x.dataindex?.apiservice != null && Array.isArray(x.rows));
    if (grid?.rows.length !== Number(expected) || apiAppValue(data, "number") !== context.code ||
        apiAppFlag(data, "allowallapi") !== false || apiAppFlag(data, "isagencyuser") !== true ||
        apiAppFlag(data, "enable") !== true) rejectApiApp("测试应用或授权清单已变化");
    if (!expected) return null;
    const row = grid.rows[0], fields = grid.dataindex;
    // This form can return a null entry ID even immediately after Save. The CLI then checks
    // the grant's primary key and the parent/entry transaction in the independent database read.
    const id = row[fields.id];
    if (row[fields.apiservice]?.[0] !== context.api.code || !row.includes(context.api.route) ||
        fields.id == null || fields.rk == null || row[fields.rk] == null ||
        (id !== null && !/^[1-9]\d*$/.test(String(id)))) {
        rejectApiApp("已有授权不是本次查询清单登记");
    }
    return { row: row[fields.rk], id: id === null ? null : String(id) };
}

async function pickCatalogApi(editor, selected) {
    const { api } = context;
    const opened = await action(editor, "apiservice", "click", [], [selected, []]);
    const picker = nativePicker(opened, ["bos_listf7"], "openapi_apilist", editor);
    let closed = false;
    try {
        await action(picker, "", "loadData");
        const result = await action(picker, "filtercontainerap", "commonSearch",
            [[{ FieldName: ["number"], Value: [api.code] }], [], "entryentity"],
            [{ filtercontainerap: { triggerSearch: true } }, []]);
        const grid = rememberNativeGrid(picker, "openapi_apilist", result), index = grid.dataindex;
        const row = grid.rows[0];
        if (grid.rows.length !== 1 || row[index.number] !== api.code || row[index.name] !== api.name ||
            String(row[index.openapi_apilist_id]) !== api.id) rejectApiApp("清单选择器未匹配同一登记");
        const selection = [{ billlistap: { fieldKey: "0", row: row[0], selRows: [row[0]],
            selDatas: [[api.id, api.code, api.name, null, null]], isClientNewRow: false, clientNewRows: "" } }, []];
        await action(picker, "billlistap", "entryRowClick", [row[0]], selection);
        const reply = await action(picker, "btnok", "click", [], selection);
        closed = !!findObject(reply, x => x.a === "closeWindow");
        if (!closed || apiAppValue(reply, "apiservice")?.[0] !== api.code ||
            !findObject(reply, x => x.v === api.route)) rejectApiApp("表单未回显目标编码和完整路径");
    } finally {
        if (!closed) await action(picker, "btncancel", "click", [], [{}, []]);
    }
}

async function changeCatalogGrant(grant) {
    const editor = await openSavedTemplate("third_app", context.appId, context.code);
    let closed = false;
    try {
        const current = catalogEntry(await action(editor, "", "loadData"), !grant);
        const row = grant ? 0 : current.row;
        if (!grant && (!context.grantId || current.id !== null && current.id !== context.grantId)) {
            rejectApiApp("原授权分录已变更，已保留");
        }
        const selected = { entryentity: { row, fieldKey: "apiservice", selRows: [row], selDatas: [],
            isClientNewRow: false, clientNewRows: "", preSelRow: row } };
        const editorView = { owner: "third_app", view: "form" };
        if (grant) await invokeNativeToolbar(editor, { ...editorView, operation: "newentry", button: "addrow" });
        await action(editor, "entryentity", "entryRowClick", [row], [selected, []]);
        if (grant) {
            await pickCatalogApi(editor, selected);
        } else {
            checkApiAppResponse(await invokeNativeToolbar(editor, { ...editorView, operation: "deleteentry",
                button: "deleterow" }, [selected, []]));
        }
        const prompt = await invokeNativeToolbar(editor, { ...editorView, operation: "save" });
        const confirm = findObject(prompt, x => x.id === "saveThirdApp" &&
            x.msg === "修改第三方应用信息可能影响外部系统调用接口，请确认是否修改？");
        if (!confirm) rejectApiApp("未确认第三方应用保存提示");
        const saved = await action(editor, "", "afterConfirm", [confirm.id, 6, confirm.callbackValue || ""], [{}, []]);
        closed = !!findObject(saved, x => ["closeWindow", "closeBrowserPage"].includes(x.a));
        checkApiAppResponse(saved);
        const entry = catalogEntry(saved, grant);
        if (!JSON.stringify(saved).includes("保存成功")) rejectApiApp("未确认授权保存结果");
        const grantHash = entry?.id ? crypto.createHash("sha256").update(entry.id).digest("hex") : null;
        step("api-catalog-action", { action: context.operation, passed: true, grantHash });
    } finally {
        if (!closed) await closeWebApiEditor(editor, true);
    }
}

async function removeCatalogApi(operation) {
    const { api } = context;
    const owner = "openapi_apilist";
    const list = await openList(owner, "openapi_apilist_tmp");
    const found = await action(list, "filtercontainerap", "commonSearch",
        [[{ FieldName: ["number"], Value: [api.code] }], [], owner],
        [{ filtercontainerap: { triggerSearch: true } }, []]);
    const grid = rememberNativeGrid(list, owner, found), index = grid.dataindex;
    const row = grid.rows[0], status = operation === "disable" ? "C" : "D";
    if (grid.rows.length !== 1 || row[index.number] !== api.code || row[index.name] !== api.name ||
        String(row[index.openapi_apilist_id]) !== api.id || row[index.urlformat] !== api.route ||
        row[index.status] !== status) rejectApiApp("清单登记或状态不匹配，未执行清理");
    const selection = [{ billlistap: { fieldKey: "0", row: row[0], selRows: [row[0]],
        selDatas: [[api.id, api.code, api.name, null]], isClientNewRow: false, clientNewRows: "" } }, []];
    await action(list, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], selection);
    const opened = await invokeNativeToolbar(list, { owner, view: "list",
        operation: operation === "disable" ? "statusch" : "delete" }, selection);
    if (operation === "disable") {
        const modal = form(opened, "openapi_apilist_status");
        if (apiAppValue(await action(modal, "", "loadData"), "status") !== "C") rejectApiApp("清单状态已改变");
        const disable = [{}, [{ k: "status", v: "D", r: -1 }]];
        const reply = await action(modal, "", "updateValue", [], disable);
        if (apiAppValue(reply, "status") !== "D") rejectApiApp("未确认禁用状态");
        checkApiAppResponse(await action(modal, "btnok", "click", [], disable));
    } else {
        const confirm = findObject(opened, x => x.id === "contentChange" &&
            x.msg === "删除选中的1张单据后将无法恢复，是否确认删除？");
        if (!confirm) rejectApiApp("未确认只删除一条登记");
        const result = await action(list, "", "afterConfirm", [confirm.id, 6, confirm.callbackValue || ""], selection);
        if (!JSON.stringify(result).includes("删除成功")) rejectApiApp("未确认清单删除结果");
    }
    step("api-catalog-action", { action: operation, passed: true });
}
