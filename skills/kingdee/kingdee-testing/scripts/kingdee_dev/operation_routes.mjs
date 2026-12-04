const nativePageOwners = new Map();
const developerPortalEvents = {
    bos_devportal_bizapplist: ["changeTab_app"],
    bos_devportal_bizpagelist: ["importpage", "exportpage"],
};

async function navigateNativePage(target, options) {
    nativePageOwners.clear();
    return options ? page.goto(target, options) : page.goto(target);
}

function nativeListUrl(entity, formId = input.operationRoutes[entity]?.binding?.form ?? "bos_templatetreelist", parameters = {}) {
    if (![entity, formId].every(code => /^[A-Za-z0-9_]+$/.test(code))) {
        throw new Error("列表表单或业务实体标识无效");
    }
    const query = new URLSearchParams(Object.entries(parameters).map(([key, value]) => [key, String(value)]));
    query.set("formId", formId);
    query.set("billFormId", entity);
    query.set("type", "list");
    return origin + "/ierp/?" + query;
}

async function openList(entityCode, formId = input.operationRoutes[entityCode]?.binding?.form ?? "bos_templatetreelist", parameters) {
    const target = nativeListUrl(entityCode, formId, parameters);
    if (await page.url() !== target) await navigateNativePage(target, { timeout: remaining(30000) });
    const selector = `[data-form-id="${formId}"][data-page-id]`;
    const id = await rememberNativeList(selector, entityCode, formId);
    try {
        rememberNativeGrid(id, entityCode, await action(id, "", "loadData"));
        return id;
    } catch (error) {
        nativePageOwners.delete(id);
        throw error;
    }
}

function rememberNativePage(id, owner, list = false, appHint) {
    if (!id || !owner) throw new Error("DEV 未返回可辨识的表单上下文");
    const app = input.operationRoutes[owner]?.binding?.app ?? appHint ?? "bos";
    if (!/^[A-Za-z0-9_]+$/.test(app)) throw new Error("平台返回无效的应用路由");
    const previous = nativePageOwners.get(id);
    if (previous && (previous.owner !== owner || previous.list !== list || previous.app !== app)) {
        throw new Error(`DEV 页面标识已关联 ${previous.owner}，无法重新关联 ${owner}`);
    }
    nativePageOwners.set(id, { owner, list, app });
    return id;
}

function nativeFormId(result, code) {
    const found = findObject(result, value => value.formId === code && typeof value.pageId === "string");
    if (!found) throw new Error("平台未返回目标表单 " + code);
    return found.pageId;
}

function form(result, code) {
    const id = nativeFormId(result, code);
    const descriptor = findObject(result, value => value.pageId === id && value.formId === code);
    return rememberNativePage(id, code, false, descriptor.appId);
}

function nativePicker(result, allowed, entity, parent) {
    const descriptors = new Map();
    findObject(result, value => {
        if (allowed.includes(value.formId) && typeof value.pageId === "string") descriptors.set(value.pageId, value);
        return false;
    });
    if (descriptors.size !== 1) throw new Error(`平台未返回 ${entity} 的唯一选择器`);
    const [descriptor] = descriptors.values();
    const declared = descriptor.billFormId;
    if (declared && declared !== entity) throw new Error(`选择器实际绑定 ${declared}，预期 ${entity}`);
    return rememberNativePage(descriptor.pageId, entity, true,
        descriptor.appId ?? nativePageOwners.get(parent)?.app);
}

async function rememberNativeList(selector, entity, formId) {
    await page.waitForFunction(({ selector, entity, formId }) => {
        const query = new URLSearchParams(location.search);
        return query.get("billFormId") === entity && (!formId || query.get("formId") === formId) &&
            !!document.querySelector(selector);
    }, { selector, entity, formId }, { timeout: remaining(30000) });
    const route = await page.evaluate(value => ({
        ids: [...new Set([...document.querySelectorAll(value)].map(node => node.getAttribute("data-page-id")))],
        entity: new URLSearchParams(location.search).get("billFormId"),
        form: new URLSearchParams(location.search).get("formId"),
    }), selector);
    if (route.entity !== entity) throw new Error(`DEV 列表应加载 ${entity}，实际加载 ${route.entity || "未知"}`);
    if (formId && route.form !== formId) throw new Error(`DEV 列表未加载配置的表单 ${formId}`);
    if (route.ids.length !== 1) throw new Error(`DEV 列表 ${entity} 未返回唯一的页面标识`);
    return rememberNativePage(route.ids[0], route.entity, true);
}

function rememberNativeGrid(id, entity, loaded) {
    const grid = findObject(loaded, item => item.dataindex?.[entity + "_id"] != null && Array.isArray(item.rows));
    if (!grid) throw new Error(`DEV 列表回显无法确认业务对象 ${entity}`);
    rememberNativePage(id, entity, true, nativePageOwners.get(id)?.app);
    return grid;
}

