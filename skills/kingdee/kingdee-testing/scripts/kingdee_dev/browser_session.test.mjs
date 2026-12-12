import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

const source = await readFile(new URL("./browser_session.mjs", import.meta.url), "utf8");
const load = Function("input", source + "\nreturn openAuthenticatedBrowserPage;");
const origin = "https://dev.example.test";
const target = origin + "/ierp/?formId=pc_main_console";

function consoleIdentity(accountId, userId) {
    return { ok: true, hasCsrf: true, body: `{"formId":"pc_main_console","pageId":"fixture","accountId":${accountId},"userId":${userId}}` };
}

test("a browser with a different authenticated data center is never reseeded", async () => {
    const page = {
        goto: async () => {}, url: async () => target,
        evaluate: async () => consoleIdentity("102", "3871783510279315224"),
        cdp: async () => assert.fail("active browser identity must not be overwritten"),
    };
    const open = load({ origin, account: "101", browserSession: { path: "unused" } });
    await assert.rejects(open(page, target, 25), /数据中心与所选配置不符/);
});

test("a sign-in redirect restores only scoped cookies and checks the exact console identity", async () => {
    const directory = await mkdtemp(join(tmpdir(), "kingdee-browser-session-"));
    try {
        const path = join(directory, "session.json");
        const userId = "3871783510279315224";
        await writeFile(path, JSON.stringify({ version: 1, scope: "fixture", user_id: userId, cookies: [
            { name: "platform", value: "fixture", domain: "dev.example.test", path: "/ierp", secure: true },
            { name: "foreign", value: "fixture", domain: "other.example.test", path: "/ierp", secure: true },
        ] }), { mode: 0o600 });
        let restored = false;
        const page = {
            goto: async () => {},
            url: async () => restored ? target : origin + "/ierp/login.html",
            evaluate: async () => consoleIdentity("101", userId),
            cdp: async (method, request) => {
                assert.equal(method, "Network.setCookies");
                assert.equal(request.cookies.length, 1);
                assert.equal(request.cookies[0].name, "platform");
                assert.equal(request.cookies[0].httpOnly, true);
                restored = true;
            },
        };
        const open = load({ origin, account: "101", browserSession: { path, userId, scope: "fixture" } });
        await open(page, target, 25);
        assert.equal(restored, true);
    } finally {
        await rm(directory, { recursive: true, force: true });
    }
});

test("a browser console with a different user cannot use the CLI session", async () => {
    const page = {
        goto: async () => {}, url: async () => target,
        evaluate: async () => consoleIdentity("101", "3871783510279315225"),
        cdp: async () => assert.fail("active browser identity must not be overwritten"),
    };
    const open = load({ origin, account: "101", browserSession: { userId: "3871783510279315224" } });
    await assert.rejects(open(page, target, 25), /浏览器会话与已校验的 CLI 用户不一致/);
});

test("an already signed-in browser must match the known account owner even before fallback", async () => {
    const page = {
        goto: async () => {}, url: async () => target,
        evaluate: async () => consoleIdentity("101", "3871783510279315225"),
        cdp: async () => assert.fail("never replace a different active identity"),
    };
    const open = load({ origin, account: "101", expectedUser: "3871783510279315224" });
    await assert.rejects(open(page, target, 25), /浏览器会话与已校验的 CLI 用户不一致/);
});

test("console evidence requires user, form, page and CSRF without falling back to login", async () => {
    const valid = consoleIdentity("101", "3871783510279315224");
    for (const reply of [
        { ...valid, hasCsrf: false },
        { ...valid, body: valid.body.replace("pc_main_console", "different") },
        { ...valid, body: valid.body.replace("fixture", "") },
        { ...valid, body: JSON.stringify({ accountId: "101", userId: "101", language: "zh_CN" }) },
    ]) {
        const page = { goto: async () => {}, url: async () => target, evaluate: async () => reply,
            cdp: async () => assert.fail("no cookie injection on ambiguous evidence") };
        await assert.rejects(load({ origin, account: "101" })(page, target, 25), /未明确回显/);
    }
});

const nativeSource = await readFile(new URL("./native.mjs", import.meta.url), "utf8");
const features = await readFile(new URL("./features.mjs", import.meta.url), "utf8");
const findSource = nativeSource.slice(nativeSource.indexOf("function findObject("), nativeSource.indexOf("function collectTrace("));
const show = Function("isolated", "context", "origin", "page", "navigateNativePage", "rememberNativePage",
    "action", "remaining", "step", findSource + features + "\nreturn loadServiceFlow();");

async function checkFlowResponse(result, isolated = true) {
    const steps = [];
    const page = {
        waitForFunction: async (_, code) => assert.equal(code, "flow-test"),
        evaluate: async () => "form-page",
    };
    // Keep the real response check independent of the page and HTTP transport.
    await show(isolated, { id: "12", code: "flow-test" }, origin, page,
        async url => assert.equal(url, origin + "/ierp/?formId=isc_service_flow&pkId=12"),
        pageId => pageId, async (...args) => {
            assert.deepEqual(args, ["form-page", "", "loadData"]);
            return result;
        }, () => 10, (step, values) => steps.push({ step, ...values }));
    return steps.at(-1);
}

test("isolated show reads the target number from the returned form values", async () => {
    const result = [{ data: [{ k: "number", v: "flow-test" }] }, { event: "loaded" }];
    assert.deepEqual(await checkFlowResponse(result), {
        step: "service-flow-loaded", code: "flow-test", numberMatch: true, items: 2,
    });
});

test("an empty, unrelated or ambiguous result cannot confirm isolated flow details", async () => {
    const value = { k: "number", v: "flow-test" };
    for (const result of [[], [{ title: "flow-test" }], [{ k: "number", v: "other" }], [value, value]]) {
        await assert.rejects(checkFlowResponse(result), /唯一目标编码/);
    }
});

test("the default browser preserves its existing detail event", async () => {
    assert.deepEqual(await checkFlowResponse([{ event: "loaded" }], false), {
        step: "service-flow-loaded", code: "flow-test",
    });
});
