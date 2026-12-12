import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

const source = await readFile(new URL("./api_catalog.mjs", import.meta.url), "utf8");
const api = { id: "71", code: "queryOpenApi", name: "API directory", route: "/v2/sample/open/openapi_scriptapi/queryOpenApi" };

function harness(hooks = {}) {
    const scope = {
        context: { code: "Demo", api }, input: { sha256: "digest" }, path: "catalog.dts",
        rejectApiApp: message => { throw new Error(message); },
        apiAppValue: (data, field) => data[field], apiAppFlag: (data, field) => data[field],
        findObject: (data, check) => [data, ...(data.actions || [])].find(check),
        openList: async () => "list", invokeNativeToolbar: async () => ({}), form: (_, name) => name,
        checkApiAppResponse: () => {}, ...hooks,
    };
    return new Function(...Object.keys(scope), source + "\nreturn { catalogEntry, importApiCatalog, pickCatalogApi };")(...Object.values(scope));
}

test("grant must uniquely identify the API and row even when the saved form reports an explicit null ID", () => {
    const { catalogEntry } = harness();
    const data = { number: "Demo", allowallapi: false, isagencyuser: true, enable: true,
        dataindex: { rk: 0, id: 1, apiservice: 2 }, rows: [[0, null, [api.code], api.route]] };
    assert.deepEqual(catalogEntry(data, true), { row: 0, id: null });
    for (const change of [{ allowallapi: true }, { rows: [...data.rows, ...data.rows] },
        { dataindex: { rk: 0, apiservice: 2 } }, { dataindex: { id: 1, apiservice: 2 } },
        { rows: [[0, undefined, [api.code], api.route]] }, { rows: [[0, "9", [api.code], "/other"]] }]) {
        assert.throws(() => catalogEntry({ ...data, ...change }, true));
    }
});

test("picker requires the full route before saving", async () => {
    const { pickCatalogApi } = harness({
        nativePicker: () => "picker",
        rememberNativeGrid: () => ({ dataindex: { number: 1, name: 2, openapi_apilist_id: 3 },
            rows: [[0, api.code, api.name, api.id]] }),
        action: async (_, button) => button === "btnok" ?
            { apiservice: [api.code], actions: [{ a: "closeWindow" }, { v: "/other" }] } : {},
    });
    await assert.rejects(pickCatalogApi("editor", {}), /完整路径/);
});

test("import checks the upload hash, submits ignore twice and requires exactly one successful insertion", async () => {
    const added = "成功API：1个，失败API：0个，忽略API：0个";
    const skipped = "成功API：0个，失败API：0个，忽略API：1个";
    for (const receipt of [added, skipped, [added, skipped], "", "成功API：0个，失败API：1个，忽略API：0个"]) {
        const choices = [], events = [];
        const { importApiCatalog } = harness({
            upload: async (...args) => assert.equal(args.at(-1), "digest"),
            step: (_, data) => events.push(data),
            action: async (_, button, operation, args, selected) => {
                if (button === "btnok" || operation === "updateValue") choices.push(selected[1][0].v);
                if (operation === "clientCallBack") return receipt;
                if (operation === "getPercent") return { percent: 100, actions: [{ a: "addClientCallBack", p: ["TASKCOMPLETE"] }] };
                return { importmodel: operation === "updateValue" ? "ignore" : "override" };
            },
        });
        if (receipt === added) await importApiCatalog();
        else await assert.rejects(importApiCatalog());
        assert.deepEqual(choices, ["ignore", "ignore"]);
        assert.equal(events.some(e => e.passed), receipt === added);
    }
});
