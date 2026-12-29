import assert from "node:assert/strict";
import {after, before, beforeEach, test} from "node:test";
import {chromium} from "playwright";
import {pcForm} from "../../../skills/kingdee/kingdee-testing/scripts/pc-controls.mjs";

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
