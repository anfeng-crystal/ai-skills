// Use inside a native PC form. The caller verifies business effects after each change.
const option = "li.kd-cq-dropdown-menu-item";
const opened = s => [...document.querySelectorAll(s)].some(n => n.getClientRects().length);
const closed = s => ![...document.querySelectorAll(s)].some(n => n.getClientRects().length);

function inspect({formId, keys, states}) {
    const visible = node => node.getClientRects().length > 0 &&
        !node.closest('[hidden],[aria-hidden="true"],[inert]') &&
        (!node.checkVisibility || node.checkVisibility({visibilityProperty: true, opacityProperty: true}));
    const forms = [...document.querySelectorAll("[data-form-id]")].filter(node =>
        node.dataset.formId === formId && visible(node));
    if (forms.length !== 1) throw new Error("目标表单缺失或存在多个可见实例");
    const form = forms[0];
    const find = (parent, selector) => [...parent.querySelectorAll(selector)].filter(n =>
        n.closest("[data-form-id]") === form && visible(n));
    if (states) {
        if ([...document.querySelectorAll('[role="dialog"],.kd-cq-modal-body,.kd-cq-confirm')].some(visible))
            throw new Error("当前有弹窗，先核对弹窗和目标表单");
        if (form.closest('[aria-busy="true"]') || find(form, '[aria-busy="true"]').length)
            throw new Error("表单仍在加载");
        const issues = [];
        for (const [i, [selector, expected]] of states.entries()) {
            const hits = find(form, selector).filter(node =>
                [...node.getClientRects()].some(rect => rect.width > 0 && rect.height > 0));
            const fail = property => issues.push((i + 1) + ":" + property);
            if (expected.visible === false) {
                if (hits.length) fail("visible");
                continue;
            }
            if (hits.length !== 1) {
                fail(hits.length ? "ambiguous" : "missing");
                continue;
            }
            const node = hits[0];
            const enabled = !node.closest('[disabled],[aria-disabled="true"],:disabled') &&
                getComputedStyle(node).pointerEvents !== "none";
            const input = node.matches("input,textarea");
            if ("enabled" in expected && enabled !== expected.enabled) fail("enabled");
            const editable = enabled && !node.readOnly && !node.closest('[aria-readonly="true"]');
            if ("editable" in expected && (!input || editable !== expected.editable)) fail("editable");
            if ("placeholder" in expected && (!input || node.getAttribute("placeholder") !== expected.placeholder))
                fail("placeholder");
            if ("text" in expected && (input || node.innerText !== expected.text)) fail("text");
        }
        if (issues.length) throw new Error("页面状态不符（检查项序号）" + issues.join(", "));
        return {checked: states.length};
    }
    if (!keys) {
        const fields = new Set();
        for (const input of find(form, "input,textarea,.kd-cq-trigger-icon")) {
            const field = input.parentElement?.closest("[id]");
            if (field && field !== form && !field.closest("tr")) fields.add(field.id);
        }
        return {formId, fields: [...fields].slice(0, 80), truncated: fields.size > 80};
    }
    return Object.fromEntries(keys.map(key => {
        const hits = find(form, '[id="' + key + '"]');
        if (hits.length !== 1) throw new Error("字段未唯一定位 " + key);
        const nodes = find(hits[0], "input,textarea");
        if (nodes.length > 1 || nodes.some(n => n.type === "password")) throw new Error("字段不适合读取 " + key);
        if (nodes.length) return [key, nodes[0].value];
        const selected = find(hits[0], ".kd-cq-combo-selected");
        if (selected.length === 1) return [key, selected[0].innerText.trim()];
        if (!selected.length && find(hits[0], ".kd-cq-select-arrow-icon").length === 1 &&
                find(hits[0], ".placeholder-text-in-light").length === 1) return [key, ""];
        throw new Error("仅支持单个输入框或常规单选下拉 " + key);
    }));
}

