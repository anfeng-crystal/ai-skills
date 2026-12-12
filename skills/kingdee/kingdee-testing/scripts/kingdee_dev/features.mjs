async function checkPlatformForm(entry = context) {
    const { form: code, list, bill, resource, parameters = {}, menu } = entry;
    let id;
    if (bill) {
        await openList(bill, code, parameters);
    } else if (list) {
        await openList(code);
    } else {
        const query = new URLSearchParams({ formId: code });
        for (const [key, value] of Object.entries(parameters)) {
            if (key !== "formId") query.set(key, String(value));
        }
        await navigateNativePage(origin + "/ierp/?" + query);
        const selector = '[data-form-id="' + code + '"][data-page-id]';
        await page.waitForSelector("loc=css:" + selector, { state: "visible", timeout: remaining() });
        id = rememberNativePage(await page.evaluate(value => document.querySelector(value).getAttribute("data-page-id"), selector), code);
    }
    if (id) {
        const loaded = await action(id, "", "loadData");
        const invalid = findObject(loaded, value =>
            typeof value.msg === "string" && /功能出错|会话超时|没有权限|无权限|加载失败/.test(value.msg));
        if (invalid) throw new Error("平台未成功加载该功能");
    }
    step("platform-form-loaded", { form: code, resource, menu, view: list || bill ? "list" : "form" });
}

async function checkIntegrationMenu() {
    let failed = 0;
    let checked = 0;
    for (const entry of context.entries) {
        if (Date.now() >= deadline) break;
        try {
            await checkPlatformForm(entry);
        } catch (error) {
            step("platform-form-failed", { resource: entry.resource, menu: entry.menu, error: String(error.message).slice(0, 160) });
            failed += 1;
        }
        checked += 1;
    }
    step("integration-menu-checked", {
        passed: checked - failed, failed: context.entries.length - checked + failed, total: context.entries.length,
    });
}

async function queryTemplate() {
    await navigateNativePage(origin + "/ierp/?formId=bd_ksql_query_function");
    await page.waitForSelector('loc=css:[data-form-id="bd_ksql_query_view"] #dbroute',
        { state: "visible", timeout: remaining() });
    const contextIds = await page.evaluate(() => ({
        root: document.querySelector('[data-form-id="bd_ksql_query_function"]')?.getAttribute("data-page-id"),
        editor: document.querySelector('[data-form-id="bd_ksql_query_view"]')?.getAttribute("data-page-id"),
        route: document.querySelector("#dbroute")?.innerText,
    }));
    if (!contextIds.root || !contextIds.editor || !contextIds.route?.includes("系统库")) {
        throw new Error("原生查询分析器没有加载 DEV 系统库");
    }
    const { code } = context;
    const sql = "select fnumber from t_bas_importtemplate where fnumber = '" + code + "'";
    const text = "&#base64#&" + Buffer.from(sql).toString("base64");
    const editors = { [contextIds.editor]: [{ sqlarea: { v: text } }, []] };
    const result = await action(rememberNativePage(contextIds.root, "bd_ksql_query_function"), "toolbarap", "itemClick",
        ["button_execute_ksql", "button_ksql_code"], [{}, [], editors]);
    const resultId = form(result, "bd_ksql_result_grid");
    const data = await action(resultId, "", "loadData");
    const grid = findObject(data, item => Array.isArray(item.rows));
    if (grid?.rows.length !== 1 || !grid.rows[0].includes(code)) {
        throw new Error("DEV 原生查询结果与指定模板编码不一致");
    }
    step("query-verified", { rows: 1, code });
}

async function openJUnitEditor(pk) {
    const code = "ide_unit_test_detail";
    const query = new URLSearchParams({ formId: code });
    if (pk) query.set("pkId", pk);
    await navigateNativePage(origin + "/ierp/?" + query);
    const selector = '[data-form-id="' + code + '"][data-page-id]';
    await page.waitForSelector("loc=css:" + selector, { state: "visible", timeout: remaining() });
    return rememberNativePage(await page.evaluate(value => document.querySelector(value).dataset.pageId, selector), code);
}