async function invokeNativeToolbar(pageId, intent, postData = [{}, []], verifyFromRunLog = false, maxWait = 20000) {
    const { owner, view, operation, toolbar, button } = intent;
    const actual = nativePageOwners.get(pageId);
    const actualView = actual ? (actual.list ? "list" : "form") : null;
    if (actual?.owner !== owner || actualView !== view) {
        step("operation-route-rejected", { owner, view, operation, actualOwner: actual?.owner ?? null, actualView });
        throw new Error(`DEV 操作 ${operation} 要求 ${owner}/${view}，实际页面为 ` +
            `${actual?.owner ?? "未知"}/${actualView ?? "未知"}，未提交业务动作`);
    }
    const entry = input.operationRoutes[owner];
    const candidates = [];
    if (entry?.operations[operation] === true) {
        for (const [control, items] of Object.entries(entry[view])) {
            if (toolbar && control !== toolbar) continue;
            for (const [item, bindings] of Object.entries(items)) {
                if ((!button || item === button) && bindings.includes(operation)) candidates.push([control, item]);
            }
        }
    }
    if (candidates.length !== 1) {
        step("operation-route-rejected", { owner, view, operation, toolbar, button, candidates });
        throw new Error(`DEV ${owner}/${view} 的操作 ${operation} 匹配到 ${candidates.length} 个有效按钮，未提交业务动作`);
    }
    const [[control, item]] = candidates;
    return action(pageId, control, "itemClick", [item, operation], postData, verifyFromRunLog, maxWait);
}

function verifyNativeToolbarRoute(pageId, method, control, args) {
    if (method !== "itemClick") return;
    const route = nativePageOwners.get(pageId);
    const item = typeof args[0] === "string" ? args[0] : null;
    const command = typeof args[1] === "string" ? args[1] : null;
    if (!route || command === null) {
        step("operation-route-rejected", { owner: route?.owner ?? null, control, item, operation: command });
        throw new Error("DEV 工具栏请求缺少已识别的页面归属或操作参数，未提交业务动作");
    }
    const { owner, list } = route;
    if (!list && item === null && control === "bizcustomlistap" &&
        Object.hasOwn(developerPortalEvents, owner) && developerPortalEvents[owner].includes(command)) {
        return { owner, operation: command, view: "form", item };
    }
    const registry = input.operationRoutes;
    const operation = command.toLowerCase();
    const view = list ? "list" : "form";
    const entry = Object.hasOwn(registry, owner) ? registry[owner] : null;
    const declared = item === null ? null : entry?.[view]?.[control]?.[item];
    const bindings = Array.isArray(declared) ? declared : [];
    const generatedExport = list && control === "toolbarap" && item === "exportlist_expt" && operation === item;
    const printTemplate = !list && item === "bar_print" && operation === "selecttplprint" &&
        bindings.includes("printpreview") && entry.operations.printpreview === true;
    // The DTS import dialog uses the save callback to open the upload confirmation for its parse button.
    const dtsParse = owner === "isc_dts_imp" && !list && control === "tbmain" && item === "bar_save" &&
        operation === "save" && bindings.includes("parse") && entry.operations.parse === true;
    const registered = operation === "" || entry?.operations[operation] === true;
    if (printTemplate || (registered && (generatedExport || dtsParse || bindings.includes(operation)))) {
        return { owner, operation, view, item };
    }
    const alternatives = operation && !registered ? Object.entries(registry)
        .filter(([other, data]) => other !== owner && data.operations[operation] === true)
        .slice(0, 4).map(([other]) => other) : [];
    step("operation-route-rejected", { owner, view, control, item, operation, registered, bindings, alternatives });
    const location = `DEV ${list ? "列表" : "表单"} ${owner} ${control}/${item ?? "未知按钮"}`;
    const detail = bindings.length ? `按钮登记为 ${bindings.map(key => key || "插件事件").join("、")}` :
        alternatives.length ? `${alternatives.join("、")} 已登记该操作` : "请核对运行期工具栏配置";
    const reason = registered ? "按钮与操作不匹配" : "未注册可用操作";
    throw new Error(`${location} ${reason} ${operation || "插件事件"}。${detail}，未提交业务动作`);
}

function verifyNativeOperationResolution(result, pageId, method, control, args, traceIds) {
    if (method !== "itemClick" && method !== "click") return;
    const containsError = message => typeof message === "string" && message.includes("操作未定义实现类");
    const undefinedOperation = findObject(result, value => [value.msg, value.content, value.title, value.errorTitle].some(containsError)
        || value.a === "showErrMsg" && Array.isArray(value.p) && value.p.some(containsError));
    if (!undefinedOperation) return;
    const route = nativePageOwners.get(pageId);
    const operation = typeof args[1] === "string" && args[1] ? args[1] : control;
    step("operation-resolution-failed", { owner: route?.owner ?? null, control, operation, traceIds });
    throw new Error(`DEV 无法解析 ${route?.owner ?? "未知表单"} 的操作 ${operation}。请按 TraceId ${traceIds.join("、") || "未返回"} 核对容器日志`);
}