export function pcForm(page, formId, timeout = 6000) {
    const valid = key => typeof key === "string" && /^[A-Za-z_][A-Za-z0-9_.-]*$/.test(key);
    if (!valid(formId) || !Number.isFinite(timeout) || timeout <= 0) throw new Error("无效表单或等待时限");
    const form = '[data-form-id="' + formId + '"]';
    const read = keys => {
        if (!Array.isArray(keys) || !keys.length || !keys.every(valid)) throw new Error("请指定字段键数组");
        return page.evaluate(inspect, {formId, keys});
    };
    // Check a single settled frame. Never wait through a wrong state, retry an action or return field contents.
    async function assertState(expected) {
        const types = {visible: "boolean", enabled: "boolean", editable: "boolean", placeholder: "string", text: "string"};
        const states = Object.entries(expected ?? {});
        if (Array.isArray(expected) || states.some(([selector, rule]) =>
            !selector.trim() || !rule || typeof rule !== "object" || Array.isArray(rule) ||
            !Object.keys(rule).length || (rule.visible === false && Object.keys(rule).length !== 1) ||
            Object.entries(rule).some(([key, value]) => !Object.hasOwn(types, key) || typeof value !== types[key])
        ) || !states.some(([, rule]) => rule.visible !== false))
            throw new Error("请给出控件选择器和状态预期，至少一项须可见");
        return page.evaluate(inspect, {formId, states});
    }
    async function click(key, child) {
        await read([key]);
        const selector = form + ' [id="' + key + '"] ' + child;
        const count = await page.evaluate(s => [...document.querySelectorAll(s)]
            .filter(n => n.getClientRects().length && !n.closest('[disabled],[aria-disabled="true"],[inert]')).length, selector);
        if (count !== 1) throw new Error("字段控件不可用或不唯一 " + key);
        await page.click(selector, {label: "操作表单字段 " + key});
    }
    async function options(key, selection) {
        if (await page.evaluate(opened, option)) throw new Error("已有展开的候选列表");
        await click(key, ".kd-cq-trigger-icon");
        await page.waitForFunction(opened, option, {timeout});
        // Scope the locator to the rendered option, including dropdowns mounted outside the form.
        await page.snapshot();
        const {names, locator} = await page.evaluate(({s, selection}) => {
            const items = [...document.querySelectorAll(s)].filter(n => n.getClientRects().length);
            if (!items.length || new Set(items.map(n => n.parentElement)).size !== 1)
                throw new Error("候选列表缺失或不唯一");
            const names = items.map(n => n.innerText.trim());
            if (selection === undefined) return {names};
            const matches = items.filter(n => n.innerText.trim() === selection);
            if (matches.length !== 1 || !selection || typeof selection !== "string" ||
                    matches[0].closest('[aria-disabled="true"],[disabled],.kd-cq-dropdown-menu-item-disabled'))
                throw new Error("选项未精确唯一匹配或不可用，未选择");
            const path = [];
            for (let n = matches[0]; n; n = n.parentElement) {
                if (n.id && document.querySelectorAll("#" + CSS.escape(n.id)).length === 1) {
                    path.unshift("#" + CSS.escape(n.id));
                    break;
                }
                if (!n.parentElement) { path.unshift(":root"); break; }
                path.unshift(n.localName + ":nth-child(" +
                    (Array.prototype.indexOf.call(n.parentElement.children, n) + 1) + ")");
            }
            return {names, locator: path.join(" > ")};
        }, {s: option, selection});
        if (selection === undefined) {
            await page.keyboard.press("Escape");
        } else {
            const same = await page.evaluate(({locator, selection, option}) => {
                const node = document.querySelector(locator);
                return !!node?.getClientRects().length && node.matches(option) &&
                    node.innerText.trim() === selection &&
                    !node.closest('[aria-disabled="true"],[disabled],.kd-cq-dropdown-menu-item-disabled');
            }, {locator, selection, option});
            if (!same) throw new Error("候选项已改变，未选择");
            await page.click(locator, {label: "选择指定的唯一选项"});
        }
        await page.waitForFunction(closed, option, {timeout});
        return names;
    }
    async function type(key, value) {
        if (typeof value !== "string" || !value.length) throw new Error("请输入非空文本");
        await click(key, "input");
        await page.keyboard.press("ControlOrMeta+A");
        await page.keyboard.type(value);
        const entered = (await read([key]))[key];
        if (entered !== value) throw new Error("失焦前输入与目标不符 " + key);
        await page.keyboard.press("Tab");
        return entered;
    }
    // Wait for the platform to apply dependent changes before another click.
    async function choose(key, label, after = {}) {
        if (typeof label !== "string" || !label || !after || typeof after !== "object" ||
                Array.isArray(after) || Object.hasOwn(after, key) ||
                Object.entries(after).some(([k,v]) => !valid(k) || typeof v !== "string"))
            throw new Error("需指定选项和关联字段的预期文本");
        const expected = {...after, [key]: label};
        const keys = Object.keys(expected);
        await read(keys);
        const names = await options(key, label);
        const until = Date.now() + timeout;
        do {
            const values = await read(keys);
            if (keys.every(k => values[k] === expected[k])) return {names, values};
            await new Promise(resolve => setTimeout(resolve, 90));
        } while (Date.now() < until);
        throw new Error("选中后回读不符，停止后续操作 " + keys.join(","));
    }
    // Observe only matching, short messages in this page, including transient validation notices.
    async function probeInput(key, value, expected, hints, windowMs = 1500) {
        if (typeof expected !== "string" || !Array.isArray(hints) || !hints.length ||
                hints.some(s => typeof s !== "string" || !s.trim()) ||
                !Number.isFinite(windowMs) || windowMs <= 0 || windowMs > 30000)
            throw new Error("请给出失焦后的期望字符串、提示关键词数组和观察时限");
        await read([key]);
        const id = "kd-test-" + crypto.randomUUID();
        await page.evaluate(({id, hints, ttl}) => {
            const lines = () => document.body.innerText.split("\n").map(s => s.trim())
                .filter(s => s.length <= 160 && hints.some(hint => s.includes(hint)));
            if (lines().length) throw new Error("操作前已出现相同提示，不能判断提示来源");
            const found = new Set();
            const scan = () => lines().forEach(s => found.add(s));
            const observer = new MutationObserver(scan);
            observer.observe(document.body, {subtree:true, childList:true, characterData:true});
            const stop = () => {
                observer.disconnect();
                clearTimeout(timer);
                delete window[id];
                return [...found];
            };
            const timer = setTimeout(stop, ttl);
            window[id] = stop;
        }, {id, hints, ttl: timeout * 3 + windowMs});
        let notices;
        try {
            await type(key, value);
            await new Promise(resolve => setTimeout(resolve, windowMs));
        } finally {
            notices = await page.evaluate(id => window[id]?.(), id);
        }
        if (!notices) throw new Error("提示监听已失效，需核对当前页面");
        const actual = (await read([key]))[key];
        return {entered: value, actual, matches: actual === expected, notices, windowMs};
    }
    return {
        describe: () => page.evaluate(inspect, {formId}), read, options, type, choose, probeInput, assertState
    };
}

