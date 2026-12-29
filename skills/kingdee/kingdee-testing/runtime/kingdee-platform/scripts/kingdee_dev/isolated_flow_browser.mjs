// Only the service-flow detail check opts into this ephemeral browser.
// Keep navigation, signed form actions and identity checks in the shared native scripts.
import { createRequire } from "node:module";
import { resolve } from "node:path";

export async function openFlowBrowser(origin) {
    // macOS can abort desktop Chrome during app registration in a restricted shell.
    if (process.platform === "darwin" && process.env.CODEX_SANDBOX === "seatbelt" &&
        /^chrome(?:-|$)/.test(process.env.KINGDEE_PLAYWRIGHT_CHANNEL || "")) {
        console.log('DEVCLI {"step":"isolated-browser-restricted"}');
        throw new Error("当前沙箱无法启动桌面 Chrome。请在允许启动隔离浏览器的环境执行。");
    }
    let browser;
    try {
        const root = process.env.KINGDEE_PLAYWRIGHT_ROOT;
        const { chromium } = root
            ? createRequire(resolve(root, "package.json"))("playwright")
            : await import("playwright");
        browser = await chromium.launch({ headless: true, channel: process.env.KINGDEE_PLAYWRIGHT_CHANNEL || undefined });
    } catch {
        console.log('DEVCLI {"step":"isolated-browser-unavailable"}');
        throw new Error("请核对 Playwright 安装路径 KINGDEE_PLAYWRIGHT_ROOT 和浏览器通道 KINGDEE_PLAYWRIGHT_CHANNEL");
    }
    try {
        const context = await browser.newContext({ acceptDownloads: false, serviceWorkers: "block" });
        await context.route("**/*", route => new URL(route.request().url()).origin === origin
            ? route.continue() : route.abort());
        const tab = await context.newPage();
        const cdp = await context.newCDPSession(tab);
        const trace = [];
        cdp.on("Network.requestWillBeSent", ({ request }) => {
            if (request.url.includes("/form/batchInvokeAction.do")) {
                trace.push({ method: "Network.requestWillBeSent", params: { request } });
            }
        });
        const page = {
            goto: (url, options) => tab.goto(url, options),
            url: () => tab.url(),
            evaluate: (fn, arg) => tab.evaluate(fn, arg),
            waitForFunction: (fn, arg, options) => tab.waitForFunction(fn, arg, options),
            cdp: (method, params) => cdp.send(method, params),
            events: async () => trace.splice(0),
            // Use the page's own fetch so the loaded application signs the request.
            fetch: (url, options) => tab.evaluate(async ({ url, options }) => {
                const { timeout, ...request } = options;
                const reply = await window.fetch(url, { ...request, redirect: "error", signal: AbortSignal.timeout(timeout) });
                return { ok: reply.ok, status: reply.status, body: await reply.text() };
            }, { url, options }),
        };
        return { page, close: () => browser.close() };
    } catch (error) {
        await browser.close();
        throw error;
    }
}
