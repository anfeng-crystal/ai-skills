# 网页对稿

## 复现同一画面

从项目真实入口加载字体、资源和样式，匹配原稿的版本、数据、组件状态、主题和视口。桌面及窄屏分别检查首屏、滚动关键段和末行。要求适配手机但未指定尺寸时，可取 390×844 CSS px 作代表，标明为模拟视口。整页缩略图只用于定位。缺失入口时限定到现有截图可见范围。

成对截图前对齐滚动位置，确认目标对象在两张图中都可见。重载可能恢复旧位置，弹层和触控高亮也可能暂时遮挡内容。除非核对的正是过渡状态，等画面稳定后再取证。

- 对照首要任务、字级、网格、图文比例和裁切。用长值检查换行、截断、碰撞、横向溢出和固定栏遮挡。数据对照保留可比列、单位和表头。共享组件检查其他受影响的实例。发现新增标签、额外容器或效果时按原稿判断偏差。
- 键盘走主流程，确认可见焦点、可访问名称和关闭弹层后的焦点归属。检查触控、软键盘遮挡、精细手势的等价操作以及从详情返回的原位置。核对选中、告警、错误能否通过文字、形状等区分。
- 核对等待、校验、保留输入、快速切换、旧结果失效与失败重试等约定分支。动效看起止对象、方向、节奏、连续触发与中断。用 `prefers-reduced-motion` 复核结果仍可辨认。性能与软键盘行为需注明是否在目标设备实测。
- 需要修 Web 代码时把复现步骤和受影响状态交给开发流程。涉及新能力时按项目版本确认组件 API、主题、事件、权限和兼容回退，可查 [Chrome 官方指南](https://github.com/GoogleChrome/modern-web-guidance#the-full-list)和[界面检查项](https://github.com/vercel-labs/agent-skills/blob/main/skills/web-design-guidelines/references/command.md)。

## 对比度

按 [WCAG 2.2 普通和大号文字](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)与[非文字对比度](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)判断 AA 适用范围。普通文字至少 4.5∶1，大字（18 pt 常规或 14 pt 粗体起）至少 3∶1。辨认启用控件和状态所必需的非文字线索通常与邻色至少 3∶1。禁用态、装饰等按适用条款判断。

按最终合成的相邻不透明 sRGB 色值测量，避开字形抗锯齿边缘。透明层先与底色合成，渐变或图片取文字覆盖范围内最弱位置。未取整的比值决定是否达标。单个色对无法证明整页合规。

在本 Skill 目录用 Node.js 运行[离线计算器](../scripts/contrast.mjs)，或用设计工具取值核验。

```bash
node scripts/contrast.mjs "#243244" "#FFFFFF"
node scripts/contrast.mjs "#243244" "#FFFFFF" --minimum 4.5
```

两色模式退出 0 表示计算成功，读取 JSON 的 `ratio`、`meets4_5` 和 `meets3`。需要自动判定时加 `--minimum 3` 或 `--minimum 4.5`，低于所选阈值保留 JSON 并退出 2。无效输入退出 1。空输出不能作为合格证据。
