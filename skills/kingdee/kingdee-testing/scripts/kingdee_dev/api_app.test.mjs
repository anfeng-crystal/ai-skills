import assert from "node:assert/strict";
import * as fs from "node:fs/promises";
import * as crypto from "node:crypto";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { tmpdir } from "node:os";
import { test } from "node:test";

const source = await fs.readFile(join(dirname(fileURLToPath(import.meta.url)), "api_app.mjs"), "utf8");
const native = await fs.readFile(new URL("./native.mjs", import.meta.url), "utf8");
const web = await fs.readFile(new URL("./webapi.mjs", import.meta.url), "utf8");
const closeEditor = web.slice(web.indexOf("async function closeWebApiEditor("), web.indexOf("async function saveWebApiRegistration("));
const findObject = native.slice(native.indexOf("function findObject("), native.indexOf("function collectTrace("));

function workflow(context, hooks = {}) {
    const events = [];
    const state = {
        input: { environment: "dev", account: "101", expectedUser: "333", serverTime: Date.parse("2030-01-01T01:10:00Z") },
        context: { entity: "third_app", code: "Demo", name: "Test", operation: "ensure", ...context },
        fs, crypto, origin: "https://test.invalid", step: (name, data) => events.push({ name, ...data }),
        navigateNativePage: async url => assert.equal(url, "https://test.invalid/ierp/?formId=bos_user&pkId=333"),
        remaining: () => 1000,
        page: { waitForFunction: async () => {}, evaluate: async () =>
            ({ pageId: "actor", number: "EMP01", username: "api-user" }) },
        rememberNativePage: (id, entity) => {
            assert.equal(entity, "bos_user");
            return id;
        },
        ...hooks,
    };
    const action = state.action;
    state.action = async (id, ...args) => {
        if (id !== "actor") return action(id, ...args);
        if (args[1] === "close") return [{ a: "closeBrowserPage" }];
        assert.deepEqual(args, ["", "loadData"]);
        return [{ k: "username", v: "api-user" }, { k: "number", v: "EMP01" }];
    };
    const load = new Function(...Object.keys(state), findObject + closeEditor + source +
        "\nreturn { operateApiApp, writeApiAppConfig, lookupApiApp, apiAppStrategy, readApiApp, saveApiApp, apiAppSecret, apiAppConfigMatches };");
    return { ...load(...Object.values(state)), events, state };
}

test("the credential file is exclusive, private, complete and never logged", async t => {
    const temp = await fs.mkdtemp(join(tmpdir(), "kingdee-app-test-"));
    t.after(() => fs.rm(temp, { recursive: true, force: true }));
    const output = join(temp, "private", "config.json");
    const { writeApiAppConfig, events } = workflow({ output });
    const secret = crypto.randomBytes(24).toString("hex");
    await writeApiAppConfig(secret, "demo-user");
    if (process.platform !== "win32") assert.equal((await fs.stat(output)).mode & 0o777, 0o600);
    assert.deepEqual(JSON.parse(await fs.readFile(output, "utf8")), {
        base_url: "https://test.invalid/ierp", client_id: "Demo", client_secret: secret,
        username: "demo-user", accountId: "101",
    });
    await assert.rejects(writeApiAppConfig("never-used", "another"), /未覆盖/);
    assert.equal(JSON.parse(await fs.readFile(output, "utf8")).client_secret, secret);
    assert.ok(!JSON.stringify(events).includes(secret));
    assert.ok(!JSON.stringify(events).includes("demo-user"));
});

function listHooks(rows, extra = {}) {
    return {
        openList: async (owner, form) => {
            assert.equal(owner, "third_app");
            assert.equal(form, "bos_list");
            return "list";
        },
        action: async (id, key, method, args) => {
            assert.deepEqual([id, key, method], ["list", "filtercontainerap", "commonSearch"]);
            assert.deepEqual(args[0], [{ FieldName: ["number"], Value: ["Demo"] }]);
            return [{ pageindex: 1, pagecount: 1 }];
        },
        rememberNativeGrid: () => ({ dataindex: { number: 0, third_app_id: 1 }, rows }),
        ...extra,
    };
}

