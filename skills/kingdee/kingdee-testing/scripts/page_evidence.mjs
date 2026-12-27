// Evaluate inside a page adapter. Return evidence only, never click or dismiss a dialog.
export function inspectPage({formId, selector, text, dialog = false}) {
    const visible = node => node.getClientRects().length > 0 &&
        !node.closest('[hidden],[aria-hidden="true"],[inert]') &&
        (node.checkVisibility ? node.checkVisibility({opacityProperty: true, visibilityProperty: true})
                              : getComputedStyle(node).visibility === "visible");
    const popups = [...document.querySelectorAll('[role="dialog"],.kd-cq-modal-body,.kd-cq-confirm')]
        .filter(visible);
    const top = popups.filter(node => !popups.some(other => node !== other && node.contains(other)));
    const forms = [...document.querySelectorAll('[data-form-id]')]
        .filter(node => node.getAttribute("data-form-id") === formId && visible(node));
    if (top.length && (!dialog || top.length !== 1 || !forms.some(node =>
        top[0].contains(node) || node.contains(top[0])))) {
        return {status: "unexpected_dialog", count: top.length};
    }
    if (dialog && !top.length) return false;
    const hits = forms.flatMap(form => [...form.querySelectorAll(selector)].filter(node =>
        visible(node) && node.closest('[data-form-id]') === form &&
        (!dialog || top[0].contains(node)) &&
        (text === undefined || node.textContent.trim() === text)));
    if (!hits.length) return false;
    if (hits.length !== 1) return {status: "ambiguous", count: hits.length};
    const element = hits[0];
    if (element.closest('[disabled],[aria-disabled="true"]')) return {status: "disabled"};
    if (element.closest('[aria-busy="true"]')) return false;
    const rect = element.getBoundingClientRect();
    const x = (Math.max(0, rect.left) + Math.min(innerWidth, rect.right)) / 2;
    const y = (Math.max(0, rect.top) + Math.min(innerHeight, rect.bottom)) / 2;
    if (!element.contains(document.elementFromPoint(x, y))) return false;
    // A pinned total and the first editable row can have identical field and row attributes.
    const path = [];
    for (let node = element; node; node = node.parentElement) {
        if (node.id && document.querySelectorAll("#" + CSS.escape(node.id)).length === 1) {
            path.unshift('[id="' + CSS.escape(node.id) + '"]');
            break;
        }
        if (!node.parentElement) {
            path.unshift(":root");
            break;
        }
        const index = Array.prototype.indexOf.call(node.parentElement.children, node) + 1;
        path.unshift(node.localName + ":nth-child(" + index + ")");
    }
    const locator = path.join(" > ");
    if (document.querySelector(locator) !== element) return false;
    return {status: "matched", formId, locator, route: location.pathname,
        pageElement: element.id || text || selector, dialog};
}

export async function waitForPage(page, target, timeout = 8000) {
    if (!target || !target.formId?.trim() || !target.selector?.trim() ||
        (target.text !== undefined && !target.text?.trim()) ||
        (target.dialog !== undefined && typeof target.dialog !== "boolean") ||
        !Number.isFinite(timeout) || timeout <= 0) throw new Error("Invalid visible page target");
    try {
        await page.waitForFunction(inspectPage, target, {timeout});
    } catch (error) {
        if (!/timeout|timed out|超时/i.test(String(error))) throw error;
    }
    const first = await page.evaluate(inspectPage, target);
    if (!first || first.status !== "matched") return first || {status: "missing"};
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))));
    const current = await page.evaluate(inspectPage, target);
    if (!current || (current.status === "matched" && current.locator !== first.locator)) return {status: "changed"};
    return current;
}