async function removeTemporaryDownload(download) {
    if (typeof download?.delete !== "function") return;
    try { await download.delete(); }
    catch { process.emitWarning("本次浏览器下载临时文件未清理，请检查原任务，不要重导"); }
}

// 原生页面会把 openUrl 交给浏览器下载。直接处理同次表单动作的回执，只取一个原包。
export async function exportApplicationPackage(page, file, timeout = 30000) {
    const {isAbsolute, join} = await import("node:path");
    const {lstat, mkdir, open, copyFile, constants, rm} = await import("node:fs/promises");
    if (typeof file !== "string" || !isAbsolute(file) || !Number.isFinite(timeout) || timeout <= 0)
        throw new Error("请传入新文件的绝对路径和有效时限");

    const formId = "bos_devp_madeapppack_inh1";
    const form = pcForm(page, formId);
    const root = '[data-form-id="' + formId + '"]';
    const finish = root + ' a[data-btn-key="infoconfirm"]';
    const origin = new URL(await page.url()).origin;
    async function review() {
        const info = await form.read(["pkversion", "pacckdescription"]);
        const state = await page.evaluate(selector => {
            const buttons = [...document.querySelectorAll(selector)].filter(n => n.getClientRects().length);
            const button = buttons[0];
            const wizard = button?.closest("[data-form-id]");
            const pageId = wizard?.dataset.pageId;
            const check = wizard?.querySelector('[data-page-id$="_checkiterator"] input[type="checkbox"]');
            if (buttons.length !== 1 || !pageId || button.dataset.pageId !== pageId + "_infoconfirm" ||
                button.closest('[disabled],[aria-disabled="true"],[inert]') || !check)
                throw new Error("请核对唯一可用的应用制作向导及完成按钮");
            return {pageId, checked: check.checked};
        }, finish);
        return {...state, ...info};
    }

    const tmp = file + ".part";
    await mkdir(tmp, {mode: 0o700});
    try {
        if (await lstat(file).catch(e => { if (e.code !== "ENOENT") throw e; }))
            throw new Error("目标已存在，先核验原件");
        // 描述等编辑值随翻步提交，失焦并不提交。让原生页面处理多语言值，再核对回显。
        const before = await review();
        const next = root + ' a[data-btn-key="nextinfo"]';
        await page.click(root + ' a[data-btn-key="beforesource"]', {label: "回读安装包信息"});
        await page.waitForFunction(opened, next, {timeout});
        await page.click(next, {label: "核对待制作安装包"});
        await page.waitForFunction(opened, finish, {timeout});
        const after = await review();
        if (Object.keys(before).some(key => before[key] !== after[key]) || new URL(await page.url()).origin !== origin)
            throw new Error("向导或安装包信息已变化，未提交制作");

        const params = [{key: "infoconfirm", methodName: "click", args: [], postData: [{}, []]}];
        const body = new URLSearchParams({pageId: before.pageId, appId: "bos", params: JSON.stringify(params)});
        const receipt = await page.fetch(origin + "/ierp/form/batchInvokeAction.do", {
            method: "POST", body: body.toString(), timeout, redirect: "error",
            headers: {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
        });
        if (!receipt.ok) throw new Error("制作回执异常，请查原任务，勿重发");
        let result = receipt.body;
        if (typeof result === "string") {
            try {
                result = JSON.parse(result);
            } catch {
                throw new Error("制作回执异常，请查原任务，勿重发");
            }
        }
        const link = applicationPackageLink(result, origin);
        const staged = join(tmp, "source.zip");
        const reply = await page.fetch(link, {saveAs: staged, redirect: "error", timeout});
        if (!reply.ok || reply.url !== link) throw new Error("原包取件异常，请核对原任务，勿重新制作");
        const handle = await open(staged, "r");
        try {
            const {buffer} = await handle.read(Buffer.alloc(4));
            if (buffer.readUInt32BE() !== 0x504b0304) throw new Error("未收到 ZIP，请核对原任务");
            await copyFile(staged, file, constants.COPYFILE_EXCL);
            return {bytes: (await handle.stat()).size};
        } finally {
            await handle.close();
        }
    } finally {
        await rm(tmp, {recursive: true, force: true});
    }
}

function applicationPackageLink(receipt, origin) {
    const links = new Set();
    function collect(value, inAction = false) {
        if (value && typeof value === "object") {
            if (value.a === "showErrMsg" || value.a === "showConfirm")
                throw new Error("制作报错或需要确认，请查原任务，勿重发");
            const download = inAction || ["openUrl", "openURL", "download"].includes(value.a);
            for (const item of Object.values(value)) collect(item, download);
        } else if (inAction && typeof value === "string" && value.includes("download.do")) {
            const url = new URL(value, origin + "/ierp/");
            if (url.origin !== origin || url.pathname !== "/ierp/tempfile/download.do" || url.username || url.password)
                throw new Error("应用包地址不符，请核对原任务");
            links.add(url.href);
        }
    }
    collect(receipt);
    if (links.size !== 1) throw new Error("未取得唯一应用包链接，请查原任务，勿重新制作");
    return [...links][0];
}

// The caller owns the task space and the destination. Never retry an export after a lost response.
export async function exportReport(page, formId, file, timeout = 30000) {
    const {isAbsolute, dirname, join} = await import("node:path");
    const {stat, lstat, mkdtemp, rm, copyFile, constants} = await import("node:fs/promises");
    const discard = file === null;
    if ((!discard && (typeof file !== "string" || !isAbsolute(file))) || !Number.isFinite(timeout) || timeout <= 0) throw new Error("请传入绝对文件名和有效时限");
    if (!discard && await lstat(file).then(() => true, e => { if (e.code !== "ENOENT") throw e; return false; }))
        throw new Error("导出文件已存在");
    await pcForm(page, formId).describe();
    const selector = '[data-form-id="' + formId + '"] [id="exportexcel"]';
    if (!await page.evaluate(s => {
        const hits = [...document.querySelectorAll(s)].filter(n => n.getClientRects().length);
        return hits.length === 1 && !hits[0].closest('[disabled],[aria-disabled="true"],[inert]');
    }, selector)) throw new Error("原生导出按钮缺失、不可用或不唯一");
    const waiting = page.waitForEvent("download", {timeout}).catch(() => null);
    await page.click(selector, {label: "导出当前报表 Excel"});
    const download = await waiting;
    if (!download) throw new Error("未收到下载事件，请查看原页面的弹窗或任务，不要重复触发");
    let tmp;
    try {
        const base = discard ? (await import("node:os")).tmpdir() : dirname(file);
        tmp = await mkdtemp(join(base, ".export-"));
        const name = join(tmp, "download");
        await download.saveAs(name);
        const bytes = (await stat(name)).size;
        if (!bytes || await download.failure()) throw new Error("原生导出文件为空或下载失败");
        if (!discard) await copyFile(name, file, constants.COPYFILE_EXCL);
        return {bytes};
    } finally {
        try {
            if (tmp) await rm(tmp, {recursive: true, force: true});
        } finally {
            await removeTemporaryDownload(download);
        }
    }
}

// A PC report is a virtual grid, not necessarily a single screen of rows.
export async function readReport(page, formId, columns) {
    if (!Array.isArray(columns) || !columns.length || new Set(columns).size !== columns.length ||
            columns.some(k => typeof k !== "string" || !/^[\w.-]+$/.test(k)))
        throw new Error("请指定不重复的数据列键");
    await pcForm(page, formId).describe();
    return page.evaluate(async ({formId, columns}) => {
        const visible = (root, selector) => [...root.querySelectorAll(selector)]
            .filter(n => n.getClientRects().length && !n.closest('[hidden],[aria-hidden="true"],[inert]'));
        function one(root, selector) {
            const nodes = visible(root, selector);
            if (nodes.length !== 1) throw new Error("表单或报表滚动区不唯一 " + selector);
            return nodes[0];
        }
        const form = one(document, '[data-form-id="' + formId + '"]');
        const body = one(form, ".kd-table-body");
        const horizontal = visible(body, ".kd-virtual");
        if (horizontal.length > 1) throw new Error("多个横向滚动区");
        const bar = horizontal[0] || body;
        const count = () => {
            const hits = [...form.innerText.matchAll(/共\s*([\d,]+)\s*条/g)];
            if (hits.length !== 1) throw new Error("总行数不唯一");
            return Number(hits[0][1].replaceAll(",", ""));
        };
        const overview = () => visible(form, ".kd-cq-field").map(n => [n.id, n.innerText.trim()]);
        const total = count(), fields = overview();
        if (!total || total > 500) throw new Error("仅支持非空单页小报表，请核对筛选或分页");
        const keys = new Set(columns), headers = new Set();
        const rows = Array.from({length: total}, () => Object.create(null));
        const offsets = (extent, pageSize) => {
            if (pageSize <= 0 || extent < pageSize) throw new Error("滚动区尚未就绪");
            const last = extent - pageSize;
            const step = Math.max(1, Math.floor(pageSize * 0.8));
            return Array.from({length: Math.ceil(last / step) + 1}, (_, i) => Math.min(i * step, last));
        };
        const xs = offsets(bar.scrollWidth, bar.clientWidth);
        const ys = offsets(body.scrollHeight, body.clientHeight);
        if (xs.length * ys.length > 160) throw new Error("请分段核对长表");
        async function move(x, y) {
            bar.scrollLeft = x;
            body.scrollTop = y;
            for (let i = 0; i < 5; i++) await new Promise(requestAnimationFrame);
        }
        function capture() {
            if (!form.isConnected || !body.isConnected || !bar.isConnected || count() !== total)
                throw new Error("报表已更新，请重新核对");
            for (const th of visible(form, "th")) if (th.innerText.trim()) headers.add(th.innerText.trim());
            for (const tr of visible(body, "tr[data-rowindex]")) {
                const index = Number(tr.dataset.rowindex);
                if (!/^\d+$/.test(tr.dataset.rowindex) || !rows[index]) throw new Error("报表行号越界");
                for (const td of tr.cells) {
                    const key = td.dataset.code;
                    if (!keys.has(key) || !td.getClientRects().length) continue;
                    const value = td.innerText.trim();
                    if (td.colSpan !== 1 || !td.rowSpan || index + td.rowSpan > total)
                        throw new Error("无法确定合并单元格范围 " + key);
                    for (let i = index; i < index + td.rowSpan; i++) {
                        if (Object.hasOwn(rows[i], key) && rows[i][key] !== value)
                            throw new Error("重叠区域值变化 " + i + " " + key);
                        rows[i][key] = value;
                    }
                }
            }
        }
        const left = bar.scrollLeft, top = body.scrollTop;
        try {
            for (const x of xs) for (const y of ys) {
                await move(x, y);
                capture();
            }
        } finally {
            await move(left, top);
        }
        capture();
        if (bar.scrollLeft !== left || body.scrollTop !== top || JSON.stringify(fields) !== JSON.stringify(overview()))
            throw new Error("滚动位置或总览发生变化");
        for (const [i,row] of rows.entries()) for (const key of keys)
            if (!Object.hasOwn(row, key)) throw new Error("采集缺少单元格 " + i + " " + key);
        return {total, rows, headers: [...headers], fields};
    }, {formId, columns});
}

// Use a dedicated OpenAPI page opened through the authorized application menu.
// Never edit the registration, submit the request or return arbitrary form fields.
export async function openApiTest(page, code, timeout = 10000) {
    if (typeof code !== "string" || !/^[\w.-]+(?:\/[\w.-]+)*$/.test(code) ||
            !Number.isFinite(timeout) || timeout <= 0) throw new Error("请提供准确的登记编码和有效时限");
    const list = '[data-form-id="openapi_apilist_tmp"]';
    const search = list + ' input[placeholder="搜索编码/名称/URL"]';
    const detail = '[data-form-id="openapi_customapi"]';
    const test = '[data-form-id="openapi_testapi_l"]';
    const seen = async s => page.evaluate(sel => [...document.querySelectorAll(sel)]
        .some(n => n.getClientRects().length), s);
    async function click(s) {
        await page.waitForSelector(s, {state: "visible", timeout});
        await page.snapshot({scope: "full_page"});
        await page.click(s);
    }
    if (await seen(detail + "," + test)) throw new Error("页面已打开登记或测试，请保留现有操作");
    if (!await seen(search)) {
        const item = '.kd-cq-treemenu-third-level-item span:text-is("API开发")';
        if (!await page.evaluate(() => [...document.querySelectorAll(".kd-cq-treemenu-third-level-item span")]
            .some(n => n.getClientRects().length && n.innerText.trim() === "API开发")))
            await click('text="API管理"');
        await click(item);
    }
    await page.waitForSelector(search, {state: "visible", timeout});
    await page.snapshot();
    if (!await page.evaluate(s => document.querySelector(s)?.value === "", search))
        throw new Error("API 搜索栏不是空白，请核实页面");
    await page.fill(search, code);
    await page.press(search, "Enter");
    const cells = list + ' td[data-code="number"]';
    await page.waitForFunction(({cells, code}) => [...document.querySelectorAll(cells)]
        .some(n => n.getClientRects().length && n.innerText.trim() === code), {cells, code}, {timeout});
    const matched = await page.evaluate(({cells, code}) => [...document.querySelectorAll(cells)]
        .filter(n => n.getClientRects().length && n.innerText.trim() === code).length, {cells,code});
    if (matched !== 1) throw new Error("API 编码不唯一，请按应用核实");
    await click(cells + ' span span:text-is("' + code + '")');
    await click(detail + ' #testapi');
    await page.waitForSelector(test + ' #url_text input', {state: "visible", timeout});
    return page.evaluate(test => {
        const root = document.querySelector(test);
        const url = new URL(root.querySelector('#url_text input').value);
        if (url.origin !== location.origin || url.search || url.hash || url.username || url.password)
            throw new Error("请核实测试目标站点及参数");
        return {path: url.pathname, method: root.innerText.split("\n").find(s => /^(GET|POST)$/.test(s.trim()))?.trim()};
    }, test);
}
