// Run by kingdee-menu.py inside the authenticated ego-browser session.
const { mode, plan, menu, base } = input;
const { app, form, target } = plan;
const timeout = 9000;
const css = (selector) => "loc=css:" + selector;
const literal = (value) => JSON.stringify(value);
const exact = (name) => "text=" + literal(name);
const modal = ".kd-cq-modal-body";
const editor = modal + ":has(#menuname)";
const picker = modal + ':has([title="通用表单选择"])';

async function openEntry(page, formId) {
    await openAuthenticatedBrowserPage(page, base + "?formId=" + encodeURIComponent(formId), timeout);
}

async function refreshCache(page) {
    await openEntry(page, "pc_devportal_main");
    const selector = '[data-form-id="bos_devportal_bizapplist"][data-page-id]';
    await page.waitForSelector(css(selector), { state: "visible", timeout });
    const pageId = await page.evaluate(selector => document.querySelector(selector)?.getAttribute("data-page-id"), selector);
    if (!pageId) throw new Error("未取得开发平台应用管理会话");

    const endpoint = new URL("form/batchInvokeAction.do", base).pathname;
    const confirmId = "cleanappcache";
    async function invoke(key, methodName, args, postData) {
        const body = new URLSearchParams({ pageId, appId: input.portalApp, params: JSON.stringify([{ key, methodName, args, postData }]) });
        const response = await page.fetch(endpoint, {
            method: "POST",
            headers: { "content-type": "application/x-www-form-urlencoded; charset=UTF-8", "x-requested-with": "XMLHttpRequest" },
            body: body.toString(), timeout,
        });
        if (!response.ok) throw new Error("开发平台缓存刷新请求失败，HTTP " + response.status);
        const actions = typeof response.body === "string" ? JSON.parse(response.body) : response.body;
        if (!Array.isArray(actions)) throw new Error("开发平台未返回缓存刷新动作结果");
        return actions;
    }

    // Mirror the native platform action. MessageBoxResult.Yes is 6 in Cosmic 7.0.
    const prompt = await invoke("bizcustomlistap", "itemClick", [{}, confirmId], []);
    if (prompt.length !== 1 || prompt[0].a !== "showConfirm" || prompt[0].p?.[0]?.id !== confirmId) {
        throw new Error("开发平台未返回清理应用元数据缓存确认");
    }
    const result = await invoke("", "afterConfirm", [confirmId, 6, ""], [{}, []]);
    if (result.length) throw new Error("开发平台返回了非预期的缓存刷新结果");
    console.log("开发平台已处理应用元数据及用户菜单缓存刷新请求");
}

async function clickVisible(page, locator, label) {
    await page.waitForSelector(locator, { state: "visible", timeout });
    return page.click(locator, { label });
}

async function clickNamed(page, selector, text, label) {
    // The DOM waiter accepts CSS, while the click locator also supports exact text.
    await page.waitForFunction(({ selector, text }) => [...document.querySelectorAll(selector)]
        .some(node => node.getClientRects().length && node.textContent.trim() === text), { selector, text }, { timeout });
    return page.click(css(selector + ":text-is(" + literal(text) + ")"), { label });
}

async function treeNode(page, tree, pathNames) {
    return page.evaluate(({ tree, pathNames }) => {
        const names = [];
        const matches = [];
        for (const node of document.querySelectorAll(tree + " li.kd-cq-tree-treenode")) {
            if (!node.getClientRects().length) continue;
            const depth = node.querySelectorAll(":scope > .kd-cq-tree-treenode-empty-placeholder").length;
            const label = node.querySelector("a");
            if (!label) continue;
            names.length = depth;
            names.push(label.textContent.trim());
            if (names.length !== pathNames.length || !names.every((name, i) => name === pathNames[i])) continue;
            matches.push({
                id: label.closest(".kd-cq-tree-treenode-content")?.id,
                collapsed: node.classList.contains("kd-cq-tree-treenode-collapse"),
            });
        }
        return matches.length === 1 ? matches[0] : null;
    }, { tree, pathNames });
}