async function registerJUnitCase() {
    const id = await openJUnitEditor();
    const initial = await action(id, "", "loadData");
    if (findObject(initial, item => item.k === "framechose")?.v !== "0") {
        throw new Error("DEV 用例编辑器未进入 Java JUnit 新增状态");
    }
    const picker = nativePicker(await action(id, "txt_object", "click", [], [{}, []]), ["bos_treelistf7"], "bos_entityobject", id);
    await action(picker, "", "loadData");
    const searched = await action(picker, "filtercontainerap", "commonSearch",
        [[{ FieldName: ["number", "name"], Value: [context.object] }], [], "bos_entityobject"],
        [{ filtercontainerap: { triggerSearch: true } }, []]);
    const grid = rememberNativeGrid(picker, "bos_entityobject", searched);
    const matches = grid?.rows.filter(row => row[grid.dataindex.number] === context.object) || [];
    if (matches.length !== 1) throw new Error("业务对象选择窗口未返回唯一目标");
    const row = matches[0];
    const selection = { billlistap: {
        fieldKey: "0", row: row[0], selRows: [row[0]], isClientNewRow: false, clientNewRows: "",
        selDatas: [[row[grid.dataindex.bos_entityobject_id], context.object, row[grid.dataindex.name], null, null]],
    } };
    await action(picker, "billlistap", "entryRowClick", [row[0]], [selection, []]);
    const selected = await action(picker, "btnok", "click", [], [selection, []]);
    if (findObject(selected, item => item.k === "txt_object")?.v?.[0] !== context.object) {
        throw new Error("DEV 用例未回显指定业务对象");
    }
    await selectJUnitOwner(id);
    const plugins = { itemId: null, propertyName: null, metaType: null, alias: "", value: [
        { Type: 0, _Type_: "Plugin", ClassName: context.plugin, Enabled: true, rowKey: null },
    ] };
    const values = { txt_number: context.code, multi_txt_name: { zh_CN: context.name },
        txt_test_plugin: JSON.stringify(plugins), txt_param: context.params };
    await action(id, "", "updateValue", [], [{}, Object.entries(values).map(([k, v]) => ({ k, v, r: -1 }))]);
    await saveJUnitCase(id);
    step("junit-registration-sent", { code: context.code });
}

async function selectJUnitOwner(id) {
    const picker = nativePicker(await action(id, "responsers", "click", [], [{}, []]), ["bos_usertreelistf7"], "bos_user", id);
    await action(picker, "", "loadData");
    const result = await action(picker, "filtercontainerap", "commonSearch",
        [[{ FieldName: ["number"], Value: [context.owner.number] }], [], "bos_user"],
        [{ filtercontainerap: { triggerSearch: true } }, []]);
    const grid = rememberNativeGrid(picker, "bos_user", result);
    const matches = grid?.rows.filter(row => row[grid.dataindex.number] === context.owner.number
        && String(row[grid.dataindex.bos_user_id]) === context.owner.id) || [];
    if (matches.length !== 1) throw new Error("负责人选择窗口未返回唯一目标");
    const row = matches[0];
    const selection = userSelection(matches, grid.dataindex);
    await action(picker, "billlistap", "entryRowClick", [row[0]], [selection, []]);
    const selected = await action(picker, "btnok", "click", [], [selection, []]);
    if (findObject(selected, item => item.k === "responsers")?.v !== row[grid.dataindex.name]) {
        throw new Error("DEV 用例未回显指定负责人");
    }
}

async function saveJUnitCase(id) {
    const saved = await action(id, "btn_save", "click", [], [{}, []], true);
    const failure = findObject(saved, item => item.a === "showErrMsg" || item.type === 1 && item.content);
    if (failure) {
        const message = findObject(failure, item => typeof (item.msg || item.content) === "string");
        const reason = String(message?.msg || message?.content || "").split(/\r?\n/)[0].slice(0, 180);
        throw new Error("DEV 用例保存失败" + (reason ? "：" + reason : ""));
    }
}

async function publishJUnitCase() {
    const id = await openJUnitEditor(context.id);
    const loaded = await action(id, "", "loadData");
    if (findObject(loaded, item => item.k === "txt_number")?.v !== context.code) {
        throw new Error("DEV 用例编辑器未加载指定用例");
    }
    await action(id, "", "updateValue", [], [{}, [{ k: "checkreleasetype", v: true, r: -1 }]]);
    await saveJUnitCase(id);
    step("junit-publish-sent", { code: context.code });
}

