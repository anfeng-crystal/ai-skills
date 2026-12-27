# SDK 检索策略

## 证据与可用入口
以下是资料定位入口，不是必须逐项执行的顺序或版本权威排序。生成或修改代码前，先复用用户已确认产品/目标版本，并用当前工程匹配目标实际版本的 `.d.ts`/SDK 核对本次 API；新版、版本不明或同大版本另一补丁的卡片只作候选，不等冲突才查目标，也不必先穷尽快照。只确认到 `7.0` 时不补成具体补丁或提升到 `8.0`；补丁未知但目标依赖已能确认本次 API 时可继续。目标与依赖不一致时按 `../../SKILL.md` 报告冲突，不以另一版本检查通过替代目标验证。

1. 知识卡：`classes/`、`packages/`、`plugins/`、`microservices/`
2. 索引：`indexes/class-index.md`、`package-index.md`、`module-index.md`、`scenario-index.md`、`keyword-index.md`、`error-index.md`、`plugin-index.md`、`method-index.md`
3. 清单：`manifests/summary.json`、`modules.json`、`packages.json`、`types.json`、`const-exports.json`、`namespaces.json`
4. 本地声明：当前项目的 `.d.ts` 或 SDK 声明文件
5. 官方资料：Javadoc 或开发者文档

## 规则
- 已有具体卡片或目标声明路径时直接读取；位置不明时，类名用类索引、方法名用方法索引、业务场景用场景索引、报错用错误索引。
- 只读取与目标类、包、方法直接相关的文件。
- 仍不能确认时，明确缺口和推断，不编造 SDK 内容。

## 项目类型检查

需要排查 `long` 与标识误用时，加 `--check-host-long`，按真实来源和位置复核。详见[宿主长整型检查](../host-long.md)。

同名事件先看接收者。例如所核 7.0 配套声明中，单据插件沿 `IFormPlugin` 的 `afterBindData` 接收 `EventObject`，`AfterBindDataListener` 的同名回调接收 `AfterBindDataEvent`。两者结构兼容时互换也能通过严格检查，仍要核对目标声明、实际挂载和触发。

从目标模块的脚本和 TypeScript 配置确认检查命令、包含范围及声明来源。已有检查能证明本次脚本和目标声明都参与了类型检查时直接复用。项目有历史报错时，用同一配置、编译器与依赖对照改动前后的诊断，保留原有改动。不要用 `@ts-ignore` 或 `as any` 消掉报错。

需要确认实际覆盖时，从本 Skill 根目录运行以下命令。传入可信的本地 TypeScript 包目录、实际包含插件的配置和含 `@cosmic` 的 SDK 根目录。末尾逐项列出目标脚本及依赖的关键声明，例如模块总声明和全局桥接声明。按工程实际替换路径。

```sh
node scripts/check-project.mjs --typescript "<toolchain>/node_modules/typescript" --project "<project>/tsconfig.json" --sdk "<SDK>" "<project>/src/plugin.ts" "<SDK>/@cosmic/bos-core/index.d.ts" "<SDK>/@cosmic/bos-script/index.d.ts"
```

[检查器](../../scripts/check-project.mjs)用 Node.js 和指定的 TypeScript 编译器读取项目，不运行插件，不改配置，不写编译产物。只在本次内存检查中开启类型检查并禁止输出。仅在已信任的工具链上使用，缺项目配置或 SDK 时说明哪些脚本和签名未验证。

- 退出码 0 表示项目诊断和所列输入检查均通过。1 表示存在诊断或覆盖缺口。2 表示参数、读取、配置或编译器错误。JSON 中 `diagnostics` 给出 TypeScript 编号和可用位置，正文与业务值不输出。
- `NOT_INCLUDED` 表示文件未被实际加载，先查 `files`、`include`、`exclude` 与项目引用。`NO_CHECK` 表示目标脚本有整文件豁免。`NO_SDK` 表示未加载目标目录下的 SDK 声明。`SDK_MISMATCH` 表示所列声明或脚本直接导入、转出的 `@cosmic/`、`@constellation/` 未能定位到目标 SDK 声明。包括类型位置和动态导入中的字面量模块名。检查 `paths`、模块解析和 `files[].imports` 给出的实际落点。根文件列表没有某脚本时仍要查导入链。
- 按业务核对需要的总声明。只加载导出别名时，`skipLibCheck` 可能掩盖缺失的全局类型。未列出的声明、运行时拼接的模块名、逐行豁免、`any`、平台版本和挂载效果仍需单独核实。工具不构建被引用项目，选用实际拥有脚本的配置。

## 桥接与返回值

对照[桥接类型](docs/java-kingscript-bridge.md)和本次声明区分内置全局、模块导出和 Java 对象。比如目标全局声明提供 `BigDecimal` 和字符串构造器时，`new BigDecimal("0.10")` 合法。金额应按业务精度直接做十进制运算，避免先转浮点再还原。跨端返回按已核实的调用方契约挑选业务字段，不回传原始请求、认证头或会话信息。