async function selectMenuParent(page) {
    const tree = "#menuoperateflexpanel + div";
    const names = [app.name, ...target.parent_path];
    for (let depth = 1; depth <= names.length; depth++) {
        const branch = names.slice(0, depth);
        const node = await treeNode(page, tree, branch);
        if (!node?.id) throw new Error("开发平台菜单树无法唯一定位 " + branch.join(" → "));
        const content = '[id=' + literal(node.id) + ']';
        if (depth < names.length && node.collapsed) {
            await clickVisible(page, css('li:has(> ' + content + ') > .kd-cq-tree-treenode-arrow'), "展开菜单父分组");
        }
        if (depth === names.length) {
            await clickVisible(page, css(content + " a"), "选择菜单挂载位置");
        }
    }
}

async function prepareMenu(page) {
    await openEntry(page, "pc_devportal_main");
    const appCard = '.devportal_card:has([title=' + literal(app.code) + '])';
    const cloudOption = 'span[title=' + literal(app.cloud_name) + ']';
    await page.waitForSelector(css('label[title="业务云"]'), { state: "visible", timeout });
    const guide = '#dialogShow [data-form-id="bos_devp_useguide"]';
    const state = await page.evaluate(({ name, cloudOption, appCard, guide }) => {
        const visible = selector => [...document.querySelectorAll(selector)].some(node => node.getClientRects().length);
        return {
            ready: visible(appCard),
            current: [...document.querySelectorAll("label[title]")].some(node => node.title === name && node.getClientRects().length),
            dropdown: visible(cloudOption),
            welcome: visible(guide),
        };
    }, { name: app.cloud_name, cloudOption, appCard, guide });
    if (state.welcome) {
        await clickVisible(page, css(guide + ' a[data-btn-key="cancel"]'), "关闭开发平台欢迎引导");
        await page.waitForSelector(css(guide), { state: "hidden", timeout });
    }
    if ((!state.ready && !state.current) || state.dropdown) {
        if (!state.dropdown) await clickVisible(page, css('[data-page-id$="_changeBizCloud"]'), "打开业务云选择");
        await clickVisible(page, css(cloudOption), "选择挂载应用业务云");
    }
    await clickVisible(page, css(appCard + ' [title="菜单管理"]'), "打开目标应用菜单管理");
    await page.waitForFunction(name => [...document.querySelectorAll("#menuoperateflexpanel + div a")]
        .some(node => node.getClientRects().length && node.textContent.trim() === name), app.name, { timeout });
    await selectMenuParent(page);
    await clickVisible(page, css("#btnnewson"), "新增指定位置的子级菜单");
    await page.waitForSelector(css(editor + " #menuname input"), { state: "visible", timeout });
    await clickVisible(page, css(editor + " #formname .kdfont-zidingyi"), "打开页面选择列表");
    const search = css(picker + ' input[placeholder="搜索编码/名称"]');
    await page.waitForSelector(search, { state: "visible", timeout });
    const ownerVisible = () => page.evaluate(({ picker, name }) =>
        [...document.querySelectorAll(picker + " a")].some(a => a.textContent.trim() === name && a.getClientRects().length),
        { picker, name: form.app_name });
    if (!await ownerVisible()) {
        const cloud = await treeNode(page, picker, [form.cloud_name]);
        if (cloud?.id && cloud.collapsed) {
            await clickVisible(page, css('li:has(> [id=' + literal(cloud.id) + ']) > .kd-cq-tree-treenode-arrow'), "展开表单所属业务云");
        }
    }
    const ownerSelected = () => page.evaluate(({ picker, name }) =>
        [...document.querySelectorAll(picker + " .kd-cq-tree-treenode-selected a")]
            .some(a => a.textContent.trim() === name), { picker, name: form.app_name });
    if (await ownerVisible() && !await ownerSelected()) {
        const firstCode = await page.evaluate(scope =>
            document.querySelector(scope + " tr[data-row-key] td [title]")?.title, picker);
        await clickNamed(page, picker + " a", form.app_name, "限定表单所属应用");
        await page.waitForFunction(({ picker, firstCode }) => {
            const row = document.querySelector(picker + " tr[data-row-key] td [title]");
            return row && row.title !== firstCode;
        }, { picker, firstCode }, { timeout });
    }
    await page.waitForSelector(search, { state: "visible", timeout });
    await page.fill(search, form.code);
    await page.press(search, "Enter");
    const formRow = picker + " tr:has(td span[title=" + literal(form.code) + "])";
    await clickVisible(page, css(formRow + " label.kd-radio"), "选中精确编码所在行");
    await page.waitForFunction(selector => document.querySelector(selector)?.checked === true,
        formRow + " input[type=radio]", { timeout });
    await clickVisible(page, css(picker + ' [data-btn-key="btnok"]'), "确认表单绑定");
    await page.waitForFunction(name => document.querySelector("#formname input")?.value.trim() === name,
        form.name, { timeout });
    await page.fill(css(editor + " #menuname input"), target.name);
    await page.fill(css(editor + " #menuseq input"), String(target.seq));
    if (form.page_mode) {
        await clickVisible(page, css(editor + ' [data-tab-key="advinfo"]'), "核对菜单打开页面类型");
        const control = editor + " #parametertype .kd-cq-select";
        await page.waitForSelector(css(control), { state: "visible", timeout });
        const actual = await page.evaluate(selector => document.querySelector(selector)?.title, control);
        if (actual !== form.page_mode) {
            await clickVisible(page, css(control + " .kd-cq-combo-selected"), "打开页面类型下拉框");
            await clickVisible(page, css('.kd-cq-dropdown-menu-item [title=' + literal(form.page_mode) + ']'), "选择目标页面类型");
        }
        await page.waitForFunction(({ control, type }) => document.querySelector(control)?.title === type,
            { control, type: form.page_mode }, { timeout });
    }
}

