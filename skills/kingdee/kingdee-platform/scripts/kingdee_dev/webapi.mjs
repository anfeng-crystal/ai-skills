function codeEditValue(value) {
    return "&#base64#&" + Buffer.from(value).toString("base64");
}

async function createWebApiRegistration() {
    const webapiForm = "isc_apic_webapi";
    const swagger = mode === "webapi-import-swagger";
    const direct = mode === "webapi-create-native";
    const list = await openList(webapiForm);
    await action(list, "", "loadData");
    let id;
    if (direct) {
        const reply = await action(list, "toolbarap", "itemClick", ["tblnew", "new_webapi"], [{}, []]);
        id = form(reply, webapiForm);
    } else {
        const operation = swagger ? "import_by_swagger" : "import_by_curl";
        const imported = await action(list, "toolbarap", "itemClick", [operation, operation], [{}, []]);
        const wizardForm = swagger ? "isc_import_swagger" : "isc_import_api";
        const wizard = form(imported, wizardForm);
        await action(wizard, "", "loadData");
        id = form(await parseWebApiDefinition(wizard, wizardForm), webapiForm);
    }
    const initial = await action(id, "", "loadData");
    try {
        if (swagger) await configureSwaggerRequest(id, initial);
        const fields = { number: context.code, name: context.name, ...context.fields };
        if (direct) Object.assign(fields, { method: context.method, url_path: context.urlPath });
        await writeWebApiFields(id, fields);
        for (const [entry, rows] of Object.entries(context.entries)) await writeIntegrationEntries(id, initial, entry, rows);
        await saveWebApiRegistration(id);
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("webapi-editor-close-unconfirmed", { code: context.code }));
        throw error;
    }
    if (mode !== "webapi-create") await closeWebApiEditor(id);
}

async function parseWebApiDefinition(wizard, wizardForm) {
    try {
        const controls = {};
        if (context.path) {
            await upload(wizard, wizardForm, "attachmentpanelap", context.path, "application/octet-stream",
                context.sha256, null, false, "iscb");
        } else {
            controls.codeeditap = codeEditValue(context.content ?? context.curl);
        }
        const parsed = await action(wizard, "btnok", "click", [], [controls, []]);
        const selection = findObject(parsed, item => item.formId === "isc_swagger_oper_select" &&
            typeof item.pageId === "string");
        if (selection) return await selectWebApiOperation(form(parsed, "isc_swagger_oper_select"));
        form(parsed, "isc_apic_webapi");
        return parsed;
    } catch (error) {
        await action(wizard, "", "close", [], [], true).catch(() => {});
        throw error;
    }
}

async function selectWebApiOperation(id) {
    try {
        const loaded = await action(id, "", "loadData");
        const grid = findObject(loaded, item => item.k === "entryentity" && Array.isArray(item.data?.rows));
        const column = grid?.data.dataindex?.operation;
        if (column == null) throw new Error("DEV 未返回 Swagger 操作列表");
        const matches = grid.data.rows.filter(row => {
            const value = row[column];
            const split = typeof value === "string" ? value.lastIndexOf("/") : -1;
            return split > 0 && matchesWebApiOperation(value.slice(0, split), value.slice(split + 1));
        });
        if (matches.length !== 1) throw new Error("Swagger 操作未唯一匹配，请用 --operation 和 --method 选择");
        const row = matches[0][0];
        const selected = { entryentity: { row, fieldKey: "operation", selRows: [row], selDatas: [],
            isClientNewRow: false, clientNewRows: "" } };
        await action(id, "entryentity", "entryRowClick", [row], [selected, []]);
        const parsed = await action(id, "btnok", "click", [], [selected, []]);
        form(parsed, "isc_apic_webapi");
        return parsed;
    } catch (error) {
        await action(id, "", "close", [], [], true).catch(() => {});
        throw error;
    }
}

function matchesWebApiOperation(url, method) {
    if (context.method && String(method).toUpperCase() !== context.method) return false;
    if (!context.operation) return true;
    if (!context.operation.startsWith("/")) return url === context.operation;
    return new URL(url, origin).pathname === new URL(context.operation, origin).pathname;
}

