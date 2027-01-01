import assert from "node:assert/strict";
import {after, before, beforeEach, test} from "node:test";
import {chromium} from "playwright";
import {access, mkdtemp, readFile, readdir, rm, symlink, writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {exportApplicationPackage, exportReport, pcForm} from "../../../skills/kingdee/kingdee-testing/scripts/pc-controls.mjs";

let browser, page, ui;
const editor = `
  <button id="save">暂存</button><button id="submit">发布</button>
  <div id="number"><input readonly placeholder="自动生成"></div>
  <div id="title"><input value="private-input"></div>
  <button id="pick">选择</button><button id="clear">清除</button>
  <div id="lines" hidden>详情</div>
  <div data-form-id="other"><button id="save">无关按钮</button></div>`;
const draft = {
    "#save": {enabled: true, text: "暂存"},
    "#number input": {editable: false, placeholder: "自动生成"},
    "#title input": {editable: true},
    "#pick": {enabled: true},
    "#clear": {enabled: true},
    "#lines": {visible: false},
};

before(async () => {
    browser = await chromium.launch({headless: true, channel: process.env.CHROME_CHANNEL || undefined});
    page = await browser.newPage();
});
after(async () => browser?.close());
beforeEach(async () => {
    await page.setContent(`<section data-form-id="demo">${editor}</section>
        <section hidden data-form-id="demo">${editor}</section>`);
    ui = pcForm(page, "demo");
});

test("existing reads, description and scoped assertions leave the original page alone", async () => {
    const html = await page.content();
    assert.deepEqual(await ui.read(["title", "number"]), {title: "private-input", number: ""});
    assert.deepEqual((await ui.describe()).fields, ["number", "title"]);
    assert.deepEqual(await ui.assertState(draft), {checked: 6});
    assert.equal(await page.content(), html);
});

test("detect the immediate post-save failures together even if reopening would work", async () => {
    await page.evaluate(() => {
        document.querySelector("#save").remove();
        document.querySelector("#number input").placeholder = "系统自动生成";
        document.querySelector("#title input").readOnly = true;
        document.querySelector("#pick").style.visibility = "hidden";
        document.querySelector("#clear").setAttribute("aria-disabled", "true");
        document.querySelector("#lines").hidden = false;
    });
    await assert.rejects(ui.assertState(draft), error => {
        assert.match(error.message, /1:missing.*2:placeholder.*3:editable.*4:missing.*5:enabled.*6:visible/);
        assert.doesNotMatch(error.message, /private-input|系统自动生成/);
        return true;
    });
});

test("do not infer success from a duplicate, a modal, a loading form or a different instance", async () => {
    await page.evaluate(() => document.querySelector("#pick").insertAdjacentHTML("afterend", '<button id="pick">2</button>'));
    await assert.rejects(ui.assertState(draft), /4:ambiguous/);
    await page.evaluate(() => document.querySelector("section").setAttribute("aria-busy", "true"));
    await assert.rejects(ui.assertState(draft), /加载/);
    await page.evaluate(() => {
        document.querySelector("section").removeAttribute("aria-busy");
        document.body.insertAdjacentHTML("beforeend", '<div role="dialog">确认</div>');
    });
    await assert.rejects(ui.assertState(draft), /弹窗/);
    await page.evaluate(() => document.querySelector("section[hidden]").hidden = false);
    await assert.rejects(ui.assertState(draft), /实例/);
});

test("require a visible anchor and typed expectations instead of silently ignoring typos", async () => {
    for (const invalid of [{}, null, {"#missing": {visible: false}}, {"#save": {}},
        {"#save": {enable: true}}, {"#save": {enabled: "false"}},
        {"#save": {text: null}}, {"#save": {visible: false, enabled: false}}]) {
        await assert.rejects(ui.assertState(invalid), /预期/);
    }
    await assert.rejects(ui.assertState({"#save": {editable: false}}), /editable/);
    await assert.rejects(ui.assertState({"#save": {text: "保存"}}), /text/);
    await assert.rejects(ui.assertState({"#title input": {placeholder: ""}}), /placeholder/);
});

test("an empty placeholder element cannot stand in for an icon, and a disabled input cannot be edited", async () => {
    await page.evaluate(() => {
        document.querySelector("#pick").outerHTML = '<span id="pick"></span>';
        document.querySelector("#title input").disabled = true;
    });
    await assert.rejects(ui.assertState(draft), /3:editable.*4:missing/);
    assert.deepEqual(await ui.assertState({
        "#pick": {visible: false}, "#title input": {editable: false, enabled: false}
    }), {checked: 2});
});

test("native export saves one copy or verifies only, without clicking again for occupied paths", async () => {
    const dir = await mkdtemp(join(tmpdir(), "report-check-"));
    const saved = join(dir, "checked.xlsx");
    const seen = [];
    const track = download => seen.push(download.path());
    page.on("download", track);
    try {
        await page.setContent(`<section data-form-id="demo"><a id="exportexcel" download="demo.xlsx"
            href="data:application/octet-stream;base64,YWJj">Export</a></section>`);
        assert.deepEqual(await exportReport(page, "demo", saved), {bytes: 3});
        await assert.rejects(exportReport(page, "demo", saved), /已存在/);
        await assert.rejects(exportReport(page, "demo"), /绝对文件名/);
        if (process.platform !== "win32") {
            const link = join(dir, "occupied.xlsx");
            await symlink(join(dir, "missing"), link);
            await assert.rejects(exportReport(page, "demo", link), /已存在/);
            await rm(link);
        }
        assert.equal(seen.length, 1);
        assert.deepEqual(await exportReport(page, "demo", null), {bytes: 3});
        assert.equal(seen.length, 2);
        await page.locator("#exportexcel").evaluate(a => { a.href = "data:application/octet-stream;base64,"; });
        await assert.rejects(exportReport(page, "demo", join(dir, "empty.xlsx")), /为空|下载失败/);
        assert.equal(seen.length, 3);
        for (const path of await Promise.all(seen)) await assert.rejects(access(path), {code: "ENOENT"});
        assert.equal(await readFile(saved, "utf8"), "abc");
        assert.deepEqual(await readdir(dir), ["checked.xlsx"]);
    } finally {
        page.off("download", track);
        await rm(dir, {recursive: true, force: true});
    }
});

test("application wizard submits once and fetches its original without browser downloads", async () => {
    const dir = await mkdtemp(join(tmpdir(), "package-test-"));
    const file = join(dir, "app.zip");
    const base = "https://dev.example/ierp/";
    const route = base + "tempfile/download.do?id=1";
    const clicks = [];
    let submissions = 0, reads = 0, changed = false, invalid = false, refused = false;
    let links = [route];
    // Deliberately no browser download, popup or network-interception API.
    const wizard = {
        url: async () => base,
        evaluate: async (_, arg) => typeof arg === "string" ? {pageId: "wizard", checked: true} :
            {pkversion: "1.2.3", pacckdescription: changed && clicks.at(-1) === "nextinfo" ? "" : "test"},
        waitForFunction: async () => {},
        click: async selector => {
            const key = selector.match(/data-btn-key="(\w+)"/)[1];
            assert.ok(["beforesource", "nextinfo"].includes(key));
            clicks.push(key);
        },
        async fetch(url, opts) {
            assert.equal(opts.redirect, "error");
            if (opts.method === "POST") {
                assert.equal(url, base + "form/batchInvokeAction.do");
                const form = new URLSearchParams(opts.body);
                assert.equal(form.get("pageId"), "wizard");
                assert.equal(form.get("appId"), "bos");
                assert.deepEqual(JSON.parse(form.get("params")),
                    [{key: "infoconfirm", methodName: "click", args: [], postData: [{}, []]}]);
                submissions++;
                if (refused) throw new Error("lost receipt");
                if (!links) return {ok: true, url, body: "<html>login</html>"};
                const data = links.map(href => ({a: "openUrl", p: [{url: href}]}));
                return {ok: true, url, body: JSON.stringify([{a: "closeWindow"}, {actions: data}])};
            }
            assert.equal(url, route);
            reads++;
            await writeFile(opts.saveAs, invalid ? "login" : "PK\x03\x04mock");
            return {url, ok: true};
        },
    };
    try {
        const attempts = await Promise.allSettled([
            exportApplicationPackage(wizard, file),
            exportApplicationPackage(wizard, file),
        ]);
        const saved = attempts.filter(item => item.status === "fulfilled");
        assert.equal(saved.length, 1);
        assert.equal(saved[0].value.bytes, 8);
        assert.deepEqual(clicks, ["beforesource", "nextinfo"]);
        await assert.rejects(exportApplicationPackage(wizard, file), /已存在/);
        assert.deepEqual([submissions, reads], [1, 1]);
        const other = join(dir, "other.zip");
        changed = true;
        clicks.length = 0;
        await assert.rejects(exportApplicationPackage(wizard, other), /未提交/);
        assert.equal(submissions, 1);
        changed = false;
        invalid = true;
        await assert.rejects(exportApplicationPackage(wizard, other), /ZIP/);
        links = [route, route + "2"];
        await assert.rejects(exportApplicationPackage(wizard, other), /唯一/);
        links = [route, "https://wrong.example/ierp/tempfile/download.do"];
        await assert.rejects(exportApplicationPackage(wizard, other), /不符/);
        links = [];
        await assert.rejects(exportApplicationPackage(wizard, other), /唯一/);
        links = null;
        await assert.rejects(exportApplicationPackage(wizard, other), /回执异常/);
        refused = true;
        await assert.rejects(exportApplicationPackage(wizard, other), /lost receipt/);
        assert.deepEqual([submissions, reads], [7, 2]);
        assert.deepEqual(await readdir(dir), ["app.zip"]);
    } finally {
        await rm(dir, {recursive: true, force: true});
    }
});
