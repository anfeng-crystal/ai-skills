class BrowserSessionRequired extends Error {}

async function verifiedBrowserUser(page, origin, expectedAccount, timeout) {
    const location = new URL(await page.url());
    if (location.origin !== origin) throw new Error("平台会话未加载指定站点");
    if (location.pathname.endsWith("/login.html")) return null;
    const response = await page.evaluate(async (timeoutMs) => {
        const reply = await fetch("/ierp/form/getConfig.do", {
            method: "POST", redirect: "manual", signal: AbortSignal.timeout(timeoutMs),
            body: new URLSearchParams({ params: JSON.stringify({ formId: "pc_main_console" }) }),
        });
        return { status: reply.status, type: reply.type, ok: reply.ok,
            hasCsrf: Boolean(reply.headers.get("kd-csrf-token")), body: await reply.text() };
    }, timeout);
    if (response.status === 401 || response.type === "opaqueredirect") return null;
    if (!response.ok) throw new Error("平台身份校验请求失败");
    // Parse the raw response so numeric identifiers are retained without JavaScript rounding.
    const body = JSON.parse(response.body.replace(/("(?:accountId|userId)"\s*:\s*)(\d+)(?=\s*[,}])/g, '$1"$2"'));
    if (body.success === false && String(body.error_code) === "100" && body.error_desc?.includes("会话缓存丢失")) return null;
    const { accountId: account, userId: user, formId, pageId } = body;
    if (body.success === false || !user || !account || formId !== "pc_main_console" || !pageId || !response.hasCsrf) {
        throw new Error("平台未明确回显用户及数据中心");
    }
    if (account !== expectedAccount) throw new Error("已登录的苍穹数据中心与所选配置不符");
    return user;
}

async function openAuthenticatedBrowserPage(page, target, timeout) {
    const origin = new URL(target).origin;
    if (origin !== new URL(input.origin ?? input.base).origin) throw new Error("浏览器地址与平台配置不符");
    await page.goto(target, { timeout });
    const user = await verifiedBrowserUser(page, origin, input.account, timeout);
    const cache = input.browserSession;
    if (user) {
        if ((input.expectedUser && user !== input.expectedUser) || (cache && user !== cache.userId)) {
            throw new Error("浏览器会话与已校验的 CLI 用户不一致");
        }
        return;
    }
    if (!cache) throw new BrowserSessionRequired("当前浏览器没有可复用的苍穹登录会话");
    if (input.expectedUser && cache.userId !== input.expectedUser) {
        throw new Error("CLI 用户身份已变化，停止复用");
    }
    const fs = await import("node:fs/promises");
    const info = await fs.lstat(cache.path);
    if (!info.isFile() || (process.platform !== "win32" && (info.mode & 0o077)) || info.size > 65536) throw new Error("CLI 会话文件不符合复用条件");
    const entry = JSON.parse(await fs.readFile(cache.path, "utf8"));
    if (entry?.version !== 1 || entry.scope !== cache.scope || !cache.scope ||
        entry.user_id !== cache.userId || !Array.isArray(entry.cookies)) {
        throw new Error("CLI 会话缓存与已校验的浏览器目标身份不一致");
    }
    const cookies = entry.cookies;
    const host = new URL(origin).hostname.toLowerCase();
    const now = Math.floor(Date.now() / 1000);
    const scoped = cookies.filter(cookie => cookie.domain?.replace(/^\./, "").toLowerCase() === host &&
        typeof cookie.path === "string" && (cookie.path === "/" || cookie.path === "/ierp" || cookie.path.startsWith("/ierp/")) &&
        (cookie.expires == null || cookie.expires > now)).map(cookie => ({
        url: origin + cookie.path, path: cookie.path, name: cookie.name, value: cookie.value, secure: cookie.secure, httpOnly: true,
        ...(cookie.expires == null ? {} : { expires: cookie.expires }),
    }));
    if (!scoped.length) throw new Error("CLI 会话没有对应当前站点的有效认证信息");
    try {
        await page.cdp("Network.setCookies", { cookies: scoped });
    } catch {
        throw new Error("浏览器无法接收已校验的 CLI 会话");
    }
    await page.goto(target, { timeout });
    if (await verifiedBrowserUser(page, origin, input.account, timeout) !== cache.userId) {
        throw new Error("浏览器复用的 CLI 会话未通过用户身份校验");
    }
}