async function openMenu(page) {
    const { id, path } = menu;
    await openEntry(page, "pc_main_console");
    await clickNamed(page, ".kd-cq-homepage-tab-item .kd-cq-homepage-tab-item-text", "应用", "切换到首页应用目录");
    const appCard = '.kd-cq-application-center div[draggable="false"] > div > div:first-child';
    const popup = page.waitForEvent("popup", { timeout: 3500 }).catch(() => null);
    const receipt = await clickNamed(page, appCard, app.name, "打开目标应用卡片");
    const opened = await popup;
    if (receipt?.popups?.length > 1) throw new Error("打开应用时出现多个浏览器标签页");
    const popupLabel = receipt?.popups?.[0]?.label;
    const destination = opened ?? (popupLabel ? task.page(popupLabel) : page);
    const nav = '#navigationbar[data-page-id^=' + literal(app.code + "root") + ']';
    await destination.waitForSelector(css(nav), { state: "visible", timeout });
    if (!await verifiedBrowserUser(destination, new URL(base).origin, input.account, timeout)) {
        throw new Error("应用标签页未继承已验证的苍穹会话");
    }
    for (const [index, name] of path.entries()) {
        const scope = index === 0 ? nav + ' .kd-cq-treemenu-first-level' : '.kd-cq-treemenu-popper';
        await clickNamed(destination, scope + " span", name, index + 1 === path.length ? "打开定位到的测试页面" : "展开定位到的父菜单");
    }
    await destination.waitForFunction(prefix => [...document.querySelectorAll("[data-page-id]")]
        .some(node => node.dataset.pageId.startsWith(prefix) && node.getClientRects().length), id + "root", { timeout });
    return destination;
}

const task = input.taskSpaceId ? await useTaskSpace(input.taskSpaceId) : await createTaskSpace("苍穹 " + input.environment.toUpperCase() + " 菜单 " + form.code + " " + Date.now());
let page;
async function complete(keep) {
    if (!input.taskSpaceId) return task.finish({ keep: keep ? [keep.label] : [] });
    // Never release the caller's space or close another operation's page.
    if (page && keep?.label !== page.label) await page.close();
    if (keep) console.log("已保留页面 " + keep.label);
}
try {
    // 扩展可接管新标签页 p1，直接使用由浏览器创建的空白页。
    page = await task.newPage();
    if (mode === "refresh") {
        await refreshCache(page);
        await complete();
    } else if (mode === "open") {
        const destination = await openMenu(page);
        await complete(destination);
    } else {
        await prepareMenu(page);
        if (mode === "preview") {
            console.log("已填写待保存菜单 " + target.path.join(" → "));
            await complete(page);
        } else {
            await clickVisible(page, css(editor + ' [data-btn-key="confirm"]'), "保存测试菜单挂载");
            await page.waitForSelector(css(editor + ' [data-btn-key="confirm"]'), { state: "hidden", timeout });
            await complete();
        }
    }
} catch (error) {
    if (error instanceof BrowserSessionRequired) {
        console.log("KINGDEE_PLATFORM_SESSION_REQUIRED");
        process.exitCode = 75;
        await complete().catch(() => {});
    } else {
        console.error(error.message);
        if (page) console.error("浏览器停在当前步骤，可检查当前菜单任务空间。");
        else await complete().catch(() => {});
        process.exitCode = 1;
    }
}
