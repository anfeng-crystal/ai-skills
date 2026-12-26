// The logged-in Web client signs form actions and fetches native downloads.
const { origin, mode, context, path, timeout } = input;
const fs = await import("node:fs/promises");
const crypto = await import("node:crypto");
const flowHomeOperation = mode === "service-flow-operation" && context.operation === "release";
const isolated = input.isolatedBrowser ? await (await import("./isolated_flow_browser.mjs")).openFlowBrowser(origin) : null;
const apiAdmin = mode === "api-app" || mode === "api-catalog";
const sharedSpace = (apiAdmin || mode.startsWith("metadata-")) && input.taskSpaceId;
const task = isolated ? null : sharedSpace ? await useTaskSpace(sharedSpace)
    : await createTaskSpace("苍穹 " + input.environment.toUpperCase() + " CLI " + Date.now());
// 新空间的 p1 可能是受保护的扩展页。共享空间也只操作本次打开的空白页。
let page = isolated?.page;
const deadline = Date.now() + timeout * 1000;
const formEndpoint = "/ierp/form/batchInvokeAction.do";
let authHeaders = {};
const polled = new Set();

function step(name, evidence = {}) {
    console.log("DEVCLI " + JSON.stringify({ step: name, ...evidence }));
}

function remaining(maxWait = 20000) {
    const ms = deadline - Date.now();
    if (ms <= 0) throw new Error("平台操作超时。请先回读目标状态，确认结果后再重试");
    return Math.min(ms, maxWait);
}

function findObject(value, test) {
    if (!value || typeof value !== "object") return null;
    if (test(value)) return value;
    for (const child of Object.values(value)) {
        const found = findObject(child, test);
        if (found) return found;
    }
    return null;
}

function collectTrace(events, endpoint) {
    const traces = new Set();
    for (const event of events) {
        const request = event.params?.request;
        if (event.method !== "Network.requestWillBeSent" || !request?.url.includes(endpoint)) continue;
        for (const [key, value] of Object.entries(request.headers || {})) {
            if (["kd-csrf-token", "userid", "cqappid", "kdcdc"].includes(key.toLowerCase())) authHeaders[key] = value;
            if (key.toLowerCase() === "traceid" && /^[a-f\d]{8,32}$/i.test(value)) traces.add(value);
        }
    }
    return [...traces];
}

async function action(pageId, key, methodName, args = [], postData = [], verifyFromRunLog = false, maxWait = 20000) {
    const operationRoute = verifyNativeToolbarRoute(pageId, methodName, key, args);
    const params = JSON.stringify([{ key, methodName, args, postData }]);
    // Match the native client's form encoding for values containing spaces.
    const app = nativePageOwners.get(pageId)?.app ?? "bos";
    const data = "pageId=" + encodeURIComponent(pageId) + "&appId=" + encodeURIComponent(app) + "&params=" + encodeURIComponent(params);
    let response;
    try {
        response = await page.fetch(formEndpoint, {
            method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8" },
            body: data, timeout: remaining(maxWait),
        });
    } catch (error) {
        const events = await page.events().catch(() => []);
        step("platform-action-response-missing", { method: methodName, control: key,
            traceIds: collectTrace(events, formEndpoint), ...operationRoute });
        throw error;
    }
    const traceIds = collectTrace(await page.events(), formEndpoint);
    const polling = methodName === "getPercent";
    if (!polling || !polled.has(pageId) || !response.ok) {
        step("platform-action", { method: methodName, control: key, traceIds, ...operationRoute,
            ...(input.isolatedBrowser ? { http: response.status } : {}) });
    }
    if (polling) polled.add(pageId);
    if (!response.ok) throw new Error("平台动作返回 HTTP " + response.status);
    if (["api-app", "api-catalog"].includes(input.mode)) input.serverTime = Date.parse(response.headers?.date ?? response.headers?.Date);
    const result = typeof response.body === "string" ? JSON.parse(response.body) : response.body;
    verifyNativeOperationResolution(result, pageId, methodName, key, args, traceIds);
    if (!Array.isArray(result)) {
        if (["api-app", "api-catalog"].includes(input.mode)) throw new Error("第三方应用动作返回异常，请核对会话与上一步操作");
        const replyKeys = result && typeof result === "object" ? Object.keys(result).slice(0, 8) : [];
        const error = result?.errorCode ?? result?.code ?? "";
        const permittedCode = /^[-a-zA-Z0-9_]{1,60}$/.test(String(error)) ? error : "";
        const message = typeof result?.msg === "string"
            ? result.msg.split(/\r?\n/)[0].replace(/https?:\/\/\S+/g, "[地址]").slice(0, 180) : "";
        step("unexpected-platform-response", { method: methodName, control: key, keys: replyKeys, code: permittedCode, message });
        throw new Error("平台拒绝该动作或当前会话失效");
    }
    if (polling && findObject(result, item => item.percent === 100)) {
        step("terminal-progress", { control: key, traceIds });
    }
    const failure = findObject(result, value =>
        value.a === "showErrMsg" || typeof value.content === "string" && value.type === 1 ||
        typeof value.msg === "string" && /导入失败|无权限|构建运行期元数据失败|请先上传/.test(value.msg)
    );
    if (failure && !verifyFromRunLog) throw new Error("平台动作报错，请按上一步 TraceId 查看对应日志");
    if (methodName === "close" && findObject(result, item => ["closeWindow", "closeBrowserPage"].includes(item.a))) {
        nativePageOwners.delete(pageId);
    }
    return result;
}

