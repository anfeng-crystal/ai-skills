// Use inside a native PC form. The caller verifies business effects after each change.
const option = "li.kd-cq-dropdown-menu-item";
const opened = s => [...document.querySelectorAll(s)].some(n => n.getClientRects().length);
const closed = s => ![...document.querySelectorAll(s)].some(n => n.getClientRects().length);

function inspect({formId, keys}) {
    const visible = node => node.getClientRects().length > 0 &&
        !node.closest('[hidden],[aria-hidden="true"],[inert]') &&
        (!node.checkVisibility || node.checkVisibility({visibilityProperty: true, opacityProperty: true}));
    const forms = [...document.querySelectorAll("[data-form-id]")].filter(node =>
        node.dataset.formId === formId && visible(node));
    if (forms.length !== 1) throw new Error("目标表单缺失或存在多个可见实例");
    const form = forms[0];
    const find = (parent, selector) => [...parent.querySelectorAll(selector)].filter(n =>
        n.closest("[data-form-id]") === form && visible(n));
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
    return {
        describe: () => page.evaluate(inspect, {formId}), read, options,
        async type(key, value) {
            if (typeof value !== "string" || !value.length) throw new Error("请输入非空文本");
            await click(key, "input");
            await page.keyboard.press("ControlOrMeta+A");
            await page.keyboard.type(value);
            const entered = (await read([key]))[key];
            if (entered !== value) throw new Error("失焦前输入与目标不符 " + key);
            await page.keyboard.press("Tab");
            return entered;
        }
    };
}

// The caller owns the task space and the destination. Never retry an export after a lost response.
export async function exportReport(page, formId, file, timeout = 30000) {
    const {isAbsolute, dirname, join} = await import("node:path");
    const {stat, mkdtemp, rm, copyFile, constants} = await import("node:fs/promises");
    if (!isAbsolute(file) || !Number.isFinite(timeout) || timeout <= 0) throw new Error("请传入绝对文件名和有效时限");
    if (await stat(file).then(() => true, e => { if (e.code !== "ENOENT") throw e; return false; }))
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
    const tmp = await mkdtemp(join(dirname(file), ".export-"));
    try {
        const name = join(tmp, "download");
        await download.saveAs(name);
        const bytes = (await stat(name)).size;
        if (!bytes || await download.failure()) throw new Error("原生导出文件为空或下载失败");
        await copyFile(name, file, constants.COPYFILE_EXCL);
        return {bytes};
    } finally {
        await rm(tmp, {recursive: true, force: true});
    }
}