test("a read-only lookup never opens an editor for fuzzy results and rejects duplicates", async () => {
    const { operateApiApp, events } = workflow({ operation: "show" }, listHooks([["Demo2", "1"]]));
    await operateApiApp();
    assert.equal(events.at(-1).passed, false);
    assert.equal(events.at(-1).present, false);
    const duplicate = workflow({}, listHooks([["Demo", "1"], ["Demo", "2"]]));
    await assert.rejects(duplicate.operateApiApp(), /编码重复/);
});

test("a different environment, entity or action cannot reach any form action", async () => {
    for (const run of [workflow({}, { input: { environment: "unknown" } }),
        workflow({ entity: "not_the_app" }), workflow({ operation: "delete" })]) {
        await assert.rejects(run.operateApiApp(), /环境、实体或操作无效/);
        assert.deepEqual(run.events, []);
    }
});

function sampleForm(overrides = {}) {
    const values = {
        number: "Demo", name: { zh_CN: "Test" }, enable: true, isagencyuser: true, allowallapi: false,
        creator: ["EMP01", "Alice", "creator-ref"], agencyuser: [["EMP01", "Alice", "agent-ref"]],
        laststoptime: "2030-01-02 09:10:00", ...overrides,
    };
    return [...Object.entries(values).map(([k, v]) => ({ k, v })),
        { dataindex: { strategyname: 1 }, rows: [[0, "AccessToken认证"]] }];
}

function sampleHooks(formData, { jwt = false, enhanced = true } = {}) {
    const lookup = listHooks([["Demo", "123"]]);
    const calls = [];
    const hooks = {
        ...lookup,
        openSavedTemplate: async (...args) => {
            assert.deepEqual(args, ["third_app", "123", "Demo"]);
            return "editor";
        },
        form: (_, key) => {
            assert.equal(key, "access_strategy");
            return "strategy";
        },
        nativePicker: () => "users",
        rememberNativeGrid: (owner, name) => {
            if (name === "third_app") return lookup.rememberNativeGrid();
            assert.equal(name, "bos_user");
            return { dataindex: { bos_user_id: 0, number: 1, name: 2, phone: 3, enable: 4, status: 5 },
                rows: [["333", "EMP01", "Alice", "user-login", "1", "C"]] };
        },
        action: async (id, key, method, args) => {
            calls.push([id, key, method]);
            if (method === "close") return [{ a: id === "editor" ? "closeBrowserPage" : "closeWindow" }];
            if (id === "list") return lookup.action(id, key, method, args);
            if (id === "editor" && method === "loadData") return formData;
            if (id === "strategy" && method === "loadData") {
                return [{ k: "isenhancetoken", v: enhanced }, { k: "jwtasymmetic", v: jwt }];
            }
            return [];
        },
    };
    return { hooks, calls };
}

test("an existing matching application is read back without an update, save, expiry extension or key write", async () => {
    const { calls, hooks } = sampleHooks(sampleForm());
    const { operateApiApp, events } = workflow({}, hooks);
    await operateApiApp();
    const last = events.at(-1);
    assert.equal(last.passed, true);
    assert.equal(last.attempted, false);
    assert.equal(last.stopTime, "2030-01-02 09:10:00");
    assert.equal(last.enhanced, true);
    assert.equal(last.jwt, false);
    assert.equal(last.allowAllApi, false);
    assert.equal(calls.some(([, key, method]) => method === "updateValue" || method === "itemClick" || key === "btnok"), false);
});

test("same code with conflicting privileges, name, token policy or users cannot reach Save", async () => {
    for (const [values, policy] of [
        [{ name: { zh_CN: "other" } }], [{ enable: false }], [{ allowallapi: true }], [{ isagencyuser: false }],
        [{ agencyuser: [["other", "Alice", "333"]] }], [{ agencyuser: [["EMP01", "Alice"], ["EMP02", "Bob"]] }],
        [{}, { jwt: true }], [{}, { enhanced: false }],
    ]) {
        const { hooks, calls } = sampleHooks(sampleForm(values), policy);
        const { operateApiApp } = workflow({}, hooks);
        await assert.rejects(operateApiApp(), /不匹配|代理用户|策略必须/);
        assert.equal(calls.some(([, key, method]) => method === "updateValue" || method === "itemClick" || key === "btnok"), false);
    }
});

