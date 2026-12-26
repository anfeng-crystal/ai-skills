async function createTestFixture() {
    const list = await openList(context.form);
    await page.waitForSelector('loc=css:[data-btn-key="tblnew"]', { state: "visible", timeout: remaining() });
    const id = form(await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]), context.form);
    await action(id, "", "loadData");
    const edits = [{ k: context.baseId ? "billno" : "number", v: context.code, r: -1 }];
    if (context.baseId) {
        await action(id, "testbase", "setItemByIdFromClient", [[context.baseId, 0]], [{}, []]);
    } else {
        const name = context.name ?? context.code;
        edits.push({ k: "name", v: { zh_CN: name, zh_TW: name }, r: -1 });
    }
    await action(id, "", "updateValue", [], [{}, edits]);
    if (context.attachment) {
        const dialog = form(await action(id, "entryentity", "attachmentClick",
            [{ c: "attachmentfield", r: 0, l: false }], [{}, []]), "bos_entryattach_upload");
        await action(dialog, "", "loadData");
        const attachment = context.attachment;
        await upload(dialog, "bos_entryattach_upload", "attachmentfield", attachment.path,
            attachment.type, attachment.sha256, undefined, true);
        await action(dialog, "btnok", "click", [], [{}, []]);
    }
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    if (findObject(saved, item => item.a === "showConfirm")) throw new Error("平台对测试单据保存返回了确认请求");
    if (!context.baseId) {
        await action(id, "tbmain", "itemClick", ["bar_submit", "submit"], [{}, []]);
        await action(id, "tbmain", "itemClick", ["bar_audit", "audit"], [{}, []]);
    }
    step("test-fixture-save-requested", { form: context.form, code: context.code });
}

async function createTestPanelFixture() {
    const list = await openList(context.form);
    await page.waitForSelector('loc=css:[data-btn-key="tblnew"]', { state: "visible", timeout: remaining() });
    const id = form(await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]), context.form);
    await action(id, "", "loadData");
    await action(id, "", "updateValue", [], [{}, [{ k: "billno", v: context.code, r: -1 }]]);
    const attachment = context.attachment;
    await upload(id, context.form, "attachmentpanel", attachment.path, attachment.type,
        attachment.sha256, undefined, false, context.app);
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    if (findObject(saved, item => item.a === "showConfirm")) throw new Error("附件测试单据保存返回了确认请求");
    step("test-fixture-panel-save-requested", { form: context.form, code: context.code });
}

async function verifyTestPanelFixture() {
    await navigateNativePage(origin + "/ierp/?formId=" + encodeURIComponent(context.form) + "&pkId=" + encodeURIComponent(context.id));
    const selector = '[data-form-id="' + context.form + '"][data-page-id]';
    await page.waitForSelector("loc=css:" + selector, { state: "visible", timeout: remaining() });
    const id = rememberNativePage(await page.evaluate(value => document.querySelector(value).getAttribute("data-page-id"), selector), context.form);
    const loaded = await action(id, "", "loadData");
    const file = findObject(loaded, item => item.name === context.attachment.name &&
        item.attPkIdStr === context.attachment.id && typeof item.url === "string");
    if (!file) throw new Error("DEV 单据面板未回显指定附件 ID 和原生下载地址");
    await downloadFile([{ a: "download", p: [file.url] }], "attachment");
}