async function configureSwaggerRequest(id, loaded) {
    const read = key => findObject(loaded, item => item.k === key)?.v;
    const url = (read("url_prefix") ?? "") + (read("url_path") ?? "");
    const method = read("method");
    if (!matchesWebApiOperation(url, method)) {
        throw new Error("DEV 解析后的 WebAPI 地址或请求方式与所选操作不一致");
    }
    const key = "web_req_header";
    const grid = findObject(loaded, item => item.k === key && Array.isArray(item.data?.rows))?.data;
    const nameField = "req_h_param_name";
    const valueField = "req_h_param_value";
    const matches = (grid?.rows ?? []).filter(row => row[grid.dataindex[nameField]]?.toLowerCase() === "content-type");
    const current = matches[0];
    const contentType = context.contentType ?? current?.[grid.dataindex[valueField]];
    if (!contentType && String(method).toUpperCase() === "POST") {
        throw new Error("DEV 的 POST 登记要求常量 Content-Type，请通过 --content-type 填写请求体格式");
    }
    if (context.contentType) {
        if (!grid || matches.length > 1) throw new Error("DEV 未找到可唯一修改的 Content-Type 请求头");
        const previousName = current?.[grid.dataindex[nameField]] ?? null;
        const values = { [nameField]: previousName ?? "Content-Type", [valueField]: contentType };
        await editWebApiEntries(id, loaded, [{ grid: key, nameField, row: current?.[0] ?? grid.rows.length,
            previousName, values }]);
    }
}

async function writeWebApiFields(id, fields, currentName = {}) {
    if (context.source) await selectRuleReference(id, "group", context.source, "isc_data_source");
    const editable = { ...fields };
    delete editable.url_prefix;
    if (Object.keys(editable).length) {
        const edits = Object.entries(editable).map(([k, value]) => ({
            k, v: k === "name" ? { ...currentName, zh_CN: value } : value, r: -1,
        }));
        await action(id, "", "updateValue", [], [{}, edits]);
    }
}

async function updateWebApiRegistration() {
    const id = await openSavedTemplate("isc_apic_webapi", context.id, context.code);
    const loaded = await action(id, "", "loadData");
    const edit = await action(id, "tbmain", "itemClick", ["bar_modify", "modify"], [{}, []]);
    if (!edit.some(item => item.a === "setFormStatus") || findObject(edit, item => item.a === "showConfirm")) {
        throw new Error("DEV 未确认 WebAPI 已进入修改状态");
    }
    try {
        const name = findObject(loaded, item => item.k === "name")?.v;
        await writeWebApiFields(id, context.fields, name && typeof name === "object" ? name : {});
        await editWebApiEntries(id, loaded);
        await saveWebApiRegistration(id);
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("webapi-editor-close-unconfirmed", { code: context.code }));
        throw error;
    }
    await closeWebApiEditor(id);
}

async function editWebApiEntries(id, loaded, updates = context.entryUpdates) {
    const nextRow = new Map();
    for (const edit of updates) {
        const grid = findObject(loaded, item => item.k === edit.grid && Array.isArray(item.data?.rows));
        const nameColumn = grid?.data.dataindex?.[edit.nameField];
        if (nameColumn == null) throw new Error("DEV 未加载 WebAPI 分录名称列：" + edit.grid);
        if (edit.previousName !== null) {
            const previous = grid.data.rows.find(row => row[0] === edit.row);
            if (previous?.[nameColumn] !== edit.previousName) throw new Error("DEV WebAPI 分录已变化：" + edit.grid);
        } else {
            const appendAt = nextRow.get(edit.grid) ?? grid.data.rows.length;
            if (appendAt !== edit.row) throw new Error("DEV WebAPI 分录行号与回读不一致：" + edit.grid);
            await action(id, edit.grid, "handleGotoNextRow", [{ r: edit.row - 1 }], [{}, []]);
            nextRow.set(edit.grid, appendAt + 1);
        }
        const edits = Object.entries(edit.values).map(([k, v]) => ({ k, v, r: edit.row }));
        await action(id, "", "updateValue", [], [{}, edits]);
    }
}