async function runJUnitCase() {
    await navigateNativePage(origin + "/ierp/?formId=ide_unit_test");
    await page.waitForSelector('loc=css:[data-btn-key="btntestselect"]',
        { state: "visible", timeout: remaining() });
    const id = await page.evaluate(() =>
        document.querySelector('[data-form-id="ide_unit_test"]')?.getAttribute("data-page-id"));
    if (!id) throw new Error("执行选中用例入口没有加载");
    rememberNativePage(id, "ide_unit_test");
    const loaded = await action(id, "", "loadData");
    const model = findObject(loaded, item => Array.isArray(item.rows) && item.dataindex?.number != null);
    const matches = model?.rows.filter(row =>
        row[model.dataindex.number] === context.code && row[model.dataindex.objectnumber] === context.object) || [];
    if (matches.length !== 1) throw new Error("当前平台用例清单没有加载指定用例，请按编码查验");
    const row = matches[0][0];
    await action(id, "entryentity", "entryRowClick", [row], [{ entryentity: {
        fieldKey: "0", row, selRows: [row], selDatas: [], isClientNewRow: false, clientNewRows: "",
    } }, []]);
    const result = await action(id, "toolbarap", "itemClick", ["btntestselect", ""], [{}, []], true);
    if (findObject(result, item => item.a === "showConfirm")) throw new Error("JUnit 返回了未核实的执行确认");
    step("junit-executed", { code: context.code });
}

async function detectSchedule() {
    const { id, code } = context;
    await navigateNativePage(origin + "/ierp/?formId=sch_schedule&pkId=" + encodeURIComponent(id));
    await page.waitForFunction(number => document.querySelector("#number input")?.value === number,
        code, { timeout: remaining() });
    const pageId = await page.evaluate(() =>
        document.querySelector('[data-form-id="sch_schedule"]')?.getAttribute("data-page-id"));
    if (!pageId) throw new Error("目标 DEV 调度计划没有加载");
    const prompt = await action(rememberNativePage(pageId, "sch_schedule"), "toolbarap", "itemClick",
        ["btndetecttask", "detecttask"], [{}, []]);
    const confirm = findObject(prompt, item => item.msg === "是否检测该计划？" && typeof item.id === "string");
    if (!confirm) throw new Error("平台未返回该调度计划的检测确认");
    const result = await action(pageId, "", "afterConfirm", [confirm.id, 6, confirm.callbackValue || ""], [{}, []], true);
    const report = findObject(result, item => typeof item.formId === "string" && typeof item.pageId === "string");
    if (report?.formId !== "sch_detecttask") throw new Error("平台未返回调度检测窗口");
    rememberNativePage(report.pageId, report.formId, false, report.appId);
    await action(report.pageId, "", "loadData", [], [], true);
    step("schedule-detection-started", { code, report: report.formId });
    while (deadline - Date.now() > 4500) {
        const update = await action(report.pageId, "progressbarap", "getPercent", [], [], true);
        if (findObject(update, item => item.percent === 100 || item.a === "closeWindow")) break;
        await new Promise(resolve => setTimeout(resolve, Math.min(remaining(), 1500)));
    }
}

async function loadWorkflow() {
    const { id, code, bill } = context;
    await navigateNativePage(origin + "/ierp/?formId=wf_model&pkId=" + encodeURIComponent(id));
    await page.waitForFunction(({ code, bill }) => document.querySelector("#key input")?.value === code
        && document.querySelector("#entrabill input")?.value === bill, { code, bill }, { timeout: remaining() });
    const pageId = await page.evaluate(() =>
        document.querySelector('[data-form-id="wf_model"]')?.getAttribute("data-page-id"));
    if (!pageId) throw new Error("DEV 流程设计表单没有加载");
    const data = await action(rememberNativePage(pageId, "wf_model"), "", "loadData");
    if (!JSON.stringify(data).includes(code)) throw new Error("平台没有回显指定的流程模型");
    step("workflow-model-loaded", { code, bill });
}

async function loadServiceFlow() {
    const { id, code } = context;
    await navigateNativePage(origin + "/ierp/?formId=isc_service_flow&pkId=" + encodeURIComponent(id));
    await page.waitForFunction(number => document.querySelector("#number input")?.value === number,
        code, { timeout: remaining() });
    const pageId = await page.evaluate(() =>
        document.querySelector('[data-form-id="isc_service_flow"]')?.getAttribute("data-page-id"));
    if (!pageId) throw new Error("DEV 服务流程表单没有加载");
    if (isolated) step("service-flow-form-matched");
    const result = await action(rememberNativePage(pageId, "isc_service_flow"), "", "loadData");
    if (isolated) {
        const numbers = [];
        findObject(result, item => {
            if (item.k === "number" && Object.hasOwn(item, "v")) numbers.push(item.v);
            return false;
        });
        if (numbers.length !== 1 || numbers[0] !== code) throw new Error("服务流程详情未回显唯一目标编码");
        step("service-flow-loaded", { code, numberMatch: true, items: result.length });
    } else step("service-flow-loaded", { code });
}
