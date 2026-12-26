import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const routes = readFileSync(new URL("./operation_routes.mjs", import.meta.url), "utf8");
const transport = readFileSync(new URL("./native.mjs", import.meta.url), "utf8")
    .split("async function action(")[1].split("async function authenticate(")[0];
const portalAuthentication = readFileSync(new URL("./native.mjs", import.meta.url), "utf8")
    .split("async function authenticate(")[1].split("async function openDevPortalPageList(")[0];

test("developer portal closes its welcome dialog before routing metadata actions", async () => {
    const calls = [];
    const visible = { getClientRects: () => [1] };
    const scope = {
        mode: "metadata-import", context: {}, origin: "https://dev.example.test",
        isolated: null, nativePageOwners: new Map(), remaining: () => 1000,
        document: {
            body: { innerText: "" },
            querySelectorAll: selector => selector === "#dialogShow a"
                ? [{ ...visible, textContent: "以后再说" }]
                : [{ ...visible, getAttribute: () => "portal-page" }],
        },
        page: {
            waitForFunction: async (fn, args) => assert.ok(fn(args)),
            evaluate: async (fn, args) => fn(args),
            click: async selector => calls.push(selector),
            waitForSelector: async (selector, options) => calls.push([selector, options.state]),
            cdp: async () => calls.push("network"),
            events: async () => [],
        },
        openAuthenticatedBrowserPage: async (_, url) => calls.push(url),
        rememberNativePage: id => id,
        step: (_, event) => assert.equal(event.welcomeDismissed, true),
    };
    const authenticate = runInNewContext("async function authenticate(" + portalAuthentication + "\nauthenticate", scope);
    assert.equal(await authenticate(), "portal-page");
    assert.deepEqual(calls, [
        "https://dev.example.test/ierp/?formId=pc_devportal_main",
        'loc=css:#dialogShow a:text-is("以后再说")', ["loc=css:#dialogShow", "hidden"], "network",
    ]);
});

function setup() {
    const events = [];
    const requests = [];
    const scope = {
        input: { operationRoutes: {
            isc_data_copy: {
                binding: { app: "iscb", form: "isc_integration_schema", entity: "isc_data_copy" },
                operations: { data_copy_guide: true, incomplete_operation: false, save: true },
                form: { tbmain: { bar_save: ["save"] } },
                list: { toolbarap: { data_copy_guide: ["data_copy_guide"], data_copy_guide2: ["data_copy_guide"],
                    broken: ["incomplete_operation"] } },
            },
            isc_integration_schema: { operations: { save: true }, form: { tbmain: { bar_save: ["save"] } }, list: {} },
            ide_unit_test: { operations: {}, form: { toolbarap: { btntestselect: [""] } }, list: {} },
            example_test_bill: {
                operations: { exportlist_expt: true, printpreview: true },
                form: { tbmain: { bar_print: ["printpreview"] } }, list: {},
            },
            isc_dts_imp: {
                operations: { parse: true, save: true }, form: { tbmain: { bar_save: ["parse"] } }, list: {},
            },
        } },
        page: {
            goto: async () => {},
            fetch: async (_, request) => {
                requests.push(request);
                return { ok: true, body: [] };
            },
            events: async () => [],
        },
        origin: "https://dev.example.test",
        URLSearchParams,
        formEndpoint: "/ierp/form/batchInvokeAction.do",
        polled: new Set(),
        collectTrace: () => ["aabbccdd"],
        remaining: value => value,
        step: (name, data) => events.push({ name, ...data }),
        findObject: function find(result, predicate) {
            if (!result || typeof result !== "object") return null;
            return predicate(result) ? result : Object.values(result).map(item => find(item, predicate)).find(Boolean);
        },
    };
    runInNewContext(routes + "\nasync function action(" + transport + `
        rememberNativePage("outer", "isc_integration_schema");
        rememberNativePage("list", "isc_data_copy", true);
        rememberNativePage("form", "isc_data_copy");
        rememberNativePage("junit", "ide_unit_test");
        rememberNativePage("portal", "bos_devportal_bizpagelist");
        rememberNativePage("unlisted", "isc_unknown");
        rememberNativePage("bill", "example_test_bill");
        rememberNativePage("bills", "example_test_bill", true);
        rememberNativePage("dts", "isc_dts_imp");
        this.checkServerError = verifyNativeOperationResolution;
        this.send = (owner, control, item, op) => action(owner, control, "itemClick", [item, op]);
        this.invoke = invokeNativeToolbar;
        this.remember = rememberNativePage;
        this.rememberList = rememberNativeList;
        this.rememberGrid = rememberNativeGrid;
        this.openList = openList;
        this.nativePicker = nativePicker;
        this.load = id => action(id, "", "loadData");
        this.navigate = navigateNativePage;
        this.close = id => action(id, "", "close");
    `, scope);
    return { ...scope, events, requests };
}