async function closeWebApiEditor(id, discard = false) {
    let closed = await action(id, "", "close");
    if (discard) {
        const prompt = findObject(closed, item => item.id === "continue_close" &&
            item.msg?.replace(/\r?\n/g, "") === "检测到您有更改内容，是否不保存直接退出？若不保存，将丢失这些更改。");
        if (prompt) closed = await action(id, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [{}, []]);
    }
    if (!closed.some(item => ["closeBrowserPage", "closeWindow"].includes(item.a))) {
        throw new Error("DEV 未确认关闭 WebAPI 修改页");
    }
}

async function saveWebApiRegistration(id) {
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    const nativeWarning = findObject(saved, item => item.a === "ShowNotificationMsg");
    if (nativeWarning && findObject(nativeWarning, item => typeof item.content === "string" &&
        item.content.includes("Content-Type") && item.content.includes("请求头"))) {
        throw new Error("DEV 保存校验要求填写常量 Content-Type 请求头");
    }
    if (findObject(saved, item => item.a === "showConfirm" || item.a === "showTipNotification")) {
        throw new Error("DEV WebAPI 保存被拦截，请按 TraceId 核对原生提示");
    }
    const rejected = findObject(saved, item => item.a === "showFormValidMsg");
    if (rejected) {
        const fields = rejected.p?.map(item => item.f).filter(key => /^[a-z_]+$/.test(key));
        throw new Error("WebAPI 登记未通过原生保存校验" + (fields?.length ? "：" + fields.join("、") : ""));
    }
    step("webapi-save-sent", { code: context.target?.code ?? context.code });
}

async function copyWebApiRegistration() {
    const entity = "isc_apic_webapi";
    const { list, selected } = await selectIntegrationListRow(entity, context);
    const copied = await action(list, "toolbarap", "itemClick", ["tblcopy", "copy"], [selected, []]);
    const id = form(copied, entity);
    try {
        const loaded = await action(id, "", "loadData");
        const field = key => findObject(loaded, item => item.k === key)?.v;
        if (field("number") || !["0", 0, false].includes(field("enable")) || field("is_publish") !== false) {
            throw new Error("DEV 未返回可保存为停用副本的原生复制表单");
        }
        const fields = { number: context.target.code, name: context.target.name, not_publish: true };
        if (context.target.path !== null) fields.url_path = context.target.path;
        await writeWebApiFields(id, fields, context.target.translations);
        await saveWebApiRegistration(id);
    } catch (error) {
        await closeWebApiEditor(id, true).catch(() => step("webapi-editor-close-unconfirmed", { code: context.target.code }));
        throw error;
    }
    await closeWebApiEditor(id);
}

async function createWebApiLink() {
    const list = await openList("isc_database_link");
    await action(list, "", "loadData");
    const opened = await action(list, "toolbarap", "itemClick", ["tblnew", "addnew"], [{}, []]);
    const chooser = form(opened, "isc_database_link_chose");
    await action(chooser, "", "loadData");
    const found = await action(chooser, "searchap", "search", [["WebAPI"]], [{ searchap: "WebAPI" }, []]);
    const grid = findObject(found, item => item.dataindex?.isc_connection_type_id != null && Array.isArray(item.rows));
    const matches = grid?.rows.filter(row => row[grid.dataindex.number] === "WebAPI" &&
        String(row[grid.dataindex.isc_connection_type_id]) === context.typeId);
    if (matches?.length !== 1) throw new Error("DEV 连接类型选择器未返回唯一的通用 WebAPI 类型");
    const [row] = matches;
    const selection = { billlistap: { fieldKey: "0", row: row[0], selRows: [row[0]],
        selDatas: [[context.typeId, "WebAPI", row[grid.dataindex.name], null]], isClientNewRow: false, clientNewRows: "" } };
    await action(chooser, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], [selection, []]);
    const id = form(await action(chooser, "buttonap", "click", [], [selection, []]), "isc_database_link_webapi");
    await action(id, "", "loadData");
    const fields = { number: context.code, name: { zh_CN: context.name }, server_ip: context.host,
        server_port: context.port, http_protocal: context.scheme };
    await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    if (findObject(saved, item => item.a === "showFormValidMsg")) throw new Error("WebAPI 连接未通过原生保存校验");
    step("webapi-link-save-sent", { code: context.code });
}

