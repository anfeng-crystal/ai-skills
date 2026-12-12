---
name: kingdee-custom-control
description: "开发、修复和交付苍穹独立 KDApi 自定义控件，核对方案 ID、生命周期、双端测试与 ZIP。仅从页面调用现有控件时用 kingdee-frontend-script。"
---

# Kingdee KDApi Controls

> Cross-platform Agent Skill · 从本 Skill 根使用 Python 3 和 Node.js 标准库，工程与资源路径按 UTF-8 处理。Windows 可用 `py -3`。

## 触发条件与交付模式

只查配置、源码或现有 ZIP 时做只读检查。只写页面 `invoke/onCustomMsgEvent` 用 `kingdee-frontend-script`。服务端 `customEvent`、`CustomControl.setData` 分别交 Java 的 `kingdee-cosmic` 或 KingScript 的 `kingdee-kingscript`。需要查表单、控件 key、方案、领域或模块时用 `kingdee-metadata-analyzer`。

| 任务 | 完成条件 |
|---|---|
| `author` 新建或修复 | 源码校验和本地单元测试通过。 |
| `release` 本地交付 | 单测、构建、包内校验通过，交付 ZIP、可复算 SHA-256 与清单。 |
| `deploy-approved` 平台安装 | 精确环境、页面、方案、动作和回滚方案已获批准，上传绑定后在目标版本与目标端验收。 |

独立控件默认覆盖 PC 和移动端，只有用户明确限定才缩小范围。按本次任务核实标识与通信合同，不猜方案 ID。沿用已有工程及指定技术栈。React、Vue 和外部构建按[框架接入](references/framework-projects.md)核对真实入口与锁定依赖，修复时不重新初始化。框架原生测试与构建成功只证明相应环节。

## 版本依据与实现流程

先查项目依赖、非敏感版本配置和已有目标证据。实现平台接口前核对目标 KDApi、模板或对应版本官方文档，服务端签名用 `kingdee-sdk-helper`。若用户指定的版本与证据冲突，指出冲突并保留原目标。接口已获目标声明证实时可继续，仍缺关键依据才问。只暂停依赖未知接口的实现或验证。

- 版本未知可用 `--platform-version unknown` 生成经典候选并完成本地 release。保持 `platformEvidence.profileStatus=candidate`，不可据此承诺兼容或可部署。声称 `verified` 须有实际版本、来源和核验时间，脚本只能检查声明。
- 开发或修复时查[运行合同](references/runtime-contract.md)。经典用 `init/update`。仅在已核实 7.0.4+ 且需要新版生命周期时，显式选 `modern-kdapi-v7.0.4`，保留 `init` 和所需新钩子，移除旧 `update`。仅知 7.0 无法推定 7.0.4+ 钩子或 8.0.1 接口。官方销毁入口为 `destoryed`，只用 `destroyed` 需目标依据。
- 确认 `controlId == platform.schemeId == KDApi.register` 的注册 ID。页面调用用控件 key。按需约定事件名、请求和响应 JSON、空值、失败与重试幂等，前后端测试共用样例。移除不用的模板演示事件与字段，同步 `features` 和测试。
- DOM 限定在实例的 `model.dom`。锁定更新保留当前数据，显式清空按业务约定处理。验证异步就绪、销毁后迟到回调、重复挂载与监听、定时器、组件的释放。第三方依赖核对版本、许可、完整性及 CSP。

## 本地命令按任务选用

以下命令适用于满足 `cosmic-control.json` 合同的工程。替换尖括号占位符，路径含空格时保留引号。仅新建、未指定框架且原生模板能满足需求时，在不存在或为空的目录初始化。脚本省略目标会只选 PC，双端须显式传入。

```bash
python3 scripts/custom_control.py init --project "<project>" --control-id "<id>" --display-name "<name>" --domain "<domain>" --module "<module>" --platform-version "<version>" --targets pc,mobile
```

只读检查按对象选一条。仅在受托修复且配置 `controlId` 已核实时，才给源码校验加 `--fix`，检查方案 ID 或唯一注册字面量的修改差异。单独验 ZIP 不会重建，也不会比对外部清单的摘要。

```bash
python3 scripts/custom_control.py validate --project "<project>"
python3 scripts/custom_control.py verify-package --project "<project>" --archive "<zip>"
```

开发时校验源码并运行 `test`，只需构建才单跑 `build`。完整交付直接运行 `release`，它已串联源码检查、测试、构建、打包和复验。先核对会清空的构建目录，外部测试或构建须审查命令数组后在所选命令加 `--run-command`。同名产物存在时先核对版本与内容，无覆盖授权不加 `--replace`。

```bash
python3 scripts/custom_control.py test --project "<project>"
python3 scripts/custom_control.py build --project "<project>"
python3 scripts/custom_control.py release --project "<project>" --output-dir "<release-dir>"
```

## 交付门禁与输出

按[交付合同](references/delivery-contract.md)核对三件产物、包内容、安装和回滚。内置候选 ZIP 根直接含 `index.js`，更改布局须有目标版本依据。排除工程源码目录、测试、配置、凭据、内部地址、宿主绝对路径、source map 与缓存。无平台授权只交付本地结果。生产仅接收开发或测试已验证的不可变包，不在生产修改元数据或做更新类测试。

预览、多语言和运行验收按[验证合同](references/testing-contract.md)。获批后由 `kingdee-testing` 验证实际页面加载、更新、通信、销毁和回滚。分端报告本地模拟与平台实测。简体中文交付模式与结论、标识和版本证据、实际变更及各项检查状态，有包则附路径和摘要。区分 `pass/fail/blocked/not-run`，未安装和未运行分别标记 `platformInstall`、`runtimeVerification`，说明回滚条件和残留风险。