async function authenticate() {
    const developerPortal = ["metadata-session", "metadata-import", "metadata-export"].includes(mode);
    const apiListOwners = ["isc_apic_script", "isc_apic_mservice", "isc_apic_for_external_api", "isc_apic_by_sf"];
    const customApi = /^(custom|mservice|external|flow)-api-/.test(mode) || mode === "integration-export" && apiListOwners.includes(context.entity);
    const webapi = customApi || mode.startsWith("webapi-") || mode === "integration-export" && context.entity === "isc_apic_webapi";
    const webapiList = customApi || ["webapi-create-native", "webapi-copy"].includes(mode) || mode.startsWith("webapi-history") || mode.startsWith("webapi-category-") || (mode === "integration-export" && webapi);
    const listEntity = customApi ? context.entity : mode.startsWith("webapi-category-") ? "isc_schema_category" : "isc_apic_webapi";
    const start = webapiList ? nativeListUrl(listEntity) : origin + "/ierp/?formId=" + (developerPortal ? "pc_devportal_main" : "pc_main_console");
    const ready = "bos_devportal_bizapplist";
    nativePageOwners.clear();
    await openAuthenticatedBrowserPage(page, start, remaining(30000));
    if (isolated) step("isolated-browser-identity-verified");
    const selector = `[data-form-id="${ready}"][data-page-id]`;
    let portalPageId;
    if (developerPortal) {
        const portalStarted = Date.now();
        const deniedText = "无“业务应用”的“查询”权限";
        await page.waitForFunction(({ selector, deniedText }) =>
            [...document.querySelectorAll(selector)].some(node => node.getClientRects().length) ||
            document.body?.innerText.includes(deniedText), { selector, deniedText }, { timeout: remaining() });
        const portal = await page.evaluate(({ selector, deniedText }) => ({
            ids: [...new Set([...document.querySelectorAll(selector)].filter(node => node.getClientRects().length)
                .map(node => node.getAttribute("data-page-id")))],
            denied: document.body?.innerText.includes(deniedText),
            welcome: [...document.querySelectorAll("#dialogShow a")].some(node =>
                node.getClientRects().length && node.textContent.trim() === "以后再说"),
        }), { selector, deniedText });
        if (portal.denied) throw new Error("当前账号缺少业务应用查询权限");
        if (portal.ids.length !== 1) throw new Error("开发者平台未返回唯一的应用管理页面");
        if (portal.welcome) {
            await page.click('loc=css:#dialogShow a:text-is("以后再说")');
            await page.waitForSelector("loc=css:#dialogShow", { state: "hidden", timeout: remaining(3000) });
        }
        portalPageId = portal.ids[0];
        step("developer-portal-ready", { elapsedMs: Date.now() - portalStarted, welcomeDismissed: portal.welcome });
    }
    await page.cdp("Network.enable", { maxPostDataSize: 12000 });
    await page.events();
    return developerPortal ? rememberNativePage(portalPageId, ready) : null;
}

async function openDevPortalPageList(portalId) {
    const { app_id, app_code, app_name, cloud_id, isv } = context;
    const selected = await action(portalId, "bizcustomlistap", "itemClick", [{
        bizappid: app_id, bizcloudid: cloud_id, bizappname: app_name, bizappnumber: app_code, isv,
    }, "changeTab_app"]);
    const listId = form(selected, "bos_devportal_bizpagelist");
    await action(listId, "", "loadData");
    return listId;
}