async function createWebApiSource() {
    const id = await openSavedTemplate("isc_database_link_webapi", context.id, context.code);
    const opened = await action(id, "tbmain", "itemClick", ["create_data_source", "create_data_source"], [{}, []]);
    const source = form(opened, "isc_data_source");
    const loaded = await action(source, "", "loadData");
    if (findObject(loaded, item => item.k === "number")?.v !== context.code) {
        throw new Error("DEV 数据源新增窗口没有回显对应连接的编码");
    }
    const saved = await action(source, "save", "click", [], [{}, []]);
    if (findObject(saved, item => item.a === "showFormValidMsg")) throw new Error("WebAPI 数据源未通过原生保存校验");
    step("webapi-source-save-sent", { code: context.code });
}

async function changeWebApiStatus() {
    const { list, selected } = await selectIntegrationListRow("isc_apic_webapi", context);
    const item = context.action === "enable" ? "baritemap3" : "disable";
    const result = await action(list, "toolbarap", "itemClick", [item, context.action], [selected, []]);
    if (findObject(result, item => item.a === "showConfirm")) throw new Error("DEV 返回尚未核对的 WebAPI 状态确认");
    step("webapi-status-sent", { code: context.code, operation: context.action });
}

async function operateWebApiTransfer() {
    if (mode === "webapi-copy") {
        await copyWebApiRegistration();
        return;
    }
    if (mode === "webapi-export-zip") {
        const { list, selected } = await selectIntegrationListRow("isc_apic_webapi", context);
        const opened = await action(list, "toolbarap", "itemClick", ["export_zip", "export_zip"], [selected, []]);
        return downloadIntegrationZip(opened);
    }
    if (mode === "webapi-import-parse") {
        await parseWebApiImport();
        return;
    }
    if (mode === "webapi-import-ai") {
        await importWebApiByAi();
        return;
    }
    if (mode === "webapi-history") {
        const { id, grid } = await openWebApiHistory();
        step("webapi-history-opened", { code: context.code, displayed: grid.rows.length });
        await action(id, "", "close");
        return;
    }
    if (mode === "webapi-history-compare" || mode === "webapi-history-restore") {
        await operateWebApiHistoryVersion();
        return;
    }
    await applyWebApiImport();
}

async function openWebApiHistory() {
    const owner = context.entity ?? "isc_apic_webapi";
    const { list, selected } = await selectIntegrationListRow(owner, context);
    const button = owner === "isc_apic_webapi" ? "baritemap2" : "show_history";
    const result = await invokeNativeToolbar(list, { owner, view: "list", operation: "show_history", button }, [selected, []]);
    const id = nativeFormId(result, "bos_list");
    rememberNativePage(id, "isc_res_history", true);
    try {
        const grid = rememberNativeGrid(id, "isc_res_history", await action(id, "", "loadData"));
        return { id, grid };
    } catch (error) {
        nativePageOwners.delete(id);
        throw error;
    }
}

async function operateWebApiHistoryVersion(prefix = "webapi") {
    const { id } = await openWebApiHistory();
    try {
        // Native history actions resolve the selected snapshots by primary key in selDatas.
        const selected = { billlistap: { fieldKey: "0", row: context.versions.length - 1,
            selRows: context.versions.map((_, index) => index),
            selDatas: context.versions.map(({ id }) => [id, context.code, null, null]),
            isClientNewRow: false, clientNewRows: "" } };
        if (mode === prefix + "-history-restore") {
            await restoreWebApiVersion(id, selected, prefix);
            return;
        }
        const compared = await invokeNativeToolbar(id, { owner: "isc_res_history", view: "list", operation: "diff_comp" }, [selected, []]);
        const modal = form(compared, "isc_diff_comp");
        try {
            const loaded = await action(modal, "", "loadData");
            const content = findObject(loaded, item => item.k === "content" && typeof item.v === "string")?.v;
            const counts = Object.fromEntries(Object.entries({ added: "newcount", updated: "updatecount", deleted: "deletecount" })
                .map(([kind, key]) => [kind, Number(findObject(loaded, item => item.k === key && /^\d+$/.test(item.v))?.v)]));
            if (!content?.trim() || !Object.values(counts).every(Number.isSafeInteger)) {
                throw new Error("DEV 未返回完整的原生比较结果");
            }
            step(prefix + "-history-native-comparison", { counts });
        } finally {
            await action(modal, "", "close");
        }
    } finally {
        await action(id, "", "close");
    }
}

