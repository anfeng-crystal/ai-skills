# A2UI 接入与验证

核对目标 renderer 的协议和 [catalog](https://a2ui.org/guides/defining-a-catalog/)。组件用稳定 ID，文字、颜色及布局绑定到数据模型。标准组件不支持所需属性时，在项目 catalog 注册对应组件。导航、提交或媒体等使用组件自身的 [action](https://a2ui.org/concepts/actions-and-functions/)。

## 初始化和编辑

[共用编辑器](../scripts/a2ui-editor.mjs)的发布函数面向[已创建的 v1.0 surface](https://a2ui.org/specification/v1.0-a2ui/)，接收同步批处理函数。每个方案一个历史实例，同版各视口订阅同一份值。以下示例相对 Skill 根目录，调用方提供 surfaceId 和 processMessages。

```js
import { createDataModelPublisher, DraftHistory } from './scripts/a2ui-editor.mjs';

export function connect(surfaceId, processMessages, baseline) {
  const publish = createDataModelPublisher({ surfaceId, processMessages });
  const draft = new DraftHistory(baseline, { publish });
  if (publish(draft.value) === false) throw new Error('未载入初始稿');
  return draft;
}
```

- 构造历史不会发布。若创建 surface 时已给同版初值，可省去首次发布。同步接收方用 `false` 或异常表示拒绝。异步接收方先在项目侧适配，避免草稿和已显示版本分离。
- 发布默认替换 `/draft`，传 `path` 可另选专用子树。`/` 会覆盖整份模型。按 [v1.0 数据绑定](https://a2ui.org/concepts/data-binding/)给组件属性设置如 `{"@path":"/draft/header/text"}`。键内的 `~`、`/` 按 [JSON Pointer](https://www.rfc-editor.org/rfc/rfc6901#section-3) 分别写成 `~0`、`~1`。编辑器路径用基准内的原始键或数字索引数组，如 `draft.setText(['header', 'text'], '展览')`。
- 颜色用 `setColor(path, hex)`，位置用 `move(path, x, y)`，顺序用 `reorder(path, from, to)`，其他值用 `edit(path, value)`。适配层落实[范围、单位和尺寸覆盖](design-parameters.md)。同一次连续输入可传同一末尾分组标识，下一次换新标识。

## 选定与验收

确认时连同版本保存 `draft.snapshot()` 的完整副本。后续试调、撤销和还原只操作草稿。用选定快照复现作品，交接可打开的入口、同版源稿和素材，独立交付时包含 renderer、catalog 和依赖。

编辑函数有变更时，在 Skill 根目录运行以下命令。

```sh
node --test scripts/a2ui-editor.test.mjs
```

新增组件、改绑定或更换 renderer 时，检查初始显示、输入、模型消息、真实组件和恢复值。复用已验接入只换样式或内容时，直接看目标尺寸的实际画面。作品自身交互有改动时，走通对应流程。
