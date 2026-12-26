function convertedCodeValue(value) {
    const marker = "&#base64#&";
    return value?.startsWith(marker) ? Buffer.from(value.slice(marker.length), "base64").toString("utf8") : value;
}

async function convertIntegrationCode() {
    const owner = context.form;
    await navigateNativePage(origin + "/ierp/?formId=" + encodeURIComponent(owner));
    const selector = `[data-form-id="${owner}"][data-page-id]`;
    await page.waitForSelector("loc=css:" + selector, { state: "visible", timeout: remaining() });
    const id = rememberNativePage(await page.evaluate(value => document.querySelector(value)?.dataset.pageId, selector), owner);
    try {
        await action(id, "", "loadData");
        await action(id, "", "updateValue", [], [{}, [
            { k: "src_code_type", v: context.sourceType, r: -1 },
            { k: "tar_code_type", v: context.targetType, r: -1 },
        ]]);
        const controls = { src_code_editor: codeEditValue(context.source) };
        const result = await invokeNativeToolbar(id, { owner, view: "form", operation: "convert" }, [controls, []], true);
        const code = convertedCodeValue(findObject(result, item => item.k === "tar_code_editor" && typeof item.v === "string")?.v);
        if (context.expectedError !== null) {
            const expected = findObject(result, item => [item.msg, item.content, item.title].some(
                value => typeof value === "string" && value.includes(context.expectedError)));
            if (!expected || code?.trim()) throw new Error("DEV 未返回预期的代码转换拒绝提示");
            step("integration-code-conversion-rejected", { source: context.sourceType, target: context.targetType });
            return;
        }
        if (!code?.trim()) throw new Error("DEV 未返回目标代码，请按 TraceId 查看原生转换结果");
        if (context.prepareTest) await prepareConvertedScript(id, owner, code);
        if (input.output) await fs.writeFile(input.output, code, { encoding: "utf8", mode: 0o600, flag: "wx" });
        step("integration-code-conversion-verified", { source: context.sourceType, target: context.targetType,
            bytes: Buffer.byteLength(code), sha256: crypto.createHash("sha256").update(code).digest("hex"), retained: !!input.output });
    } finally {
        await closeWebApiEditor(id, true);
    }
}

async function prepareConvertedScript(id, owner, code) {
    const show = await invokeNativeToolbar(id, { owner, view: "form", operation: "goto_script" });
    const test = form(show, "isc_script_editorv2");
    try {
        const loaded = await action(test, "", "loadData");
        const script = findObject(loaded, item => typeof item.v?.script === "string" && convertedCodeValue(item.v.script) === code);
        if (!script) throw new Error("DEV 测试工具未回读相同的转换脚本");
        step("integration-code-test-ready", { form: "isc_script_editorv2" });
    } finally {
        await closeWebApiEditor(test, true);
    }
}
