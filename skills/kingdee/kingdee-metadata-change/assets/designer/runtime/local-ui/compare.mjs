// Executed by compare.py in the caller's existing ego-browser task space.
const task = await useTaskSpace(input.task_space);
// Reuse only an agent-owned, unused blank tab. Never replace another page's work.
const tabs = await task.tabs();
const blank = tabs.find(tab => tab.openedBy === "agent" && tab.url === "about:blank" && (!tab.title || tab.title === "about:blank"));
const reuse = blank && await blank.page.evaluate(() => !document.body?.childNodes.length);
if (!reuse && tabs.length >= 5) throw new Error("当前空间没有空闲标签页");
const page = reuse ? blank.page : await task.newPage();

async function measure(file) {
  await page.goto(input.url);
  await page.waitForSelector("#file", { state: "attached" });
  await page.setInputFiles("#file", [file, ...input.parent]);
  await page.waitForFunction(() => ctx.files?.length || document.getElementById("notice").textContent.includes("读取失败"));
  const selection = await page.evaluate(({code, title, native}) => {
    if (!ctx.files?.length) return "本机未加载该文件";
    const options = ctx.pages.map((p, i) => ({p, i})).filter(({p}) => p.code === (code || pageNow().code));
    if (options.length !== 1) return "未定位到唯一页面";
    const [{p, i}] = options;
    const layout = p.layouts.findIndex(l => l.title === title);
    if (layout < 0) return "本机未还原该布局";
    choosePage(i, layout);
    return styleScope(native);
  }, {code: input.page, title: input.layout, native: !input.workbench});
  if (!["当前可见区域", "本机原厂画布"].includes(selection)) return {scope: selection, nodes: []};
  if (!input.workbench) {
    if (!await page.evaluate(() => !document.getElementById("native").disabled)) {
      return {scope: "本机原厂画布不可用", nodes: []};
    }
    await page.click("#native");
    await page.waitForFunction(() => !document.getElementById("nativeStyles").disabled &&
      document.querySelector("#vendorBody iframe")?.contentDocument?.getElementById("ui-designer-root")?.childElementCount,
      undefined, {timeout: 15000});
  }
  return page.evaluate(async () => {
    const doc = document.querySelector("#vendorBody iframe")?.contentDocument || document;
    await doc.fonts.ready;
    const frame = () => new Promise(resolve => doc.defaultView.requestAnimationFrame(resolve));
    await frame();
    await frame();
    return measureStyles();
  });
}

async function run() {
  const before = await measure(input.before);
  if (!before.nodes.length) return {scope: before.scope, measured: 0};
  const after = await measure(input.after);
  if (!after.nodes.length) return {scope: after.scope, measured: 0};
  return page.evaluate(({before, after, limit}) => {
    const result = compareStyles(before, after);
    if (!result.measured) return {scope: result.unmatched ? "没有可配对元素" : result.scope, measured: 0};
    return {scope: result.scope, page: pageNow().code, layout: layoutNow().title, measured: result.measured,
      unmatched: result.unmatched, changed: result.changes.length,
      differences: result.changes.slice(0, limit).map(({name, diff}) => ({name, diff}))};
  }, {before, after, limit: input.limit});
}

try {
  const result = await run();
  console.log("LOCAL_STYLES=" + JSON.stringify(result));
} finally {
  if (reuse) await page.goto("about:blank");
  else await page.close();
}