async function openPageImport(portalId) {
    const { app_id, unit_id, unit_name } = context;
    const listId = await openDevPortalPageList(portalId);
    const imported = await action(listId, "bizcustomlistap", "itemClick",
        [{ appid: app_id, selectedunitid: unit_id }, "importpage"]);
    const importId = form(imported, "bos_devp_importpage");
    const loaded = await action(importId, "", "loadData");
    if (unit_name && !JSON.stringify(loaded).includes(unit_name)) {
        throw new Error("导入上下文未回显 ZIP 对应功能分组");
    }
    return importId;
}

async function upload(pageId, formId, key, filePath, contentType, expectedSha256, bill,
    attachmentField = false, appId = "bos") {
    const name = filePath.split(/[\\/]/).at(-1);
    const bytes = await fs.readFile(filePath);
    if (expectedSha256 && crypto.createHash("sha256").update(bytes).digest("hex") !== expectedSha256) {
        throw new Error("文件在预检后发生变化");
    }
    const now = Math.floor((await fs.stat(filePath)).mtimeMs);
    const file = bill
        ? { uid: "rc-upload-" + crypto.randomUUID(), name, size: bytes.length, lastModified: now }
        : { uid: crypto.randomBytes(23).toString("hex"), name, size: bytes.length, type: contentType };
    await action(pageId, key, "beforeUpload", [[file]], bill ? [{}, []] : []);
    const endpoint = origin + (bill ? "/ierp/attachment/upload.do?suffix=.xlsx" : "/ierp/attachment/uploadFile.do");
    const fields = bill ? { url: name, appId: bill.app, fId: bill.form, pageId } : {
        urlType: "pc", key: "1_" + key, url: name, appId, fId: formId, pageId,
    };
    const staged = await browserFileUpload(endpoint, fields, name, contentType, bytes);
    if (typeof staged.url !== "string" || !staged.url
        || (!bill && (staged.status !== "success" || Number(staged.size) !== bytes.length))
        || (bill && staged.size != null && Number(staged.size) !== bytes.length)) {
        throw new Error("文件服务未确认完整暂存");
    }
    step("uploaded", { bytes: bytes.length, transport: "HTTP multipart" });
    if (bill) return action(pageId, key, "upload", [[{ ...file, url: staged.url, newFormat: true }]], [{}, []]);
    const record = {
        ...file, status: "success", url: staged.url, lastModified: now, uploadTime: now,
        createdate: now, createtime: now, creator: staged.creator || {},
    };
    if (attachmentField) {
        return action(pageId, "", "updateValue", [], [{}, [{ k: key, v: [record], r: -1 }]]);
    }
    return action(pageId, key, "upload", [[record]]);
}

async function openBillImport() {
    const listId = await openList(context.form);
    const selected = await action(listId, "toolbarap", "itemClick", ["importdata", "importdata"], [{}, []]);
    const wizardId = form(selected, "bos_importstart");
    const loaded = await action(wizardId, "", "loadData");
    if (!JSON.stringify(loaded).includes(context.name)) throw new Error("导入向导回显的业务对象不匹配");
    return wizardId;
}

async function finishBill(progressId) {
    let result = await action(progressId, "", "loadData");
    let previous = -1;
    while (true) {
        const details = JSON.stringify(result);
        if (details.includes("全部数据导入成功")) {
            const count = details.match(/全部数据导入成功，共(?:<[^>]+>|\\n|\s)*(\d+)/)?.[1];
            step("bill-import-completed", { reportedCount: count ? Number(count) : null });
            return;
        }
        if (/部分数据导入成功|全部数据导入失败|导入数据异常|本次没有导入/.test(details)) {
            throw new Error("原生导入报告有失败或跳过，请查看平台导入结果");
        }
        const percent = findObject(result, item => typeof item.percent === "number")?.percent;
        if (percent != null && percent !== previous) {
            step("bill-progress", { percent });
            previous = percent;
        }
        if (percent === 100) {
            step("bill-task-finished", { percent, verification: "business-database" });
            return;
        }
        await new Promise(resolve => setTimeout(resolve, Math.min(remaining(), 850)));
        result = await action(progressId, "progressbarap", "getPercent");
    }
}

