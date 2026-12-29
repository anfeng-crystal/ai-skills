---
name: kingdee-custom-control
description: "开发、修复或交付苍穹独立 KDApi 控件，核对方案 ID、生命周期、构建和 ZIP。按约定端别测试，双端共用时两端都测。页面调用已有控件用 kingdee-frontend-script。"
---

# Kingdee KDApi Controls

> Cross-platform Agent Skill · 从本 Skill 根运行，使用 Python 3 和 Node.js 标准库，路径按 UTF-8 处理。Windows 可用 `py -3`。

## 触发条件与交付模式

只有交付控件本体才进入工程构建。先核对原生控件的属性、布局和规则。普通样式、间距或显隐能直接配置时沿用原控件。仅查配置、源码或现有 ZIP 时只读。页面 `invoke/onCustomMsgEvent` 用 `kingdee-frontend-script`。服务端 `customEvent`、`CustomControl.setData` 按语言用 `kingdee-cosmic` 或 `kingdee-kingscript`。表单、控件 key、方案、领域和模块查 `kingdee-metadata-analyzer`。

| 任务 | 完成条件 |
|---|---|
| `author` 新建或修复 | 源码校验和本地单元测试通过。 |
| `release` 本地交付 | 单测、构建和包校验通过，交付 ZIP、可复算 SHA-256 与清单。 |
| `deploy-approved` 平台安装 | 环境、页面、方案、动作和回滚方案获批后上传绑定，在目标版本与目标端验收。 |

按约定端别和工程实际入口验证。双端共用时两端都测，单端任务不新建另一端入口。核对标识和通信合同，不猜方案 ID。复用工程和指定技术栈，修复时不重新初始化。React、Vue 和外部构建按[框架接入](references/framework-projects.md)核对入口和锁定依赖，框架测试与构建仅证明对应环节。

## 版本依据与实现流程

查工程依赖、非敏感版本配置和已有证据。接口查目标 KDApi、模板或同版官方文档，服务端签名查 `kingdee-sdk-helper`。冲突时保留用户目标并说明差异，只暂停依赖未确认接口的工作。仍缺关键依据才问。

- 版本未知可用 `--platform-version unknown` 生成经典候选并完成本地 release。保留 `platformEvidence.profileStatus=candidate`，不承诺兼容或可部署。`verified` 需实际版本、来源和核验时间，脚本只能检查声明。
- 按[运行合同](references/runtime-contract.md)选生命周期。经典用 `init/update`。仅核实 7.0.4+ 且需新版时显式选 `modern-kdapi-v7.0.4`，保留 `init` 和所需新钩子，移除旧 `update`。仅知 7.0 不推定支持 7.0.4+ 钩子或 8.0.1 接口。平台销毁入口为 `destoryed`，只用 `destroyed` 需目标依据。
- 核实 `controlId == platform.schemeId == KDApi.register` 的注册 ID。页面调用用控件 key。按需约定事件名、请求和响应 JSON、空值、失败与重试幂等，前后端共用样例。移除多余演示事件与字段，同步 `features` 和测试。
- DOM 限于实例的 `model.dom`。增量更新保留未传的数据或锁定状态，显式清空按合同处理。异步模板和事件回调都先核实仍属当前实例，销毁或重建后旧回调失效。就绪时应用最新状态，交互时重查锁定，锁定时只更新展示。区分展示值、是否发送和实际消息体，后者按事件合同核实。验证监听、定时器和组件已释放。核对第三方依赖版本、许可、完整性和 CSP。

## 本地命令按任务选用

适用于 `cosmic-control.json` 工程。替换尖括号占位符，含空格路径保留引号。仅新建、未指定框架且原生模板适用时在空目录或新路径初始化。命令省略目标只选 PC，双端须显式指定。

```bash
python3 scripts/custom_control.py init --project "<project>" --control-id "<id>" --display-name "<name>" --domain "<domain>" --module "<module>" --platform-version "<version>" --targets pc,mobile
```

按对象选只读检查。仅受托修复且已核实 `controlId` 时给源码校验加 `--fix`，复核方案 ID 或唯一注册字面量的差异。单验 ZIP 不重建，也不比对外部清单摘要。

```bash
python3 scripts/custom_control.py validate --project "<project>"
python3 scripts/custom_control.py verify-package --project "<project>" --archive "<zip>"
```

开发时校验源码并运行 `test`，只构建用 `build`。完整交付直接用 `release`，含源码检查、测试、构建、打包和复验。先核对将清空的构建目录。外部测试或构建先审查命令数组，再加 `--run-command`。同名产物先核版本和内容，无覆盖授权不用 `--replace`。

```bash
python3 scripts/custom_control.py test --project "<project>"
python3 scripts/custom_control.py build --project "<project>"
python3 scripts/custom_control.py release --project "<project>" --output-dir "<release-dir>"
```

## 交付门禁与输出

按[交付合同](references/delivery-contract.md)比对 ZIP 实算摘要、摘要文件、清单及命令输出，核对安装和回滚。内置候选 ZIP 根直接含 `index.js`，改布局须有目标版本依据。排除工程源码目录、测试、配置、凭据、内部地址、宿主绝对路径、source map 与缓存。无平台授权只交本地结果。生产仅接收开发或测试已验证的不可变包，不在生产改元数据或做更新类测试。

预览、多语言与运行见[验证合同](references/testing-contract.md)。获批后由 `kingdee-testing` 在实际页面验证加载、更新、通信、销毁和回滚。简体中文说明模式、结论、标识与版本依据、改动、回滚条件和残留风险，有包则附路径和摘要。按端区分本地模拟与平台实测，用 `pass/fail/blocked/not-run` 分别标记 `platformInstall`、`runtimeVerification` 及各项检查。