test("the correct list button reaches the DEV form transport with its native operation", async () => {
    const { send, requests, events } = setup();
    await send("list", "toolbarap", "data_copy_guide2", "data_copy_guide");
    assert.equal(requests.length, 1);
    const body = new URLSearchParams(requests[0].body);
    assert.equal(body.get("pageId"), "list");
    assert.equal(body.get("appId"), "iscb");
    assert.deepEqual(JSON.parse(body.get("params"))[0].args, ["data_copy_guide2", "data_copy_guide"]);
    assert.equal(events[0].owner, "isc_data_copy");
});

test("an F7 list is loaded through the bound entity's native application", async () => {
    const { nativePicker, load, requests } = setup();
    const descriptor = { formId: "bos_treelistf7", pageId: "choice", billFormId: "isc_data_copy" };
    const allowed = ["bos_treelistf7"];
    assert.throws(() => nativePicker([descriptor], allowed, "different", "outer"), /选择器实际绑定 isc_data_copy/);
    const id = nativePicker([descriptor], allowed, "isc_data_copy", "outer");
    await load(id);
    assert.equal(new URLSearchParams(requests[0].body).get("appId"), "iscb");
});

test("a native tree list opens with its bill entity and checks the server grid before actions", async () => {
    const { openList, page, requests, send } = setup();
    let address;
    page.url = async () => address;
    page.goto = async url => { address = url; };
    page.waitForFunction = async () => {};
    page.evaluate = async () => ({ ids: ["native"], form: "isc_integration_schema", entity: "isc_data_copy" });
    let gridEntity = "isc_data_copy_trigger";
    page.fetch = async (_, request) => {
        requests.push(request);
        return { ok: true, body: [{ a: "u", p: [{ data: { dataindex: { [gridEntity + "_id"]: 0 }, rows: [] } }] }] };
    };
    await assert.rejects(openList("isc_data_copy"), /列表回显无法确认/);
    await assert.rejects(send("native", "toolbarap", "data_copy_guide2", "data_copy_guide"), /缺少已识别的页面归属/);
    assert.equal(requests.length, 1);
    const query = new URL(address).searchParams;
    assert.deepEqual(Object.fromEntries(query), {
        formId: "isc_integration_schema", billFormId: "isc_data_copy", type: "list",
    });
    gridEntity = "isc_data_copy";
    assert.equal(await openList("isc_data_copy"), "native");
    await send("native", "toolbarap", "data_copy_guide2", "data_copy_guide");
    assert.equal(new URLSearchParams(requests.at(-1).body).get("appId"), "iscb");
});

test("a missing response preserves the request trace and never resends the action", async () => {
    const { send, page, events, requests } = setup();
    page.fetch = async (_, request) => {
        requests.push(request);
        throw new Error("response timed out");
    };
    await assert.rejects(send("list", "toolbarap", "data_copy_guide2", "data_copy_guide"), /response timed out/);
    assert.equal(requests.length, 1);
    assert.equal(events.length, 1);
    assert.equal(events[0].name, "platform-action-response-missing");
    assert.equal(events[0].owner, "isc_data_copy");
    assert.equal(events[0].traceIds[0], "aabbccdd");
});