async function exportBill() {
    const list = await openList(context.form);
    await page.waitForSelector('loc=css:input[placeholder="搜索编码/名称"]', { state: "visible", timeout: remaining() });
    await action(list, "filtercontainerap", "commonSearch",
        [[{ FieldName: ["number", "name"], Value: [context.number] }], context.filters, context.form],
        [{ filtercontainerap: { triggerSearch: true } }, []]);
    const prompt = await action(list, "toolbarap", "itemClick",
        ["exportlist_expt", "exportlist_expt"], [{}, []]);
    const confirmId = "ExportListConfirmCallBack";
    const confirmation = findObject(prompt, item => item.id === confirmId && typeof item.msg === "string");
    if (!confirmation?.msg.includes("导出1条")) throw new Error("平台确认的导出范围并非一张单据");
    const started = await action(list, "", "afterConfirm", [confirmId, 6, confirmation.callbackValue || ""], [{}, []]);
    const progressId = form(started, "bos_exportdataprogress");
    let response = await action(progressId, "", "loadData");
    while (true) {
        if (findObject(response, item => item.a === "download" && typeof item.p?.[0] === "string")) {
            await downloadFile(response);
            return;
        }
        const done = findObject(response, item => item.a === "closeWindow");
        if (done) {
            step("export-terminal", { actions: response.map(item => item.a).slice(0, 12) });
            throw new Error("导出进度窗口已关闭，但响应中缺少已核实的文件动作");
        }
        await new Promise(resolve => setTimeout(resolve, Math.min(remaining(), 850)));
        response = await action(progressId, "progressbarap", "getPercent");
    }
}

async function openSavedTemplate(templateForm, id, code) {
    await navigateNativePage(origin + "/ierp/?formId=" + encodeURIComponent(templateForm) + "&pkId=" + encodeURIComponent(id));
    const selector = '[data-form-id="' + templateForm + '"][data-page-id]';
    await page.waitForSelector("loc=css:" + selector, { state: "visible", timeout: remaining() });
    await page.waitForFunction(code => document.querySelector("#number input")?.value === code,
        code, { timeout: remaining() });
    return rememberNativePage(await page.evaluate(value => document.querySelector(value).getAttribute("data-page-id"), selector), templateForm);
}

async function templateDownload() {
    const templateId = await openSavedTemplate(context.form, context.id, context.code);
    const result = await action(templateId, "tbmain", "itemClick", ["btndownload_new", ""], [{}, []]);
    await downloadFile(result);
}

async function configureTemplate() {
    const templateForm = context.form;
    let id, selected;
    if (context.id) {
        id = await openSavedTemplate(templateForm, context.id, context.header.number);
        selected = await action(id, "", "loadData");
    } else {
        const list = await openList(templateForm);
        await page.waitForSelector('loc=css:[data-btn-key="tblnew"]', { state: "visible", timeout: remaining() });
        const opened = await action(list, "toolbarap", "itemClick", ["tblnew", "newimporttemplate"], [{}, []]);
        id = form(opened, templateForm);
        await action(id, "", "loadData");
        if (context.kind === "export") {
            await action(id, "", "updateValue", [], [{}, [{ k: "templatetype", v: "EXPT", r: -1 }]]);
        }
        selected = await action(id, "bizobject", "setItemByIdFromClient", [[context.bill, 0]], [{}, []]);
        if (context.kind === "entry") {
            const entries = "," + context.entries.join(",") + ",";
            selected = await action(id, "", "updateValue", [], [{}, [{ k: "mulcombo", v: entries, r: -1 }]]);
        }
    }
    const headerEdits = Object.entries(context.header).map(([k, value]) => ({
        k, v: k === "comment" ? { zh_CN: value, zh_TW: value } : value, r: -1,
    }));
    if (context.fields.length) await editTemplateGrid(id, selected, "treeentryentity", "entitynumber", context.fields);
    if (context.panels.length) await editTemplateGrid(id, selected, "attpanel_treeentry", "att_number", context.panels);
    await action(id, "", "updateValue", [], [{}, headerEdits]);
    await configureTemplateExtras(id);
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    if (findObject(saved, item => item.a === "showConfirm")) throw new Error("模板保存需要平台确认，请回读状态");
    const tips = saved.filter(item => ["showMsg", "showMessage", "showTipNotification"].includes(item.a));
    for (const tip of tips) {
        const message = findObject(tip, item => typeof item.content === "string" || typeof item.msg === "string");
        if (message) step("template-save-message", { message: (message.content || message.msg).slice(0, 180) });
    }
    step("template-save-requested", { kind: context.kind, code: context.header.number });
}

