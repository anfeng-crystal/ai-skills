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