async function restoreWebApiVersion(id, selected, prefix) {
    const opened = await invokeNativeToolbar(id, { owner: "isc_res_history", view: "list", operation: "restore" }, [selected, []]);
    const prompt = findObject(opened, item => item.id === "continue_restore" &&
        item.msg === "当前环境存在的ID相同的资源将会被覆盖，是否继续？");
    if (!prompt || String(prompt.callbackValue) !== context.versions[0].id) {
        throw new Error("DEV 未返回与指定历史版本一致的还原确认");
    }
    const finished = await action(id, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue], [selected, []]);
    const tip = findObject(finished, item => [item.msg, item.content, item.title].some(
        message => message === "还原成功" || message === "已是当前版本"));
    if (!tip) throw new Error("DEV 未返回可识别的历史还原结果，请先回读登记");
    step(prefix + "-history-native-restore", { version: context.versions[0].version,
        unchanged: [tip.msg, tip.content, tip.title].includes("已是当前版本") });
}

async function importWebApiByAi() {
    const entity = "isc_create_webapi_by_ai";
    const list = await openList("isc_apic_webapi");
    await action(list, "", "loadData");
    const opened = await action(list, "toolbarap", "itemClick", ["import_by_ai", "import_by_ai"], [{}, []]);
    const id = form(opened, entity);
    let closed = false;
    try {
        await action(id, "", "loadData");
        await selectRuleReference(id, "data_source", context.source, "isc_data_source");
        for (const document of context.documents) {
            await upload(id, entity, "attachmentpanelap", document.path, "application/octet-stream",
                document.sha256, null, false, "iscb");
        }
        const result = await action(id, "btnok", "click", [], [{}, []], true, 120000);
        closed = result.some(item => ["closeWindow", "closeBrowserPage"].includes(item.a));
        const text = JSON.stringify(result);
        const blocked = ["请先按tips链接指引配置集成智能机器人", "请至少上传一个文档", "请选择一个数据源",
            "WebAPI生成助手返回的信息不是json无法解析", "WebAPI生成助手没有返回任何信息"]
            .find(message => text.includes(message));
        if (blocked) {
            step("webapi-ai-import-outcome", { blocked });
            return;
        }
        const count = Number(text.match(/已为您生成\s*(\d+)\s*个WebAPI/)?.[1]);
        if (!(count > 0)) throw new Error("DEV AI 导入未回报生成数量，请核对本次 TraceId");
        step("webapi-ai-import-outcome", { count });
    } finally {
        if (!closed) await closeWebApiEditor(id, true).catch(() =>
            step("webapi-ai-close-unconfirmed", { source: context.source.code }));
    }
}

async function parseWebApiImport(prefix = "webapi") {
    const owner = context.entity ?? "isc_apic_webapi";
    const list = await openList(owner);
    await action(list, "", "loadData");
    const [button, operation] = {
        "mservice-api": ["import_data", "import_data"], "flow-api": ["importAPI", "importapi"],
        "data-integration": ["导入方案", "importschema"],
    }[prefix] ?? ["import", "import"];
    const opened = await invokeNativeToolbar(list, { owner, view: "list", operation, button });
    const id = form(opened, "isc_dts_imp");
    const taskField = item => item.k === "billno";
    const task = findObject(opened, taskField)?.v ?? findObject(await action(id, "", "loadData"), taskField)?.v;
    if (typeof task !== "string" || !/^[A-Za-z0-9-]{4,32}$/.test(task)) {
        throw new Error("DEV 文件导入窗口未返回新任务单号");
    }
    await upload(id, "isc_dts_imp", "attachmentpanel", context.path, "application/octet-stream",
        context.sha256, null, false, "iscb");
    const result = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    const prompt = findObject(result, item => item.id === "contentChange" &&
        item.msg === "请确认需要导入的文件已全部上传");
    if (!prompt) throw new Error("DEV 未返回已核实的文件上传确认");
    const job = await action(id, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [{}, []]);
    const executor = form(job, "isc_job_executor");
    step(prefix + "-import-parse-started", { task });
    await action(executor, "", "loadData");
}