test("an unknown Save outcome gets exactly one readback and no replay", async t => {
    const temp = await fs.mkdtemp(join(tmpdir(), "kingdee-app-timeout-"));
    t.after(() => fs.rm(temp, { recursive: true, force: true }));
    const output = join(temp, "config.json");
    let saves = 0;
    const { hooks } = sampleHooks(sampleForm());
    const { saveApiApp, events } = workflow({ output }, {
        ...hooks,
        invokeNativeToolbar: async (editor, intent) => {
            assert.equal(editor, "editor");
            assert.equal(intent.operation, "save");
            saves++;
            assert.ok((await fs.stat(output)).size > 0);
            throw new Error("transport dropped");
        },
    });
    await assert.rejects(saveApiApp("editor", "fixture", { username: "demo-user" }, ["EMP01", "Alice"]), /响应未确认/);
    assert.equal(saves, 1);
    assert.equal(events.filter(x => x.name === "api-app-lookup").length, 1);
    assert.equal(events.filter(x => x.name === "api-app-readback").length, 1);
    assert.equal(JSON.parse(await fs.readFile(output, "utf8")).client_secret, "fixture");
});

test("an occupied destination prevents any Save, including a symlink to an absent file", async t => {
    const temp = await fs.mkdtemp(join(tmpdir(), "kingdee-app-link-"));
    t.after(() => fs.rm(temp, { recursive: true, force: true }));
    const output = join(temp, "config.json");
    if (process.platform !== "win32") await fs.symlink(join(temp, "dangling.json"), output);
    else await fs.writeFile(output, "existing");
    let writes = 0;
    const { saveApiApp } = workflow({ output }, {
        action: async (id, key, method) => {
            assert.deepEqual([id, key, method], ["editor", "", "close"]);
            return [{ a: "closeWindow" }];
        },
        invokeNativeToolbar: async () => { writes++; },
    });
    await assert.rejects(saveApiApp("editor", "fixture", { username: "demo-user" }), /未覆盖/);
    assert.equal(writes, 0);
});

test("generated keys satisfy the native 16–50 character policy and are unique", () => {
    const { apiAppSecret } = workflow({});
    const generated = new Set();
    for (let i = 0; i < 32; i++) {
        const secret = apiAppSecret();
        assert.ok(secret.length >= 16 && secret.length <= 50);
        assert.ok(/[A-Z]/.test(secret) && /[a-z]/.test(secret) && /[0-9]/.test(secret) && /[^A-Za-z0-9]/.test(secret));
        generated.add(secret);
    }
    assert.equal(generated.size, 32);
});

test("the portal login is never substituted for the distinct bos_user.username", async t => {
    const temp = await fs.mkdtemp(join(tmpdir(), "kingdee-app-identity-"));
    t.after(() => fs.rm(temp, { recursive: true, force: true }));
    const output = join(temp, "config.json");
    const { hooks } = sampleHooks(sampleForm());
    const { operateApiApp, writeApiAppConfig, events } = workflow({ output }, hooks);
    await writeApiAppConfig("fixture", "user-login");
    const before = await fs.readFile(output);
    await assert.rejects(operateApiApp(), /私有配置/);
    assert.equal(events.at(-1).configMatch, false);
    assert.deepEqual(await fs.readFile(output), before);
    assert.ok(!JSON.stringify(events).includes("api-user"));
    assert.ok(!JSON.stringify(events).includes("user-login"));
    await fs.unlink(output);
    await writeApiAppConfig("fixture", "api-user");
    await operateApiApp();
    assert.equal(events.at(-1).configMatch, true);
});

