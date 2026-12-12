# SDK 类型与包清单

从 Skill 根目录按导出别名、全名、包或模块精确检索。使用 Node.js，无需安装第三方包。

```sh
node scripts/sdk-type.mjs IFormView
node scripts/sdk-type.mjs kd.bos.form.IFormView
node scripts/sdk-type.mjs --package @cosmic/bos-core
```

命中返回 JSON 数组和退出码 0，未命中返回空数组和 1，用法错误返回 2。类型记录的 `file` 指向导出位置。按[目标声明查方法](../indexes/method-index.md)核对实际签名、重载和归属。

清单是历史快照。按需查 [模块](modules.json)、[包](packages.json)、[类型](types.json)、[常量](const-exports.json)、[命名空间](namespaces.json)和[生成统计](summary.json)。统计中的方法数不代表随包分发了方法明细。
