function rejectApiApp(apiAppMessage) {
    // Only fixed diagnostics can reach stdout. Browser exceptions can contain the form payload.
    throw Object.assign(new Error(apiAppMessage), { apiAppMessage });
}

// The native OpenAPI list uses the standard flat list even when the menu omits formId.
async function lookupApiApp() {
    const owner = context.entity;
    const list = await openList(owner, "bos_list");
    const response = await action(list, "filtercontainerap", "commonSearch",
        [[{ FieldName: ["number"], Value: [context.code] }], [], owner],
        [{ filtercontainerap: { triggerSearch: true } }, []]);
    const grid = rememberNativeGrid(list, owner, response);
    const index = grid.dataindex;
    const pager = findObject(response, x => x.pagecount != null && x.pageindex != null);
    if (index.number == null || pager?.pagecount > 1) rejectApiApp("第三方应用编码列或搜索范围无法确认");
    const rows = grid.rows.filter(row => row[index.number] === context.code);
    if (rows.length > 1) rejectApiApp("第三方应用编码重复");
    const id = rows.length ? String(rows[0][index.third_app_id]) : null;
    if (id && !/^\d+$/.test(id)) rejectApiApp("第三方应用内码无效");
    step("api-app-lookup", { code: context.code, count: rows.length });
    return { list, id };
}

function apiAppValue(data, key) {
    return findObject(data, x => x.k === key && Object.hasOwn(x, "v"))?.v;
}

function apiAppFlag(data, key) {
    const value = apiAppValue(data, key);
    if ([true, "true", "1", 1].includes(value)) return true;
    if ([false, "false", "0", 0].includes(value)) return false;
    return null;
}