test("the caller's intended form must match even when both forms have the same save operation", async () => {
    const { invoke, requests, events } = setup();
    const save = { owner: "isc_data_copy", view: "form", operation: "save" };
    await assert.rejects(invoke("outer", save), /要求 isc_data_copy\/form.*实际页面为 isc_integration_schema\/form/);
    await assert.rejects(invoke("list", save), /实际页面为 isc_data_copy\/list/);
    assert.equal(requests.length, 0);
    assert.equal(events[0].actualOwner, "isc_integration_schema");
    await invoke("form", save);
    assert.equal(requests.length, 1);
    const body = new URLSearchParams(requests[0].body);
    assert.deepEqual(JSON.parse(body.get("params"))[0].args, ["bar_save", "save"]);
});

test("an operation with two buttons requires the intended button before sending anything", async () => {
    const { invoke, requests } = setup();
    const guide = { owner: "isc_data_copy", view: "list", operation: "data_copy_guide" };
    await assert.rejects(invoke("list", guide), /匹配到 2 个有效按钮/);
    await assert.rejects(invoke("list", { ...guide, button: "tblnew" }), /匹配到 0 个有效按钮/);
    assert.equal(requests.length, 0);
    await invoke("list", { ...guide, button: "data_copy_guide2" });
    const body = new URLSearchParams(requests[0].body);
    assert.deepEqual(JSON.parse(body.get("params"))[0].args, ["data_copy_guide2", "data_copy_guide"]);
});

test("a page id cannot gain a second owner or change between form and list", () => {
    const { remember } = setup();
    assert.equal(remember("list", "isc_data_copy", true), "list");
    assert.throws(() => remember("list", "isc_integration_schema", true), /无法重新关联/);
    assert.throws(() => remember("list", "isc_data_copy"), /无法重新关联/);
});

test("a list requires the expected entity and a unique page id", async () => {
    const { page, rememberList } = setup();
    page.waitForFunction = async () => {};
    page.evaluate = async () => ({ ids: ["one", "two"], entity: "isc_data_copy" });
    await assert.rejects(rememberList("selector", "isc_data_copy"), /未返回唯一的页面标识/);
    page.evaluate = async () => ({ ids: ["one"], entity: "isc_integration_schema" });
    await assert.rejects(rememberList("selector", "isc_data_copy"), /实际加载 isc_integration_schema/);
});

test("top-level navigation invalidates page ids from the previous document", async () => {
    const { invoke, navigate, requests } = setup();
    await navigate("/new-document");
    await assert.rejects(invoke("form", { owner: "isc_data_copy", view: "form", operation: "save" }), /实际页面为 未知/);
    assert.equal(requests.length, 0);
});

test("a native close confirmation invalidates the closed page", async () => {
    const { close, send, page, requests } = setup();
    const previousFetch = page.fetch;
    page.fetch = async (...args) => ({ ...await previousFetch(...args), body: [{ a: "closeWindow" }] });
    await close("form");
    await assert.rejects(send("form", "tbmain", "bar_save", "save"), /缺少已识别的页面归属/);
    assert.equal(requests.length, 1);
});

test("a generic list needs the entity id column before its toolbar is enabled", async () => {
    const { rememberGrid, invoke, requests } = setup();
    const guide = { owner: "isc_data_copy", view: "list", operation: "data_copy_guide", button: "data_copy_guide2" };
    const listed = entity => [{ k: "billlistap", data: { dataindex: { [entity + "_id"]: 0 }, rows: [] } }];
    assert.throws(() => rememberGrid("sublist", "isc_data_copy", listed("isc_data_copy_trigger")), /列表回显无法确认/);
    await assert.rejects(invoke("sublist", guide), /实际页面为 未知/);
    assert.equal(requests.length, 0);
    rememberGrid("sublist", "isc_data_copy", listed("isc_data_copy"));
    await invoke("sublist", guide);
    assert.equal(requests.length, 1);
});