test("the selected site and data center must both match the existing private configuration", async t => {
    const temp = await fs.mkdtemp(join(tmpdir(), "kingdee-app-target-"));
    t.after(() => fs.rm(temp, { recursive: true, force: true }));
    const output = join(temp, "profile.json");
    const origin = "https://second.invalid";
    const { hooks, calls } = sampleHooks(sampleForm());
    const { operateApiApp, events } = workflow({ operation: "show", output }, {
        ...hooks, origin,
        input: { environment: "prod", account: "202", expectedUser: "333" },
        navigateNativePage: async url => assert.equal(url, origin + "/ierp/?formId=bos_user&pkId=333"),
    });
    const good = { base_url: origin + "/ierp", accountId: "202", client_id: "Demo",
        username: "api-user", client_secret: "private-test" };
    for (const change of [{ accountId: "101" }, { base_url: "https://first.invalid/ierp" }, { client_id: "Other" }]) {
        const original = JSON.stringify({ ...good, ...change });
        await fs.writeFile(output, original, { mode: 0o600 });
        await assert.rejects(operateApiApp(), /私有配置/);
        assert.equal(events.at(-1).configMatch, false);
        assert.equal(await fs.readFile(output, "utf8"), original);
    }
    await fs.writeFile(output, JSON.stringify(good), { mode: 0o600 });
    await operateApiApp();
    assert.equal(events.at(-1).configMatch, true);
    assert.equal(events.at(-1).passed, true);
    assert.ok(!JSON.stringify(events).includes(good.client_secret));
    assert.ok(!calls.some(([, , method]) => ["updateValue", "itemClick"].includes(method)));
});

test("a mismatched profile field fails before accessing the application list", async () => {
    const { operateApiApp } = workflow({}, { page: { waitForFunction: async () => {}, evaluate: async () =>
        ({ pageId: "actor", number: "EMP01", username: "user-login" }) } });
    await assert.rejects(operateApiApp(), /用户名或工号/);
});

async function checkNewApplication(t, environment, operation) {
    const temp = await fs.mkdtemp(join(tmpdir(), "kingdee-app-create-"));
    t.after(() => fs.rm(temp, { recursive: true, force: true }));
    const output = join(temp, "config.json");
    const { hooks } = sampleHooks(sampleForm());
    let saved = false;
    let submitted;
    const calls = [];
    const { operateApiApp, events } = workflow({ output, operation }, {
        ...hooks,
        input: { environment, expectedUser: "333", account: "101", serverTime: Date.parse("2030-01-01T01:10:00Z") },
        rememberNativeGrid: (id, owner, data) => {
            if (owner === "third_app" && !saved) return { dataindex: { number: 0, third_app_id: 1 }, rows: [] };
            return hooks.rememberNativeGrid(id, owner, data);
        },
        form: (value, owner) => owner === "third_app" ? "editor" : hooks.form(value, owner),
        invokeNativeToolbar: async (id, intent) => {
            calls.push(intent.operation);
            if (intent.operation === "save") {
                const config = JSON.parse(await fs.readFile(output, "utf8"));
                assert.equal(config.username, "api-user");
                assert.equal(config.client_secret, submitted);
                saved = true;
            }
            return [];
        },
        action: async (id, key, method, args, postData) => {
            if (id === "editor" && method === "updateValue") {
                assert.deepEqual(Object.fromEntries(postData[1].map(({ k, v }) => [k, v])), {
                    number: "Demo", name: { zh_CN: "Test" }, isagencyuser: true, laststoptime: "2030-01-02 09:10:00",
                });
                return [{ k: "isagencyuser", v: true }, { k: "laststoptime", v: "2030-01-02 09:10:00" }];
            }
            if (id === "strategy" && key === "btnok") {
                assert.equal(postData[1][0].k, "syspwd");
                submitted = postData[1][0].v;
                return [{ a: "closeWindow" }];
            }
            return hooks.action(id, key, method, args);
        },
    });
    await operateApiApp();
    if (operation === "preview") {
        assert.deepEqual(calls, ["new"]);
        assert.equal(events.at(-1).preview, true);
        assert.equal(events.at(-1).present, false);
        await assert.rejects(fs.stat(output), { code: "ENOENT" });
        assert.ok(!JSON.stringify(events).includes(submitted));
        return;
    }
    assert.deepEqual(calls, ["new", "save"]);
    assert.equal(events.at(-1).configMatch, true);
    assert.equal(events.at(-1).passed, true);
    assert.ok(!JSON.stringify(events).includes(submitted));
    await operateApiApp();
    assert.deepEqual(calls, ["new", "save"]);
    assert.equal(events.at(-1).attempted, false);
}