function apiAppSecret() {
    const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$";
    let value;
    do {
        value = Array.from({ length: 32 }, () => chars[crypto.randomInt(chars.length)]).join("");
    } while (!/[A-Z]/.test(value) || !/[a-z]/.test(value) || !/[0-9]/.test(value) || !/[!@#$]/.test(value));
    return value;
}

async function writeApiAppConfig(secret, username) {
    // Reserve the file before Save. A dropped response must never orphan the only copy of a valid key.
    const { dirname } = await import("node:path");
    const target = context.output;
    await fs.mkdir(dirname(target), { recursive: true, mode: 0o700 });
    let file;
    try {
        file = await fs.open(target, "wx", 0o600);
        await file.writeFile(JSON.stringify({ base_url: origin + "/ierp", client_id: context.code,
            client_secret: secret, username, accountId: input.account }, null, 2) + "\n");
        await file.sync();
    } catch (error) {
        if (error.code === "EEXIST") rejectApiApp("私有配置已存在，未覆盖，也未提交新增");
        rejectApiApp("私有配置写入失败，未提交新增");
    } finally {
        await file?.close();
    }
    step("api-app-config-created", { code: context.code });
}

async function apiAppConfigMatches(user) {
    if (!context.output) return null;
    let file;
    try {
        const { constants } = await import("node:fs");
        const current = await fs.lstat(context.output);
        if (!current.isFile()) return false;
        file = await fs.open(context.output, constants.O_RDONLY | (constants.O_NOFOLLOW || 0));
        const info = await file.stat();
        if (!info.isFile() || info.size > 65536 || info.ino !== current.ino || info.dev !== current.dev ||
            (process.platform !== "win32" && (info.mode & 0o077 || info.uid !== process.getuid()))) return false;
        const config = JSON.parse(await file.readFile("utf8"));
        return config?.username === user.username && config.client_id === context.code &&
            config.accountId === input.account && config.base_url === origin + "/ierp" &&
            typeof config.client_secret === "string" && !!config.client_secret.trim();
    } catch {
        return false;
    } finally {
        await file?.close();
    }
}

function checkApiAppResponse(response) {
    if (findObject(response, x => ["showFormValidMsg", "showConfirm", "showTipNotification", "showErrMsg"].includes(x.a))) {
        rejectApiApp("平台要求确认或校验未通过，请按编码核对状态，勿重复保存");
    }
}

async function readApiAppUser() {
    // The enhanced endpoint looks up bos_user.username, which can differ from a phone-based login.
    const id = input.expectedUser || await verifiedBrowserUser(page, origin, input.account, remaining());
    if (!id) rejectApiApp("当前登录用户无法确认");
    await navigateNativePage(origin + "/ierp/?formId=bos_user&pkId=" + encodeURIComponent(id), { timeout: remaining() });
    const selector = '[data-form-id="bos_user"][data-page-id]';
    await page.waitForFunction(selector => {
        const root = document.querySelector(selector);
        return !!root?.querySelector("#number input")?.value && !!root.querySelector("#username input")?.value;
    }, selector, { timeout: remaining() });
    const record = await page.evaluate(selector => {
        const root = document.querySelector(selector);
        return { pageId: root.dataset.pageId, number: root.querySelector("#number input").value,
            username: root.querySelector("#username input").value };
    }, selector);
    const editor = rememberNativePage(record.pageId, "bos_user");
    try {
        const data = await action(editor, "", "loadData");
        if (!record.username.trim() || record.username !== apiAppValue(data, "username") ||
            !record.number.trim() || record.number !== apiAppValue(data, "number")) {
            rejectApiApp("当前平台用户的用户名或工号未通过表单核对");
        }
        step("api-app-username-verified", { source: "bos_user.username" });
        return { id: String(id), username: record.username, number: record.number };
    } finally {
        await closeWebApiEditor(editor);
    }
}

async function apiAppStrategy(editor, data, configure = false) {
    const grid = findObject(data, x => x.dataindex?.strategyname != null && Array.isArray(x.rows));
    const rows = grid?.rows.filter(row => /AccessToken/i.test(JSON.stringify(row))) ?? [];
    if (rows.length !== 1 || grid.rows.length !== 1) rejectApiApp("未找到唯一的 AccessToken 认证策略");
    const row = rows[0][0];
    const selection = { strategy: { fieldKey: "vtmodify", row, selRows: [row], isClientNewRow: false,
        clientNewRows: "", selDatas: [], preSelRow: row } };
    await action(editor, "strategy", "entryRowClick", [row], [selection, []]);
    const dialog = form(await action(editor, "vtmodify", "click", [], [{}, []]), "access_strategy");
    let closed = false;
    try {
        const policy = await action(dialog, "", "loadData");
        const enhanced = apiAppFlag(policy, "isenhancetoken");
        const jwt = apiAppFlag(policy, "jwtasymmetic");
        step("api-app-strategy", { enhanced, jwt });
        if (enhanced !== true || jwt !== false) rejectApiApp("策略必须为增强型 Token 认证并关闭 JWT");
        if (!configure) return;
        const secret = apiAppSecret();
        const confirmed = await action(dialog, "btnok", "click", [], [{}, [{ k: "syspwd", v: secret, r: -1 }]]);
        checkApiAppResponse(confirmed);
        closed = !!findObject(confirmed, x => x.a === "closeWindow" || x.a === "closeBrowserPage");
        if (!closed) {
            rejectApiApp("访问策略尚未确认，未提交新增");
        }
        return secret;
    } finally {
        if (!closed) await closeWebApiEditor(dialog);
    }
}

function apiAppPrincipal(data) {
    const users = apiAppValue(data, "agencyuser");
    const creator = apiAppValue(data, "creator");
    // The first two base-data positions are employee number and display name.
    // Lookup-specific keys in the other positions can differ for the same person.
    if (!Array.isArray(users) || users.length !== 1 || !Array.isArray(users[0]) || !Array.isArray(creator)
        || !creator[0] || !creator[1] || users[0][0] !== creator[0] || users[0][1] !== creator[1]) {
        rejectApiApp("代理用户必须唯一且与创建人一致");
    }
    return users[0];
}

async function verifyApiAppPrincipal(editor, data, user) {
    const principal = apiAppPrincipal(data);
    const picker = nativePicker(await action(editor, "agencyuser", "click", [], [{}, []]),
        ["bos_usertreelistf7"], "bos_user", editor);
    try {
        await action(picker, "", "loadData");
        const search = await action(picker, "filtercontainerap", "commonSearch",
            [[{ FieldName: ["number", "name", "fullpinyin"], Value: [principal[1]] }], [], "entryentity"],
            [{ filtercontainerap: { triggerSearch: true } }, []]);
        const grid = rememberNativeGrid(picker, "bos_user", search);
        const col = grid.dataindex;
        const matches = grid.rows.filter(row => String(row[col.bos_user_id]) === user.id);
        const row = matches[0];
        const matched = matches.length === 1 && user.number === principal[0] &&
            row[col.number] === principal[0] && row[col.name] === principal[1] &&
            row[col.enable] === "1" && row[col.status] === "C";
        step("api-app-principal", { matched });
        if (!matched) rejectApiApp("登录账号、代理用户和创建人未唯一匹配");
        return principal;
    } finally {
        await action(picker, "btncancel", "click", [], [{}, []]);
    }
}

function apiAppStopTime(data) {
    const value = apiAppValue(data, "laststoptime");
    return typeof value === "string" && /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value) ? value : null;
}

function apiAppExpiry(stopTime) {
    if (!stopTime) return "unknown";
    const stop = Date.parse(stopTime.replace(" ", "T") + "+08:00");
    if (!Number.isFinite(stop)) return "unknown";
    return stop > (Number.isFinite(input.serverTime) ? input.serverTime : Date.now()) ? "future" : "expired";
}

async function readApiApp(id, user, principal, requestedStopTime) {
    const { code, entity } = context;
    const editor = await openSavedTemplate(entity, id, code);
    // Closing a browser tab alone can leave the server-side record locked for editing.
    try {
        await checkApiAppEditor(editor, user, principal, requestedStopTime);
    } finally {
        await closeWebApiEditor(editor);
    }
}

async function checkApiAppEditor(editor, user, principal, requestedStopTime) {
    const { code } = context;
    const data = await action(editor, "", "loadData");
    const name = apiAppValue(data, "name");
    const nameMatch = !context.name || (name?.zh_CN ?? name) === context.name;
    const codeMatch = apiAppValue(data, "number") === code;
    const enabled = apiAppFlag(data, "enable");
    const allowAllApi = apiAppFlag(data, "allowallapi");
    const agencyControl = apiAppFlag(data, "isagencyuser");
    const actual = apiAppPrincipal(data);
    const expected = principal || await verifyApiAppPrincipal(editor, data, user);
    const userMatch = actual[0] === expected[0] && actual[1] === expected[1];
    const configMatch = await apiAppConfigMatches(user);
    const stopTime = apiAppStopTime(data);
    const expiryStatus = apiAppExpiry(stopTime);
    const stopTimeMatch = requestedStopTime ? requestedStopTime === stopTime : null;
    const fields = { code, present: true, nameMatch, codeMatch, enabled, allowAllApi, agencyControl, userMatch,
        configMatch, stopTime, stopTimeMatch, expiryStatus };
    if (!nameMatch || !codeMatch || !enabled || allowAllApi !== false || !agencyControl || !userMatch) {
        step("api-app-readback", { ...fields, passed: false });
        rejectApiApp("已有应用的名称、状态、权限或代理用户不匹配，未改写应用");
    }
    await apiAppStrategy(editor, data);
    const expiredOrMissing = context.operation === "ensure" && expiryStatus !== "future";
    const passed = configMatch !== false && stopTimeMatch !== false && !expiredOrMissing;
    step("api-app-readback", { ...fields, attempted: !!principal, enhanced: true, jwt: false, passed });
    if (configMatch === false) rejectApiApp("私有配置不存在、不安全或与当前应用身份不一致，未覆盖");
    if (!passed) rejectApiApp("应用停止时间已过、缺失或与本次设置不符，未自动续期");
}

async function operateApiApp() {
    if (!["dev", "prod"].includes(input.environment) || context.entity !== "third_app" ||
        !["show", "preview", "ensure"].includes(context.operation)) rejectApiApp("第三方应用环境、实体或操作无效");
    const user = await readApiAppUser();
    const { list, id } = await lookupApiApp();
    const { code, entity, operation } = context;
    if (id) return readApiApp(id, user);
    if (operation === "show") {
        step("api-app-readback", { code, passed: false, present: false });
        return;
    }
    const editor = form(await invokeNativeToolbar(list, { owner: entity, view: "list", operation: "new" }), entity);
    let prepared;
    try {
        prepared = await prepareApiApp(editor, user);
    } finally {
        if (!prepared || operation === "preview") await closeWebApiEditor(editor, true);
    }
    if (operation === "preview") {
        step("api-app-readback", { code, passed: true, present: false, preview: true });
        return;
    }
    await saveApiApp(editor, prepared.secret, user, prepared.principal, prepared.stopTime);
}

async function prepareApiApp(editor, user) {
    const { code } = context;
    const data = await action(editor, "", "loadData");
    if (apiAppFlag(data, "allowallapi") !== false || apiAppFlag(data, "enable") !== true) {
        rejectApiApp("新增默认权限或启用状态不符合要求");
    }
    const base = Number.isFinite(input.serverTime) ? input.serverTime : Date.now();
    const stopTime = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai",
        dateStyle: "short", timeStyle: "medium" }).format(base + 86400000);
    const fields = { number: code, name: { zh_CN: context.name || code }, isagencyuser: true, laststoptime: stopTime };
    const changed = await action(editor, "", "updateValue", [],
        [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
    checkApiAppResponse(changed);
    const echoed = apiAppStopTime(changed);
    step("api-app-stop-time", { requested: stopTime, actual: echoed });
    if (echoed !== stopTime) rejectApiApp("新增表单未回显预期停止时间，未提交保存");
    if (apiAppFlag(changed, "isagencyuser") !== true) rejectApiApp("未启用代理用户控制");
    const principal = await verifyApiAppPrincipal(editor, [changed, data], user);
    const secret = await apiAppStrategy(editor, data, true);
    return { secret, principal, stopTime };
}

async function saveApiApp(editor, secret, user, principal, stopTime) {
    try {
        await writeApiAppConfig(secret, user.username);
    } catch (error) {
        await closeWebApiEditor(editor, true);
        throw error;
    }
    let acknowledged = false;
    let closed = false;
    try {
        const saved = await invokeNativeToolbar(editor, { owner: context.entity, view: "form", operation: "save" });
        checkApiAppResponse(saved);
        closed = saved.some(item => ["closeWindow", "closeBrowserPage"].includes(item.a));
        acknowledged = true;
    } catch {
        step("api-app-save-unconfirmed", { code: context.code });
    }
    // Release the just-saved child before reopening this record via the list.
    if (!closed) {
        try {
            await closeWebApiEditor(editor, !acknowledged);
            closed = true;
        } catch {
            step("api-app-close-unconfirmed", { code: context.code });
        }
    }
    // Requery the native list under the same code even when the Save response was lost.
    const { id } = await lookupApiApp();
    if (!id) rejectApiApp("保存后未查到应用，已保留私有配置。请先按编码核实，勿重复保存");
    await readApiApp(id, user, principal, stopTime);
    if (!closed) rejectApiApp("新增表单关闭未确认，请核对该应用的编辑状态，勿重复保存");
    if (!acknowledged) rejectApiApp("已查到同编码应用，但保存响应未确认，请用私有配置验证认证结果");
}
