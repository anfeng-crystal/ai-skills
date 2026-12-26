async function editTemplateGrid(id, source, key, fieldKey, editsByField) {
    const grid = findObject(source, item => item.k === key && Array.isArray(item.data?.rows));
    const position = grid?.data.dataindex?.[fieldKey];
    if (position == null) throw new Error("平台未加载模板配置表格 " + key);
    for (const { field, edits } of editsByField) {
        const matches = grid.data.rows.filter(row => row[position] === field);
        if (matches.length !== 1) throw new Error("模板字段在平台响应中没有唯一匹配：" + field);
        const row = matches[0][0];
        const selection = { [key]: {
            row, fieldKey, selRows: [row], selDatas: [], isClientNewRow: false, clientNewRows: "",
        } };
        await action(id, key, "entryRowClick", [row], [selection, []]);
        await action(id, "", "updateValue", [], [{}, Object.entries(edits).map(([k, v]) => ({ k, v, r: row }))]);
    }
}

async function configureTemplateExtras(id) {
    if (context.users?.length) {
        await selectTemplateUsers(id);
    }
    if (context.plugins !== null) {
        await action(id, "", "updateValue", [], [{}, [
            { k: "plugin", v: context.plugins.length ? JSON.stringify(context.plugins) : "", r: -1 },
        ]]);
    }
    if (context.sample) {
        const key = context.kind === "entry" ? "sampletemplateattach" : "attachmentfield";
        const xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        await upload(id, context.form, key, context.sample.path, xlsx, context.sample.sha256, null, true);
    }
}

async function selectTemplateUsers(id) {
    const lookup = form(await action(id, "users", "click", [], [{}, []]), "bos_usertreelistf7");
    await action(lookup, "", "loadData");
    const result = await action(lookup, "filtercontainerap", "commonSearch",
        [[{ FieldName: ["number"], Value: context.users.map(user => user.number) }], [], "bos_user"],
        [{ filtercontainerap: { triggerSearch: true } }, []]);
    const grid = findObject(result, item => Array.isArray(item.rows) && item.dataindex?.bos_user_id != null);
    if (!grid) throw new Error("使用人选择窗口未加载搜索结果");
    const index = grid.dataindex;
    const matches = context.users.map(user => grid.rows.find(row =>
        row[index.number] === user.number && String(row[index.bos_user_id]) === user.id));
    if (matches.some(row => !row)) throw new Error("使用人选择窗口未返回全部指定用户");
    const selected = [];
    for (const row of matches) {
        selected.push(row);
        const controls = userSelection(selected, index);
        await action(lookup, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], [controls, []]);
    }
    const confirmed = await action(lookup, "btnok", "click", [], [userSelection(matches, index), []]);
    const binding = findObject(confirmed, item => item.k === "users" && Array.isArray(item.v));
    if (binding?.v.length !== matches.length) throw new Error("模板没有回显指定的使用人");
}

function userSelection(rows, index) {
    return { billlistap: {
        fieldKey: "0", row: rows.at(-1)[0], selRows: rows.map(row => row[0]),
        selDatas: rows.map(row => [row[index.bos_user_id], row[index.number], row[index.name], row[index.status], null]),
        isClientNewRow: false, clientNewRows: "",
    } };
}
