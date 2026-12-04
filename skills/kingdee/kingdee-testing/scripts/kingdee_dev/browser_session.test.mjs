import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

const source = await readFile(new URL("./browser_session.mjs", import.meta.url), "utf8");
const load = Function("input", source + "\nreturn openAuthenticatedBrowserPage;");
const origin = "https://dev.example.test";
const target = origin + "/ierp/?formId=pc_main_console";

test("a browser with a different authenticated data center is never reseeded", async () => {
    const page = {
        goto: async () => {}, url: async () => target,
        fetch: async () => ({ ok: true, body: { accountId: "102", userId: "signed_user-key" } }),
        cdp: async () => assert.fail("active browser identity must not be overwritten"),
    };
    const open = load({ origin, account: "101", browserSession: { path: "unused" } });
    await assert.rejects(open(page, target, 25), /数据中心与所选配置不符/);
});

test("a sign-in redirect restores only cookies scoped to the target and checks the encoded identity", async () => {
    const directory = await mkdtemp(join(tmpdir(), "kingdee-browser-session-"));
    try {
        const path = join(directory, "session.json");
        await writeFile(path, JSON.stringify([
            { name: "platform", value: "fixture", domain: "dev.example.test", path: "/ierp", secure: true },
            { name: "foreign", value: "fixture", domain: "other.example.test", path: "/ierp", secure: true },
        ]), { mode: 0o600 });
        let restored = false;
        const page = {
            goto: async () => {},
            url: async () => restored ? target : origin + "/ierp/login.html",
            fetch: async () => ({ ok: true, body: { accountId: "101", userId: "signed_user-key" } }),
            cdp: async (method, request) => {
                assert.equal(method, "Network.setCookies");
                assert.equal(request.cookies.length, 1);
                assert.equal(request.cookies[0].name, "platform");
                assert.equal(request.cookies[0].httpOnly, true);
                restored = true;
            },
        };
        const open = load({ origin, account: "101", browserSession: { path, userId: "signed_user-key" } });
        await open(page, target, 25);
        assert.equal(restored, true);
    } finally {
        await rm(directory, { recursive: true, force: true });
    }
});
