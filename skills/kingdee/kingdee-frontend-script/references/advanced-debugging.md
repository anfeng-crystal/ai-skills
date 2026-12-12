# 高级模式与调试

## React Hooks(仅 Render 函数内)
仅在 `setCellEditor` / `setCellRender` / `setTreeItemRender` 的 Render 函数内可用:`useState` / `useEffect` / `useMemo` / `useCallback`(及 Lodash `_` 做防抖节流)。**禁止在 didMount/willUnmount/export 顶层函数中用 Hooks**。

## this 传入 Render 函数
Render 函数访问不到页面脚本 `this`,约定用参数 `kd_global` 传入:
```javascript
function didMount() {
  this.$('tableId').setCellEditor({
    colId: (props) => myEditor({ ...props, kd_global: this })
  });
}
export function myEditor(props) {
  const { kd_global, value, updateEditValue } = props;
  const onClick = () => kd_global.fetchData('method', {}).then(r => {});
  return <button onClick={onClick}>操作</button>;
}
```

## iframe / postMessage
在页面实例上保存同一处理函数，重复挂载时复用，卸载后释放。示例由项目提供非空的 `allowedOrigins` 数组，逐项使用可信来源的完整 `origin`，不做前缀匹配。只接收指定 iframe 时还应核对 `event.source` 与消息结构。见 [MDN 消息接收](https://developer.mozilla.org/en-US/docs/Web/API/Window/postMessage#security_concerns)和[监听器移除](https://developer.mozilla.org/en-US/docs/Web/API/EventTarget/removeEventListener#matching_event_listeners_for_removal)。

```javascript
export var __messageHandler__ = null;
function didMount() {
  if (this.__messageHandler__) return;
  this.__messageHandler__ = (event) => {
    if (!allowedOrigins.includes(event.origin)) return;
    /* 处理 */
  };
  window.addEventListener('message', this.__messageHandler__);
}
function willUnmount() {
  if (!this.__messageHandler__) return;
  window.removeEventListener('message', this.__messageHandler__);
  this.__messageHandler__ = null;
}
```

从 `wait()` 或 `onInit()` 回调中注册时，还要为本次挂载保留独立标识。卸载时先使标识失效，异步回调确认标识仍属于这次挂载后才注册。只检查“当前是否已挂载”可能误接前一次挂载的迟到回调。

## 调试
- `debugger` 断点;`console.log()`(日志右侧链接可定位脚本)。
- 单据初始化前在 Console 执行 `window.show_ps_init = true`,脚本初始化时输出固定 log。

## 脚本不生效排查
1. Console 看 `getPageJs.do` 请求是否发出、响应是否正常(JSON 含 JS)。
2. 前端有缓存,脚本无变化不重复请求 → 手动清缓存。
3. debugger / console.log 定位。
4. 设计器中控件标识与脚本是否一致。
5. 嵌套回调是否用了箭头函数(否则 `this` 丢失)。