async function importBill() {
    const wizardId = await openBillImport();
    step("bill-import-session", { form: context.form, importMode: context.importMode });
    if (mode === "bill-session") return;
    if (context.importMode !== "new") {
        await action(wizardId, "", "updateValue", [], [{}, [{ k: "importtype", v: context.importMode, r: -1 }]]);
        await action(wizardId, "", "updateValue", [], [{}, [{ k: "keyfields", v: context.keyField, r: -1 }]]);
    }
    await upload(wizardId, "bos_importstart", "btnupload", path,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", input.sha256, context);
    const started = await action(wizardId, "btnok", "click", [], [{}, []]);
    await finishBill(form(started, "bos_importing"));
}

async function finishImport(progressId) {
    await action(progressId, "", "loadData");
    let last = -1;
    while (true) {
        const result = await action(progressId, "progressbarap", "getPercent");
        const progress = findObject(result, item => typeof item.percent === "number")?.percent;
        if (progress !== undefined && progress !== last) {
            step("progress", { percent: progress });
            last = progress;
        }
        if (progress === 100) {
            const report = findObject(result, item => item.formId === "bos_devp_importpagemsg");
            if (!report || typeof report.pageId !== "string") throw new Error("平台完成轮询但未返回导入结果页");
            const summary = await action(form(result, "bos_devp_importpagemsg"), "", "loadData");
            const text = JSON.stringify(summary);
            const success = text.match(/成功[：:]\s*(\d+)\s*个文件/);
            const failed = text.match(/失败[：:]\s*(\d+)\s*个文件/);
            if (!success || Number(success[1]) !== input.expectedFiles || failed && Number(failed[1]) !== 0) {
                throw new Error("平台成功文件数与 ZIP 主文件数不一致，请按 TraceId核对导入结果");
            }
            step("import-completed", { files: Number(success[1]), failed: Number(failed?.[1] || 0) });
            return;
        }
        await new Promise(resolve => setTimeout(resolve, Math.min(remaining(), 700)));
    }
}

try {
    if (!isolated) page = await task.newPage();
    const portalId = flowHomeOperation ? null : await authenticate();
    if (flowHomeOperation) {
        await publishServiceFlowFromHome();
    } else if (mode === "metadata-import" || mode === "metadata-session") {
        const pageId = await openPageImport(portalId);
        step("metadata-session", { app: context.app_code, unit: context.unit_name });
        if (mode === "metadata-import") {
            await upload(pageId, "bos_devp_importpage", "attachmentpanelap", path, "application/zip", input.sha256);
            const result = await action(pageId, "importbizpage", "click");
            await finishImport(form(result, "bos_devp_asynimportpage"));
        }
    } else if (mode === "metadata-export") {
        await exportNativeMetadata(portalId);
    } else if (mode === "bill-import" || mode === "bill-session") {
        await importBill();
    } else if (mode === "bill-export") {
        await exportBill();
    } else if (mode === "bill-preview") {
        await previewBill();
    } else if (mode === "template-download") {
        await templateDownload();
    } else if (mode === "template-load") {
        const id = await openSavedTemplate(context.form, context.id, context.code);
        await action(id, "", "loadData");
        step("template-reloaded", { code: context.code });
    } else if (mode === "template-configure") {
        await configureTemplate();
    } else if (mode === "template-copy-print") {
        await copyPrintTemplate();
    } else if (mode === "template-export-print") {
        await exportPrintTemplate();
    } else if (mode === "api-app") {
        await operateApiApp();
    } else if (mode === "api-catalog") {
        await operateApiCatalog();
    } else if (mode === "form-check") {
        await checkPlatformForm();
    } else if (mode === "integration-menu-check") {
        await checkIntegrationMenu();
    } else if (mode === "integration-tool-convert-code") {
        await convertIntegrationCode();
    } else if (mode === "test-fixture-create-base" || mode === "test-fixture-create-bill") {
        await createTestFixture();
    } else if (mode === "test-fixture-create-panel") {
        await createTestPanelFixture();
    } else if (mode === "test-fixture-verify-panel") {
        await verifyTestPanelFixture();
    } else if (mode === "query-template") {
        await queryTemplate();
    } else if (mode === "junit-run") {
        await runJUnitCase();
    } else if (mode === "junit-register") {
        await registerJUnitCase();
    } else if (mode === "junit-publish") {
        await publishJUnitCase();
    } else if (mode === "schedule-detect") {
        await detectSchedule();
    } else if (mode === "schedule-program") {
        const id = await openSavedTemplate("sch_taskdefine", context.id, context.code);
        await action(id, "", "loadData");
        step("schedule-program-loaded", { code: context.code });
    } else if (mode === "workflow-check") {
        await loadWorkflow();
    } else if (mode === "service-flow-check") {
        await loadServiceFlow();
    } else if (mode === "service-flow-create") {
        await createServiceFlow();
    } else if (mode === "service-flow-copy") {
        await copyServiceFlow();
    } else if (mode === "service-flow-update") {
        await updateServiceFlow();
    } else if (mode === "service-flow-resource-edit") {
        await editServiceFlowResources();
    } else if (mode === "service-flow-link") {
        await linkServiceFlow();
    } else if (mode === "service-flow-operation") {
        await operateServiceFlow();
    } else if (mode === "value-rule-create") {
        await createValueRule();
    } else if (mode === "value-rule-reload-script") {
        await reloadValueRuleScript();
    } else if (mode === "value-rule-test") {
        await testValueRule();
    } else if (mode === "value-rule-cache") {
        await operateValueRuleCache();
    } else if (mode === "value-rule-usages") {
        await readValueRuleUsages();
    } else if (mode === "value-mapping-sync") {
        await syncManualMapping();
    } else if (mode === "value-mapping-add") {
        await addManualMapping();
    } else if (mode === "value-mapping-auto") {
        await runManualAutoMapping();
    } else if (mode === "integration-object-create-entity") {
        await createIntegrationEntity();
    } else if (mode === "integration-object-sync-entity") {
        await syncIntegrationEntity();
    } else if (mode === "data-integration-create") {
        await createDataIntegrationPlan();
    } else if (mode === "data-integration-wizard-check" || mode === "data-integration-wizard-create") {
        await operateDataIntegrationWizard();
    } else if (mode === "data-trigger-create") {
        await createDataIntegrationTrigger();
    } else if (mode === "data-trigger-status") {
        await setDataIntegrationTriggerStatus();
    } else if (mode === "data-trigger-run") {
        await runDataIntegrationTrigger();
    } else if (mode === "data-timestamp-log-delete") {
        await deleteTimestampLog();
    } else if (mode === "integration-export") {
        await exportIntegrationResource();
    } else if (mode === "data-integration-import-parse") {
        await parseWebApiImport("data-integration");
    } else if (mode === "data-integration-import-apply") {
        await applyWebApiImport("data-integration");
    } else if (mode.startsWith("custom-api-")) {
        await operateCustomApiRegistration();
    } else if (/^(mservice|external)-api-/.test(mode)) {
        await (mode.startsWith("mservice-api-") ? operateMserviceApiRegistration() : operateExternalApiRegistration());
    } else if (mode.startsWith("flow-api-")) {
        await operateFlowApi();
    } else if (["webapi-create", "webapi-create-native", "webapi-import-curl", "webapi-import-swagger"].includes(mode)) {
        await createWebApiRegistration();
    } else if (mode === "webapi-update") {
        await updateWebApiRegistration();
    } else if (mode.startsWith("webapi-history") || ["webapi-copy", "webapi-export-zip", "webapi-import-parse", "webapi-import-apply", "webapi-import-ai"].includes(mode)) {
        await operateWebApiTransfer();
    } else if (mode === "webapi-create-link") {
        await createWebApiLink();
    } else if (mode === "webapi-create-source") {
        await createWebApiSource();
    } else if (mode === "webapi-status") {
        await changeWebApiStatus();
    } else if (mode === "webapi-category-create") {
        await createWebApiCategory();
    } else if (mode === "webapi-category-assign") {
        await assignWebApiCategory();
    } else if (mode === "webapi-test") {
        await testWebApiRegistration();
    }
} catch (err) {
    if (err instanceof BrowserSessionRequired) {
        step("platform-session-required");
        process.exitCode = 75;
    } else if (apiAdmin) {
        step(mode + "-failed", { error: err.apiAppMessage || "第三方应用操作未确认，请核对上一步及原编码" });
        process.exitCode = 1;
    } else {
        console.log("DEVCLI " + JSON.stringify({ error: isolated ? "隔离浏览器未确认服务流程详情" : String(err.message).slice(0, 500) }));
        process.exitCode = 1;
    }
} finally {
    if (isolated) {
        await isolated.close();
        if (!process.exitCode) step("isolated-browser-closed");
    }
    else if (sharedSpace) await page?.close();
    else await task.finish({ keep: [] });
}
