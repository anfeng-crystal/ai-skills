async function createIntegrationEntity() {
    const list = await openList("isc_metadata_schema");
    await action(list, "", "loadData");
    const id = form(await action(list, "toolbarap", "itemClick", ["tblnew", "new"], [{}, []]), "isc_metadata_schema");
    const loaded = await action(id, "", "loadData");
    if (findObject(loaded, item => item.k === "type")?.v !== "ENTITY") {
        throw new Error("集成对象未进入新增实体状态");
    }
    const bound = await action(id, "group", "setItemByIdFromClient", [[context.system.id, 0]], [{}, []]);
    const selected = findObject(bound, item => item.k === "group");
    const shown = selected?.v;
    if (!shown || (String(shown[0]) !== context.system.id && shown[0] !== context.system.code)) {
        throw new Error("集成对象未回显指定 DEV 系统连接");
    }
    const fields = { number: context.entity, full_name: context.entity, name: { zh_CN: context.name } };
    await action(id, "", "updateValue", [], [{}, Object.entries(fields).map(([k, v]) => ({ k, v, r: -1 }))]);
    const saved = await action(id, "tbmain", "itemClick", ["bar_save", "save"], [{}, []]);
    if (findObject(saved, item => item.a === "showFormValidMsg")) throw new Error("集成对象保存未通过原生校验");
    step("integration-entity-save-sent", { entity: context.entity });
}

async function bindIntegrationObject(id, field, object) {
    const result = await action(id, field, "setItemByIdFromClient", [[object.id, 0]], [{}, []]);
    const item = findObject(result, value => value.k === field && Array.isArray(value.v));
    if (String(item?.v[0]) !== object.id && item?.v[0] !== object.code) {
        throw new Error("DEV 未回显指定集成对象：" + field);
    }
}

async function syncIntegrationEntity() {
    const id = await openSavedTemplate("isc_metadata_schema", context.id, context.code);
    const result = await action(id, "tbmain", "itemClick", ["sync_meta_schema", "syncmetaschema"], [{}, []]);
    const prompt = findObject(result, item => item.id === "syncmetaschema"
        && typeof item.msg === "string" && item.msg.includes("是否继续同步"));
    if (!prompt) throw new Error("集成对象未返回原生同步确认");
    await action(id, "", "afterConfirm", [prompt.id, 6, prompt.callbackValue || ""], [{}, []]);
    step("integration-entity-sync-sent", { entity: context.entity });
}
