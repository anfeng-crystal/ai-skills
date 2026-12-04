const flowListRoot = '[data-form-id="isc_service_flow_tree"]';
const flowReleaseConfirm = 'loc=css:a[title="Enter"]';

async function openServiceFlowHome() {
    await page.goto(origin + "/ierp/?formId=pc_main_console", { timeout: remaining(30000) });
    await verifyNativeAccount();
    const quick = await page.waitForSelector('text="服务流程"', { timeout: remaining(2200) }).then(() => true, () => false);
    if (quick) {
        await page.click('text="服务流程"', { label: "打开服务流程" });
    } else {
        await page.goto(origin + "/ierp/?formId=isc_apphome_grid", { timeout: remaining(15000) });
        await page.waitForSelector('text="集成开发"', { timeout: remaining() });
        await page.click('text="集成开发"', { label: "打开集成开发" });
        const links = 'div[data-page-id$="_serviceflow"]';
        await page.waitForFunction(selector => [...document.querySelectorAll(selector)].filter(item =>
            item.textContent.trim() === "服务流程" && item.getClientRects().length).length === 1, links, { timeout: remaining() });
        const id = await page.evaluate(selector => {
            const exact = [...document.querySelectorAll(selector)].filter(item => item.textContent.trim() === "服务流程" && item.getClientRects().length);
            return exact.length === 1 ? exact[0].getAttribute("data-page-id") : null;
        }, links);
        if (!id || !/^[a-zA-Z0-9_+-]+$/.test(id)) throw new Error("集成开发未回显唯一的服务流程链接");
        await page.click('loc=css:[data-page-id="' + id + '"]', { label: "选择服务流程列表" });
    }
    await page.waitForSelector('loc=css:' + flowListRoot + ' [data-opk="release"]', { timeout: remaining() });
}

async function selectServiceFlowHomeRow() {
    await openServiceFlowHome();
    const root = 'loc=css:' + flowListRoot;
    const search = root + ' input[placeholder="搜索编码/名称"]';
    const match = { root: flowListRoot, value: context.code };
    await page.fill(search, context.code);
    await page.press(search, "Enter");
    await page.waitForFunction(({ root, value }) => [...document.querySelectorAll(root + ' tr[data-role="table-row"]')]
        .filter(row => [...row.cells].some(cell => cell.textContent.trim() === value) && row.querySelector('input[type="checkbox"]')).length === 1,
    match, { timeout: remaining() });
    const index = await page.evaluate(({ root, value }) => [...document.querySelectorAll(root + ' tr[data-role="table-row"]')]
        .find(row => [...row.cells].some(cell => cell.textContent.trim() === value))?.getAttribute("data-row-key"), match);
    if (!/^\d+$/.test(index ?? "")) throw new Error("服务流程列表没有返回可辨识的行");
    await page.click(root + ' tr[data-row-key="' + index + '"] label.kd-checkbox', { label: "选择指定的服务流程" });
}

async function publishServiceFlowFromHome() {
    await selectServiceFlowHomeRow();
    await page.click('loc=css:' + flowListRoot + ' [data-title="发布"][data-opk="release"] .kd-cq-toolbar-group-item',
        { label: "发布指定的服务流程" });
    const confirmation = await page.waitForSelector(flowReleaseConfirm, { timeout: remaining(2500) }).then(() => true, () => false);
    if (confirmation) {
        const snapshot = await page.snapshot();
        if (!/确定.{0,40}发布|发布.{0,40}确定|是否.{0,30}发布/.test(snapshot.split("\n").slice(-55).join(" "))) {
            throw new Error("服务流程发布弹窗未回显预期确认");
        }
        await page.click(flowReleaseConfirm, { label: "确认发布指定流程" });
    }
    step("service-flow-operation-requested", { code: context.code, operation: "release" });
}
