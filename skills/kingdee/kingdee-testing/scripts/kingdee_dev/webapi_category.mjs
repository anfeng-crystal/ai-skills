async function createWebApiCategory() {
    const entity = context.entity;
    const list = await openList(entity);
    await action(list, "", "loadData");
    const id = form(await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]), entity);
    await action(id, "", "loadData");
    const fields = { number: context.code, name: { zh_CN: context.name }, describe: { zh_CN: context.description } };
    await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
    if (context.parent) {
        const applied = await action(id, "parent", "setItemByIdFromClient", [[context.parent.id, 0]], [{}, []]);
        const parent = findObject(applied, item => item.k === "parent" && Array.isArray(item.v))?.v;
        if (!parent || (!parent.includes(context.parent.code) && !parent.includes(context.parent.id))) {
            throw new Error("DEV 分类编辑器未回显指定上级");
        }
    }
    const saved = await action(id, "buttonap1", "click", [], [{}, []]);
    if (findObject(saved, item => item.a === "showFormValidMsg" || item.a === "showConfirm")) {
        throw new Error("DEV 分类尚未通过原生保存校验");
    }
}

async function assignWebApiCategory() {
    const entity = context.entity ?? "isc_apic_webapi";
    const list = await openList(entity);
    const opened = await action(list, "", "loadData");
    if (!findObject(opened, item => item.dataindex?.[entity + "_id"] != null)) {
        throw new Error("DEV 未回显 API 登记列表");
    }
    const indexes = context.records.map((_, index) => index);
    const selected = { billlistap: { row: indexes.at(-1), fieldKey: "0", selRows: indexes,
        selDatas: context.records.map(record => [record.id, record.code, null, null]),
        isClientNewRow: false, clientNewRows: "" } };
    const reply = await action(list, "toolbarap", "itemClick", ["modify_category", "modify_category"], [selected, []]);
    const picker = form(reply, "bos_templatetreelistf7");
    const { grid, row } = await findWebApiCategory(picker, context.category);
    const choice = { billlistap: { row: row[0], fieldKey: "0", selRows: [row[0]],
        selDatas: [[context.category.id, context.category.code, row[grid.dataindex.name], null]],
        isClientNewRow: false, clientNewRows: "" } };
    await action(picker, "billlistap", "entryRowClick", [row[0]], [choice, []]);
    const result = await action(picker, "btnok", "click", [], [choice, []]);
    if (findObject(result, item => item.a === "showFormValidMsg" || item.a === "showConfirm")) {
        throw new Error("DEV 批量分类尚未通过原生提交校验");
    }
}

async function findWebApiCategory(picker, category) {
    let reply = await action(picker, "", "loadData");
    const pager = findObject(reply, item => Number.isInteger(item.pagecount) && Number.isInteger(item.pageindex));
    const pages = pager?.pagecount || 1;
    for (let index = 1; index <= pages; index += 1) {
        const grid = findObject(reply, item => item.dataindex?.isc_schema_category_id != null && Array.isArray(item.rows));
        if (!grid) break;
        const matches = grid.rows.filter(row => row[grid.dataindex.number] === category.code &&
            String(row[grid.dataindex.isc_schema_category_id]) === category.id);
        if (matches.length === 1) return { grid, row: matches[0] };
        if (matches.length > 1) break;
        if (index < pages) reply = await action(picker, "billlistap", "setPageIndex", [index + 1], [{}, []]);
    }
    throw new Error("DEV 批量分类选择器中没有唯一匹配的目标分类");
}
