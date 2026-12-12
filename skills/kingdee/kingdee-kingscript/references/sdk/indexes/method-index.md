# 按目标声明查方法

按[方法名](methods-by-name.md)、[常用场景](methods-hot.md)或[生命周期](methods-lifecycle.md)定位候选。这里的次数来自[历史统计](../manifests/summary.json)。仓库不分发原始方法明细，按项目实际声明查签名。

## 直接查询

在本 Skill 根目录运行。将 `<SDK>` 换成项目中包含 `@cosmic` 的目录，例如工程自己的 `script_modules`。先从工程导入或[类型查询](../manifests/index.md)定位模块。导出文件常只包含别名，方法签名通常在模块的 `index.d.ts`。

```sh
uv run --no-project --script scripts/sdk-method.py "<SDK>/@cosmic/bos-core/index.d.ts" afterBindData
uv run --no-project --script scripts/sdk-method.py "<SDK>/@cosmic/bos-core/index.d.ts" showConfirm --owner kd.bos.form.IFormView
```

`uv` 按[脚本内固定版本](../../../scripts/sdk-method.py)隔离安装解析器并复用。已有这些依赖的 Python 3.10+ 也可直接执行。

```sh
python3 scripts/sdk-method.py "<SDK>/@cosmic/bos-core/index.d.ts" queryOne --owner QueryServiceHelper
```

- 按方法名精确匹配，构造签名用 `new`。JSON 数组依源文件顺序保留全部重载和原声明类型，同名类可用全名筛选。退出码 0 表示命中，1 表示该文件未找到，2 表示参数、依赖、文件或语法错误。
- 需要保存查询结果时，将成功查询的标准输出另存到工作区，例如 `methods.json`，并记下模块和目标版本。结果仅覆盖这次查询，不替代全量清单或类型检查。
- 只查指定文件中类或接口的直接声明。例中 `IFormPlugin$` 和 `AfterBindDataListener$` 的同名事件参数不同。找不到继承方法时去掉 `--owner`，沿目标别名、交叉类型和基类核对其他模块。命中同名方法不能证明接收者可调用。
