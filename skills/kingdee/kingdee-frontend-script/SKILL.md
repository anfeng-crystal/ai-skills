---
name: kingdee-frontend-script
description: "实现或排查苍穹现有 PC 或移动页的 index.js、index_m.js、设计器 CSS、didMount 与卸载、联动、表格和树、fetchData 与控件调用。独立控件、服务端和普通网站除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.1.0"
  tags: "kingdee, cosmic, frontend, page-script, javascript, css"
---

# 苍穹页面脚本与样式

> Cross-platform Agent Skill

## 触发条件与授权模式

先查目标端实际加载的文件、导入与事件绑定。优先核对原生事件。原生属性或界面规则足够时交 `kingdee-metadata-change`。改稿只列受影响的控件和差异，按实际尺寸复查相邻布局、溢出与交互。“脚本”仍有影响实现的歧义时只问一次，继续独立取证。页面侧 `invoke`、`onCustomMsgEvent` 属于本入口。独立 KDApi 控件用 `kingdee-custom-control`，服务端 KingScript 用 `kingdee-kingscript`，Java 插件、报表取数分别用 `kingdee-cosmic`、`kingdee-report`。

| 模式 | 可执行范围 |
|---|---|
| `author` | 按请求解释、审阅、本地编写或静态校验。仅解释或评审不改文件，不打开真实页面。 |
| `verify-readonly` | 目标环境、页面、账号权限、数据范围和只读授权明确后可直接验证加载、DOM、网络响应或展示，含已授权的生产只读检查。 |
| `execute-approved` | 只执行已批准的页面操作、数据范围和预期副作用。不点其他按钮，结果未知先回读。 |

联动条件齐备再查。主动清除时使旧请求失效，按约定清预览，缺条件不补查。正在输入或未命中时保留手填内容。异步成功、失败和结束处理均核对当前页面实例、行和最近一次请求。旧请求不能清掉新请求的等待状态。刷新沿用原反馈，不附加弹窗或保存动作。

复用已有授权。真实动作的目标、范围或授权不明确时，继续本地工作。凭据、会话、租户地址、数据中心、内部 URL 及敏感业务值不得写入代码、样式、输出或日志。

## 页面实现与取证流程

沿用已确认的产品和版本。未指定时先查工程依赖与非敏感配置。用目标声明、项目脚手架或明确适配该版本的官方资料确认所用接口，控件和字段标识查设计器或 `kingdee-metadata-analyzer`。只知 `7.0` 不推定补丁，不因 `8.0` 示例改变目标。目标证据足够即可继续。冲突时报告差异，只暂停依赖未确认接口的部分。

按问题查下列资料，保留跨端回调和事件名，方法和变量说明动作、字段或状态。

- [页面事件与控件](references/events-and-api.md)区分配置注册与读取数据。`didMount` 不保证 DOM 就绪，普通懒加载控件用 `wait()`，读取树或表格初始化后的数据和 DOM 用 `onInit()`。渲染器按目标约定注册。页面脚本不能改锁定、可见、必录、标识或类型，服务端可能覆盖 `set`。基础资料由服务端赋值，读取不可变值用 `.toJS()`。
- [通信及 PC、移动扩展](references/server-and-extend.md)分别核对两端入口与返回约定。只读联动防止过期响应覆盖新值，嵌套回调用箭头函数保留 `this`。
- [异步、iframe 和排查](references/advanced-debugging.md)涵盖重复挂载与卸载。用 `export var` 等项目支持的方式保留资源引用。`willUnmount` 清理监听、定时器和手挂节点，防止旧异步回调重新挂载。消息来源必须按 `event.origin` 白名单核对。
- [设计器自定义样式](references/custom-style.md)用目标 DOM 核对作用域和选择器。表格字段用 `[data-code="..."]`，避开构建生成的类名。控件范围外的弹层另查挂载点。设计器限制不外推到全局扩展 CSS 和 KDApi 资源。

## 交付门禁

生成或修改页面 JS 和设计器 CSS 后，从本 Skill 根目录用已核实的 Python 3 运行。仅解释或审阅已有结果不为检查新建文件。

```sh
python3 scripts/validate_frontend.py "<file-or-directory>" --format json
```

按[校验契约](references/validation-contract.md)复核问题和未覆盖路径。`partial` 即使退出码为 0 也需复核。静态结果不能证明卸载路径、来源白名单、目标 API 或页面效果。授权内用可用浏览器核验挂载、卸载和再次进入，避免影响用户窗口。

## 输出与证据

用简体中文先给结论，再说明适用模式、入口、事件和标识依据、改动与清理点。分开报告本地结果、页面实测、未确认项和待授权动作。
