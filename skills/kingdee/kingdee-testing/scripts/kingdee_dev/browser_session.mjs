class BrowserSessionRequired extends Error {}

async function verifiedBrowserUser(page, origin, expectedAccount, timeout) {
    const location = new URL(await page.url());
    if (location.origin !== origin) throw new Error("平台会话未加载指定站点");
    if (location.pathname.endsWith("/login.html")) return null;
    const response = await page.fetch("/ierp/api/login/getUserLanguage.do", { timeout });
    if (response.status === 401) return null;
    if (!response.ok) throw new Error("平台身份校验请求失败");
    const body = typeof response.body === "string" ? response.body : JSON.stringify(response.body) ?? "";
    const account = body.match(/"accountId"\s*:\s*"?([0-9]+)"?/)?.[1];
    const user = body.match(/"userId"\s*:\s*(?:"([^"\\]{1,128})"|([1-9][0-9]*))/)?.slice(1).find(Boolean);
    if (!user && /"(?:defaultLang|language)"\s*:/.test(body)) return null;
    if (!user || !account) throw new Error("平台未明确回显用户及数据中心");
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
        if (cache && user !== cache.userId) throw new Error("浏览器会话与已校验的 CLI 用户不一致");
        return;
    }
    if (!cache) throw new BrowserSessionRequired("当前浏览器没有可复用的苍穹登录会话");
    const fs = await import("node:fs/promises");
    const info = await fs.lstat(cache.path);
    if (!info.isFile() || info.mode & 0o077 || info.size > 65536) throw new Error("CLI 会话文件不符合复用条件");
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