for (const environment of ["dev", "prod"]) {
    test(`${environment} uses the verified username, submitted key and a single 24-hour Save`,
        t => checkNewApplication(t, environment, "ensure"));
    test(`${environment} preview validates a new application without committing it or writing a secret`,
        t => checkNewApplication(t, environment, "preview"));
}

test("show reports expired or missing dates separately and ensure never renews them", async () => {
    for (const [laststoptime, expected] of [["2030-01-01 09:10:00", "expired"], [null, "unknown"], ["invalid", "unknown"]]) {
        const { hooks, calls } = sampleHooks(sampleForm({ laststoptime }));
        const show = workflow({ operation: "show" }, hooks);
        await show.operateApiApp();
        assert.equal(show.events.at(-1).expiryStatus, expected);
        const ensure = workflow({}, hooks);
        await assert.rejects(ensure.operateApiApp(), /未自动续期/);
        assert.equal(ensure.events.at(-1).passed, false);
        assert.equal(calls.some(([, , method]) => method === "updateValue" || method === "itemClick"), false);
    }
});

test("a different persisted stop time fails the new application readback", async () => {
    const { hooks } = sampleHooks(sampleForm());
    const { readApiApp, events } = workflow({}, hooks);
    await assert.rejects(readApiApp("123", {}, ["EMP01", "Alice"], "2030-01-03 09:10:00"), /停止时间/);
    assert.equal(events.at(-1).stopTimeMatch, false);
    assert.equal(events.at(-1).passed, false);
});

test("readback closes the native policy dialog and application even on validation failure", async () => {
    for (const valid of [true, false]) {
        const { hooks, calls } = sampleHooks(sampleForm(), { jwt: !valid });
        const { operateApiApp } = workflow({ operation: "show" }, hooks);
        if (valid) await operateApiApp();
        else await assert.rejects(operateApiApp(), /策略必须/);
        assert.deepEqual(calls.filter(([, , method]) => method === "close"), [
            ["strategy", "", "close"], ["editor", "", "close"],
        ]);
        assert.equal(calls.some(([, key]) => key === "btncancel"), true);
    }
});

test("an unrelated close confirmation is never accepted on a read-only editor", async () => {
    const { hooks, calls } = sampleHooks(sampleForm());
    const { operateApiApp } = workflow({ operation: "show" }, {
        ...hooks,
        action: async (id, key, method, ...rest) => {
            if (id === "editor" && method === "close") return [{ a: "showConfirm", id: "lockedConfirm" }];
            return hooks.action(id, key, method, ...rest);
        },
    });
    await assert.rejects(operateApiApp(), /未确认关闭/);
    assert.equal(calls.some(([, , method]) => method === "afterConfirm"), false);
});

test("newly saved child closes before lookup, and an unconfirmed close still gets exactly one readback", async t => {
    const temp = await fs.mkdtemp(join(tmpdir(), "kingdee-app-dispose-"));
    t.after(() => fs.rm(temp, { recursive: true, force: true }));
    for (const confirmed of [true, false]) {
        const { hooks } = sampleHooks(sampleForm());
        const order = [];
        const { saveApiApp } = workflow({ output: join(temp, String(confirmed) + ".json") }, {
            ...hooks,
            invokeNativeToolbar: async (_, intent) => {
                order.push(intent.operation);
                return [];
            },
            action: async (id, key, method, ...rest) => {
                if (id === "created" && method === "close") {
                    order.push("release");
                    return confirmed ? [{ a: "closeWindow" }] : [];
                }
                if (id === "list" && method === "commonSearch") order.push("lookup");
                if (id === "editor" && method === "close") order.push("release-readback");
                return hooks.action(id, key, method, ...rest);
            },
        });
        const run = saveApiApp("created", "fixture", { username: "api-user" }, ["EMP01", "Alice"]);
        if (confirmed) await run;
        else await assert.rejects(run, /关闭未确认/);
        assert.deepEqual(order, ["save", "release", "lookup", "release-readback"]);
    }
});
