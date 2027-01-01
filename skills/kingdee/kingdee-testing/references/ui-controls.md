# PC 页面控件与取证

按[验收入口与门禁](ui-testing.md)选择实际入口，沿用当前会话。

## 可见表单与录屏

浏览器适配器有 `evaluate` 和 `waitForFunction` 时，可从 [page_evidence.mjs](../scripts/page_evidence.mjs) 导入 `waitForPage(page, {formId, selector, text, dialog})`。选择器来自当前页面，文本与弹窗标志可省。先在当前表单限定业务锚点，如筛选后的单号链接、可编辑行或表头。合计和首行可能共用行号。筛选后输入提示可能消失，清除按钮可能悬停后才显示。

只有 `matched` 才有当前可见元素的 CSS `locator`。动作前核一次页面和业务键，切换后重新定位。多命中、弹窗不符、禁用、变化或缺失先检查当前状态。不要点穿遮罩或自动确认。用 `python3 scripts/page_evidence.py --recordings 录制文件...` 调用 ffprobe 按文件核对视频帧、时长和尺寸。索引只证明录屏可解码，页面标识和业务断言另核[步骤证据](ui-testing.md#步骤证据)。

## PC 页面脚本

从本 Skill 的 [pc-controls.mjs](../scripts/pc-controls.mjs) 按绝对路径导入所需函数。选择器和键取自当前表单，原值仅在本次工作目录内处理。先等本次动作结束并核对页面与记录，再按独立预期检查同一时点的状态。例如下列页面应有可用的暂存按钮、可编辑的文本框、指定的占位文字，详情区不可见。

```js
const ui = pcForm(page, formId)
await ui.assertState({
  "#draft": {enabled: true, text: "暂存"},
  "#title input": {editable: true},
  "#number input": {placeholder: "自动生成"},
  "#details": {visible: false}
})
```

每条默认唯一可见，至少一条作为可见锚点。`visible: false` 只断言当前表单没有可见匹配，选择器须有独立依据。按顺序返回失败序号和属性，遇弹窗、加载中或表单不唯一时停止。成功返回 `{checked: 4}`。`text` 精确对照渲染文字，`placeholder` 对照输入框属性，实值用 `read`。输入框的 `editable` 查只读和禁用，`enabled` 查禁用标记和指针事件。遮挡、实际点击、输入、权限与落库分别实测。

- **表单**　`const ui = pcForm(page, formId)`，`await ui.describe()` 列键，`await ui.read(keys)` 读值。常规单选用 `await ui.options(key)` 取全量渲染项。可在循环内 `const {names, values} = await ui.choose(key, label, {[linkedKey]: ""})` 精确选择并等待联动清空，返回候选全集和回读值。第三参可省。逐项对照独立来源，核对空值、重复和互斥；变更前先选中旧值。虚拟列表或 F7 另核。原 `ui.options(key,label)` 仍可用。
- **输入**　`await ui.type(key,text)` 核实输入后按 Tab。`await ui.probeInput(key,text,expected,["提示关键词"],1500)` 观察失焦回填和短暂提示，返回 `{entered,actual,matches,notices,windowMs}`，入参与预期用字符串。按业务响应时间设置观察窗口，主动断言提示内容和是否符合预期。
- **报表**　`const {total,rows,headers,fields} = await readReport(page,formId,columnKeys)` 在当前单页（1 至 500 行）跨视口采集，还原纵向合并，按原顺序返回字段键到显示文本的行对象及总览键值对。列键取自绑定，不传操作列。空结果、分页、图标或特殊渲染另核，不能把空白推断成零。对账先复用同条件的原件，按业务键与行重数比对全部列、合计和原行序。需实测时用 `await exportReport(page,formId,newAbsolutePath)` 接收一次原生下载。仅验下载成功和非空时可将路径显式传 `null`，临时文件随即清理。超时查原任务，不重复点击。
- **只读业务对账**　确认登记、环境和已有权限后，从应用菜单打开 OpenAPI。在独立 OpenAPI 页执行 `await openApiTest(apiPage,code)`，按登记编码（非全路径）进入 API 管理 → API 开发 → API测试，返回站内路径和方法，不发送。核对当前数据中心、目标、请求体与只读授权后才能原生 Send 一次。测试页 `#url_text input` 和 `#jsoncode .CodeMirror`、`#jsonresult .CodeMirror` 可回读地址、请求和结果，编辑器值用节点的 `.CodeMirror.getValue()`。保留返回状态，脱敏后对账。只读验收不新增授权或更改登记。外部接入须另验应用令牌和请求。

## 应用取包

向导按本次需求选择应用、分组、菜单、页面、规则等，先核实际勾选与目标差异。主包已有的定义直接解包核对。独立资源只补缺口，不自动扩至调度、生产绑定或启停。交付方指定逐页包或目标只收页面 ZIP 时按其入口取件。

应用向导在本任务独占的页面中操作。核对应用、范围、版本及描述，在最后一步用下列函数。它通过原生上一步和下一步提交编辑值并核对回显，向平台发一次制作请求，用 `page.fetch` 读取唯一同站原包。不要再点完成、打开链接或另等浏览器下载。`pc-controls.mjs` 在 `scripts/`。

```js
const {exportApplicationPackage} = await import(controlsPath)
const receipt = await exportApplicationPackage(page, absoluteNewZip)
```

返回字节数只证明收到了 ZIP 文件头。核对 CRC、内层清单、标识与版本。未取得唯一回执或遇到超时，按版本查原任务和文件，勿重发。确认结果后关闭本任务向导页。验收分开记录制作、取件和残留。测试助手用已有原件离线回放。
