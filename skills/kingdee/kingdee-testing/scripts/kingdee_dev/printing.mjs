async function printTemplateRow(code) {
    const list = await openList("bos_manageprinttpl");
    await page.waitForSelector('loc=css:[data-btn-key="tblcopy"]', { state: "visible", timeout: remaining() });
    const treeview = { focus: { id: "root", parentid: "", text: "全部", isParent: true } };
    const search = await action(list, "filtercontainerap", "schemeSearch",
        [[{ FieldName: ["printtplid.number", "printtplid.name"], Value: [code] }], [], "bos_manageprinttpl", []],
        [{ treeview, filtercontainerap: {} }, []]);
    const data = findObject(search, item => Array.isArray(item.rows) && item.dataindex?.printtplid_number != null);
    const matches = data?.rows.filter(row => row[data.dataindex.printtplid_number] === code) || [];
    if (matches.length !== 1) throw new Error("打印模板在原生列表中没有唯一匹配");
    const match = matches[0];
    return { list, treeview, row: match[0], title: match[data.dataindex.printtplid_name] };
}

async function selectPrintTemplate(code, id) {
    const { list, treeview, row, title } = await printTemplateRow(code);
    await action(list, "billlistap", "entryRowClick", [row, "__selectByCheckBox__"], [{
        treeview, billlistap: { fieldKey: "0", row, selRows: [row], selDatas: [[id, code, title]],
            isClientNewRow: false, clientNewRows: "" },
    }, []]);
    return list;
}

async function copyPrintTemplate() {
    const { source, sourceId, code, name } = context;
    const list = await selectPrintTemplate(source, sourceId);
    const copied = await action(list, "toolbarap", "itemClick", ["tblcopy", "donothing_copy"], [{}, []]);
    const id = form(copied, "bos_copyprinttpl");
    await action(id, "", "loadData");
    const header = [{ k: "number", v: code, r: -1 }, { k: "name", v: { zh_CN: name, zh_TW: name }, r: -1 }];
    await action(id, "", "updateValue", [], [{}, header]);
    const saved = await action(id, "btnok", "click", [], [{}, []]);
    const notice = findObject(saved, value => typeof value.content === "string" && value.type === 2);
    if (notice) throw new Error("平台打印模板校验未通过：" + notice.content.slice(0, 130));
    const found = await printTemplateRow(code);
    if (found.title !== name) throw new Error("重新加载的打印模板名称与配置不一致");
    step("print-template-loaded", { code, title: found.title });
}

async function exportPrintTemplate() {
    const list = await selectPrintTemplate(context.code, context.id);
    const result = await action(list, "toolbarap", "itemClick", ["tblexport", "donothing_export"], [{}, []]);
    await downloadFile(result, "zip");
}

async function previewBill() {
    const { form: code, id } = context;
    await navigateNativePage(origin + "/ierp/?formId=" + encodeURIComponent(code) + "&pkId=" + encodeURIComponent(id));
    await page.waitForSelector('loc=css:[data-btn-key="bar_print"]', { state: "visible", timeout: remaining() });
    const target = await page.evaluate(formCode => ({
        id: document.querySelector('[data-form-id="' + formCode + '"]')?.getAttribute("data-page-id"),
        toolbar: document.querySelector('[data-btn-key="bar_print"]')?.parentElement.id,
    }), code);
    if (!target.id || !target.toolbar) throw new Error("单据打印入口没有正常加载");
    rememberNativePage(target.id, code);
    const result = context.printTemplate ? await choosePreviewTemplate(target) :
        await action(target.id, target.toolbar, "itemClick", ["bar_print", "printpreview"], [{}, []]);
    const previewId = form(result, "bos_printpreview");
    const preview = await action(previewId, "", "loadData");
    const frame = findObject(preview, item => item.k === "iframeap" && typeof item.v === "string");
    if (!frame) throw new Error("平台没有生成打印预览地址");
    await downloadFile([{ a: "download", p: [frame.v] }], "pdf");
}

async function choosePreviewTemplate(target) {
    const template = context.printTemplate;
    const opened = await action(target.id, target.toolbar, "itemClick", ["bar_print", "selecttplprint"], [{}, []]);
    const selector = form(opened, "bos_selecttemplate");
    const available = await action(selector, "", "loadData");
    const field = findObject(available, item => item.k === "selecttemplate");
    if (!field || !findObject(field.st, item => Object.values(item).includes(template.id))) {
        throw new Error("当前单据的可用打印模板中没有指定模板");
    }
    const fileType = findObject(available, item => item.k === "filetype");
    const edits = [];
    if (field.v !== template.id) edits.push({ k: "selecttemplate", v: template.id, r: -1 });
    if (fileType?.v && fileType.v !== "pdf") edits.push({ k: "filetype", v: "pdf", r: -1 });
    const selected = edits.length ? await action(selector, "", "updateValue", [], [{}, edits]) : available;
    if (field.v !== template.id && !findObject(selected, item => item.k === "selecttemplate" && item.v === template.id)) {
        throw new Error("平台未回显指定的打印模板");
    }
    step("print-template-selected", { code: template.code, id: template.id });
    return action(selector, "btnconfilm", "click", [], [{}, []]);
}
