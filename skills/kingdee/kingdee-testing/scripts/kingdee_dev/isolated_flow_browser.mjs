// Only the DEV service-flow detail check opts into this ephemeral browser.
// Keep navigation, signed form actions and identity checks in the shared native scripts.
export async function openFlowBrowser(origin) {
    let browser;
    try {
        const { chromium } = await import("playwright");
        browser = await chromium.launch({ headless: true });
    } catch {
        console.log('DEVCLI {"step":"isolated-browser-unavailable"}');
        throw new Error("隔离浏览器需要 Playwright 和无头 Chromium");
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