async function applyWebApiImport(prefix = "webapi") {
    await navigateNativePage(origin + "/ierp/?formId=isc_dts_imp&pkId=" + encodeURIComponent(context.id));
    const selector = '[data-form-id="isc_dts_imp"][data-page-id]';
    await page.waitForSelector("loc=css:" + selector, { state: "visible", timeout: remaining() });
    const id = rememberNativePage(await page.evaluate(value => document.querySelector(value).getAttribute("data-page-id"),
        selector), "isc_dts_imp");
    const loaded = await action(id, "", "loadData");
    const field = key => findObject(loaded, item => item.k === key)?.v;
    const grid = findObject(loaded, item => item.k === "main_resources" && Array.isArray(item.data?.rows));
    const codeIndex = grid?.data.dataindex?.main_res_number;
    if (field("billno") !== context.task || field("state") !== "READY" || field("progress") !== "PARSED" ||
        codeIndex == null || grid.data.rows.length !== 1 || grid.data.rows[0][codeIndex] !== context.code) {
        throw new Error("DEV 导入页面未回读到指定的待导入任务和主资源");
    }
    const result = await action(id, "tbmain", "itemClick", ["btn_import", "import"], [{}, []]);
    const prompt = findObject(result, item => item.id === "import" &&
        item.msg?.startsWith("导入前，请确认下列内容已检查完毕：") && item.msg.includes("主资源仅支持覆盖"));
    if (!prompt) throw new Error("DEV 未返回已核实的 DTS 文件导入确认");
    const job = await action(id, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [{}, []]);
    const executor = form(job, "isc_job_executor");
    step(prefix + "-import-apply-started", { task: context.task });
    await action(executor, "", "loadData");
}

function containsJson(actual, expected) {
    if (expected === null || typeof expected !== "object") return actual === expected;
    if (typeof actual !== "object" || actual === null || Array.isArray(expected) !== Array.isArray(actual)) return false;
    if (Array.isArray(expected) && expected.length !== actual.length) return false;
    return Object.entries(expected).every(([key, value]) => Object.hasOwn(actual, key) && containsJson(actual[key], value));
}

async function testWebApiRegistration() {
    const id = await openSavedTemplate("isc_apic_webapi", context.id, context.code);
    const opened = await action(id, "tbmain", "itemClick", ["btn_test", "test"], [{}, []]);
    const tester = form(opened, "isc_webapi_test");
    await action(tester, "", "loadData");
    const input = { query: "req_urlparam", headers: "req_head", body: "req_body" };
    const posted = Object.fromEntries(Object.entries(context.input).map(([key, value]) =>
        [input[key], codeEditValue(JSON.stringify(value))]));
    const result = await action(tester, "btnok", "click", [], [posted, []], true);
    const response = findObject(result, item => item.k === "resp_body" && typeof item.v === "string");
    if (!response) throw new Error("DEV WebAPI 测试未返回响应内容");
    const actual = response.v.startsWith("&#base64#&") ? Buffer.from(response.v.slice(10), "base64").toString("utf8") : response.v;
    let passed = false;
    if (context.expectedJson) {
        try { passed = containsJson(JSON.parse(actual), context.expectedJson); }
        catch { throw new Error("DEV WebAPI 测试响应不是期望的 JSON"); }
    } else {
        const expected = context.expectedError ?? context.expectedText;
        passed = Boolean(expected) && actual.includes(expected);
    }
    if (!passed) throw new Error("DEV WebAPI 测试响应与预期不符");
    step("webapi-test-verified", { code: context.code, passed: true });
}