test("a wrong page, view, toolbar or button sends no action", async () => {
    const { send, events, requests } = setup();
    const invalid = [
        ["outer", "toolbarap", "data_copy_guide2", "data_copy_guide", /未注册可用操作/],
        ["form", "toolbarap", "data_copy_guide2", "data_copy_guide", /按钮与操作不匹配/],
        ["list", "tbmain", "data_copy_guide2", "data_copy_guide", /按钮与操作不匹配/],
        ["list", "toolbarap", "data_copy_guide2", "save", /按钮登记为 data_copy_guide/],
        ["list", "toolbarap", "broken", "incomplete_operation", /未注册可用操作/],
        ["missing", "toolbarap", "data_copy_guide2", "data_copy_guide", /缺少已识别的页面归属/],
        ["unlisted", "toolbarap", "data_copy_guide2", "data_copy_guide", /未注册可用操作/],
    ];
    for (const [page, toolbar, item, op, message] of invalid) {
        await assert.rejects(send(page, toolbar, item, op), message);
    }
    assert.equal(requests.length, 0);
    assert.equal(events.length, invalid.length);
    assert.ok(events.every(event => event.name === "operation-route-rejected"));
    assert.equal(events[0].alternatives[0], "isc_data_copy");
});

test("known plugin events work only with their own page and control", async () => {
    const { send, requests } = setup();
    await send("junit", "toolbarap", "btntestselect", "");
    await send("portal", "bizcustomlistap", {}, "exportpage");
    await assert.rejects(send("list", "bizcustomlistap", {}, "exportpage"), /未注册可用操作/);
    await assert.rejects(send("junit", "tbmain", "btntestselect", ""), /按钮与操作不匹配/);
    assert.equal(requests.length, 2);
});

test("platform-generated actions retain their original toolbar and view constraints", async () => {
    const { send, requests } = setup();
    await send("bill", "tbmain", "bar_print", "selecttplprint");
    await send("bills", "toolbarap", "exportlist_expt", "exportlist_expt");
    await send("dts", "tbmain", "bar_save", "save");
    await assert.rejects(send("bills", "toolbarap", "bar_print", "selecttplprint"), /未注册可用操作/);
    await assert.rejects(send("bill", "tbmain", "exportlist_expt", "exportlist_expt"), /按钮与操作不匹配/);
    assert.equal(requests.length, 3);
});

test("a platform operation-resolution error retains the page and TraceId", () => {
    const { checkServerError, events } = setup();
    assert.throws(() => checkServerError({ msg: "data_copy_guide 操作未定义实现类" },
        "outer", "itemClick", "toolbarap", ["data_copy_guide2", "data_copy_guide"], ["aabbccdd"]),
    /isc_integration_schema.*TraceId aabbccdd/);
    assert.equal(events[0].owner, "isc_integration_schema");
    assert.equal(events[0].traceIds[0], "aabbccdd");
    assert.throws(() => checkServerError([{ a: "showErrMsg", p: [{ errorTitle: "操作未定义实现类" }] }],
        "form", "click", "test", [], ["aabbccdd"]), /isc_data_copy.*TraceId aabbccdd/);
});

test("a DTS export must contain only the selected primary resource plus references", () => {
    const source = readFileSync(new URL("./dataintegration.mjs", import.meta.url), "utf8");
    const verify = runInNewContext(source + "\nvalidIntegrationDts;");
    const main = { $entityname: "isc_data_copy", number: "example", $isref: false };
    const other = { ...main, number: "other" };
    const valid = (...rows) => verify(Buffer.from(rows.map(row => "(" + JSON.stringify(row) + ")").join("\n")),
                                     main.$entityname, main.number);
    assert.equal(valid(main, { ...other, $isref: true }), true);
    assert.equal(valid(main, other), false);
    assert.equal(valid(main, { ...other, $isref: "false" }), false);
    assert.equal(valid({ ...main, $isref: true }), false);
    assert.equal(valid({ ...main, $entityname: "isc_service_flow" }), false);
});
