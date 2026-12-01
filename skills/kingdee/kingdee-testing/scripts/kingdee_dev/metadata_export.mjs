async function exportNativeMetadata(portalId) {
    const list = await openDevPortalPageList(portalId);
    const { app_id, unit_id, form_id, code } = context;
    const opened = await action(list, "bizcustomlistap", "itemClick", [
        { bizappid: app_id, bizunitid: unit_id, bizid: form_id, biznumber: code }, "exportpage",
    ]);
    const dialog = form(opened, "bos_devp_exportsource");
    await action(dialog, "", "loadData");
    const result = await action(dialog, "confirm", "click");
    const downloaded = findObject(result, item => ["download", "openUrl", "openURL"].includes(item.a)
        && typeof item.p?.[0] === "string");
    if (!downloaded) throw new Error("原生元数据导出未返回文件地址");
    await downloadFile([{ a: "download", p: [downloaded.p[0]] }], "metadata-zip");
}
