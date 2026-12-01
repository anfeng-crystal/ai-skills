async function browserFileUpload(endpoint, fields, name, contentType, bytes) {
    const { tmpdir } = await import("node:os");
    const { join } = await import("node:path");
    const temporary = await fs.mkdtemp(join(tmpdir(), "kingdee-dev-upload-"));
    const staged = join(temporary, "payload");
    const element = "devcli-file-" + crypto.randomUUID();
    try {
        await fs.writeFile(staged, bytes, { flag: "wx", mode: 0o600 });
        await page.evaluate(id => {
            const picker = document.createElement("input");
            picker.id = id;
            picker.type = "file";
            picker.hidden = true;
            document.body.append(picker);
        }, element);
        await page.setInputFiles("loc=css:#" + element, [staged]);
        return await page.evaluate(async args => {
            const url = new URL(args.endpoint);
            if (url.origin !== location.origin) throw new Error("DEV 上传地址不属于当前站点");
            const file = document.getElementById(args.element)?.files?.[0];
            if (!file || file.size !== args.size) throw new Error("DEV 上传文件未完整载入");
            const data = new FormData();
            for (const [field, value] of Object.entries(args.fields)) data.set(field, value);
            data.set("file", new File([file], args.name, { type: args.contentType }));
            const response = await fetch(url, {
                method: "POST", body: data, redirect: "error", credentials: "same-origin",
                headers: { ...args.headers, ajax: "true", "x-requested-with": "XMLHttpRequest" },
                signal: AbortSignal.timeout(args.timeout),
            });
            if (!response.ok) throw new Error("DEV 文件服务返回 HTTP " + response.status);
            return response.json();
        }, { endpoint, fields, name, contentType, element, size: bytes.length,
            headers: authHeaders, timeout: remaining() });
    } finally {
        // A closed or navigated page has already removed the temporary picker.
        await page.evaluate(id => document.getElementById(id)?.remove(), element).catch(() => {});
        await fs.rm(temporary, { recursive: true, force: true });
    }
}

async function downloadFile(result, kind = "xlsx") {
    const action = findObject(result, item => item.a === "download" && typeof item.p?.[0] === "string");
    if (!action) throw new Error("平台未返回原生下载文件");
    const url = new URL(action.p[0], origin + "/ierp/");
    const routes = {
        xlsx: ["/ierp/form/export.do", "/ierp/attachment/download.do"],
        zip: ["/ierp/print/download.do"],
        "metadata-zip": ["/ierp/tempfile/download.do"],
        pdf: ["/ierp/api/print/download.do"],
        "api-pdf": ["/ierp/tempfile/download.do"],
        "api-word": ["/ierp/tempfile/download.do"],
        dts: ["/ierp/tempfile/download.do"],
        attachment: ["/ierp/attachment/download.do"],
    };
    if (url.origin !== origin || !routes[kind].includes(url.pathname)) {
        step("download-route", { path: url.origin === origin ? url.pathname : "[不同站点]" });
        throw new Error("原生文件地址不属于已核实的 DEV 下载入口");
    }
    const { tmpdir } = await import("node:os");
    const { join } = await import("node:path");
    const temporary = await fs.mkdtemp(join(tmpdir(), "kingdee-dev-download-"));
    const staged = join(temporary, "payload." + (kind === "metadata-zip" ? "zip" : kind));
    let file;
    try {
        const response = await page.fetch(url.href, { saveAs: staged, timeout: remaining() });
        if (!response.ok) throw new Error("DEV 原生下载返回 HTTP " + response.status);
        const fetched = new URL(response.url);
        if (fetched.origin !== origin || !routes[kind].includes(fetched.pathname)) {
            throw new Error("DEV 原生下载重定向到了未核实的入口");
        }
        if ((await fs.stat(staged)).size > 50 * 1024 * 1024) throw new Error("DEV 下载超出 50 MB");
        file = await fs.readFile(staged);
    } finally {
        await fs.rm(temporary, { recursive: true, force: true });
    }
    const sha256 = crypto.createHash("sha256").update(file).digest("hex");
    let valid;
    if (kind === "attachment") {
        valid = file.length === context.attachment.bytes && sha256 === context.attachment.sha256;
    } else if (kind === "pdf" || kind === "api-pdf") {
        valid = file.subarray(0, 5).toString() === "%PDF-";
    } else if (kind === "api-word") {
        const xml = file.toString("utf8");
        valid = xml.startsWith("<?xml") && xml.includes("http://schemas.microsoft.com/office/2006/xmlPackage") &&
            xml.includes("<pkg:package") && xml.includes('pkg:name="/word/document.xml"');
    } else if (kind === "dts") {
        valid = validIntegrationDts(file, context.entity ?? "isc_service_flow", context.code);
    } else {
        valid = file.length >= 4 && file.readUInt32LE(0) === 0x04034b50
            && (kind !== "xlsx" || file.includes(Buffer.from("xl/workbook.xml")));
    }
    if (!valid) {
        throw new Error(kind === "attachment" ? "DEV 附件字节数或 SHA-256 与样本不一致" : "平台下载内容与预期文件类型不符");
    }
    if (input.output) await fs.writeFile(input.output, file, { flag: "wx", mode: 0o600 });
    step("download-verified", { bytes: file.length, retained: Boolean(input.output && !input.discardAfterVerify),
        sha256 });
}
