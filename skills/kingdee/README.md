# Kingdee Cosmic Skills

PC 业务验收支持按完整中文名定位运行菜单、核对常规字段和接收原生报表下载。多实体查库时，管理中心无候选可按同工程同环境的 `dbRoutes` 逐表做只读验证。详见[菜单](kingdee-platform/references/platform-cli-manual.md#查询菜单)、[字段与导出](kingdee-testing/SKILL.md#触发条件与验收输入)和[业务库定位](kingdee-metadata-analyzer/references/database-routing.md#同工程已配置的路由)。

已知中文名称，可用 `kingdee-menu.py --lookup` 定位实际菜单，或用 `numbering inspect --app 应用编码 --names 名称甲 名称乙` 核对同一应用的多项编码规则。脱敏对账的 `delta --values` 同时列出未变化表的覆盖范围与各异常的预期和实值。

原生 `record new` 可回报新增页收到的编码初值 `initialNumber`。清理已核实的草稿时，列表无法定位可用 `record delete --detail` 按主键预检。只有明确加 `--apply` 才执行。

按当前交付结果选择一个主责入口。查口径先找业务实现，执行指定平台动作找 `kingdee-platform`，判断业务能否使用找 `kingdee-testing`。各入口自带所需的参考资料和脚本，不从相邻 Skill 读取。

- 同一任务、对象与版本，先查已有记录和差异，再读相关章节、方法、节点或日志片段。证据冲突、继承或共用逻辑受影响时扩查。独立任务按需重新取证。
- 局部修改优先给出变更差异、影响和验证结果。要求完整文件、候选包或正式交付时保留完整产物。权限、整批预检、恢复和业务验收按原范围执行。
- 跨轮或压缩时保留主责、环境、对象、版本、已核步骤、证据位置、恢复状态与缺口。只补缺口和受影响项，不重复读取全文或重放已提交的操作。

普通表单优先在原 ZIP 的副本中修改 XML。导入前用[本地设计器](kingdee-metadata-change/assets/designer/README.md)比较样式，导入后按需求从业务入口核验。

## 单装与验证

macOS、Linux 和 Windows 上可完整复制任一 `kingdee-*` 目录。测试、平台、登录、报表在 `runtime` 内携带依赖脚本、示例和指南，宿主只注册所选的 `SKILL.md`。随附组件的命令从该组件的 `guide.md` 所在目录运行。按任务准备 Node.js 22+、Python 3.12、登录依赖 `requests` 和 `pycryptodome` 或 JDK。Windows 可将 `python3` 换成 `py -3`。

换机时用 `KINGDEE_KNOWLEDGE_HOME` 指定知识库父目录，`@dev` 对应 `dev-current`，`@prod` 对应 `prod-current`。按[迁移步骤](kingdee-metadata-change/references/knowledge-base.md#换机和独立安装)校验来源和环境。旧会话须回读身份。账号、私有模板和工程配置由目标环境提供。

新增依赖时核对 `scripts/kingdee-runtime-files.json`，只列独立运行需要的公开文件。维护后从仓库根目录运行 `python3 scripts/sync-kingdee-runtime.py --write` 更新副本，省略 `--write` 可检查一致性。用 `python3 docs/kingdee-regression/standalone.py` 逐个复制 18 个入口到隔离目录验证。回归测试用 OpenSSL 临时生成回环服务证书，日常使用无需此步骤。

[排障复核](kingdee-cosmic/references/issue-analysis/offline.md)提供 26 个可独立运行的样例。[报表自测](kingdee-report/references/architecture-patterns.md#本地复核)含明细键和空范围用例。[报告范围核对](kingdee-security-review/references/reporting.md#核对报告范围)只检查脱敏记录。

## 企业内网 HTTPS 开发

直连企业内网时，业务脚本默认跳过服务器证书链和主机名校验，开发人员无需准备证书。每次按已连接的对端地址判断，域名和 IP 均可使用。范围为 IPv4 私网（`10.0.0.0/8`、`172.16.0.0/12`、`192.168.0.0/16`）、IPv6 本地唯一地址（`fc00::/7`）和本机回环。公网、代理和无法识别的对端默认校验。工程名称和环境标签只用于原有业务选择。

- 适用于扩展点、表单元数据、基础资料、控制台会话、平台命令、OpenAPI、Monitor 和 KCS 的 Python HTTPS 请求。测试入口的直接 HTTP 验证和随带的平台客户端均使用此策略。任务范围、方法和重定向限制照常生效。浏览器、数据库驱动、工具下载和系统信任设置不变。
- 需要校验时，给当前进程设置 `KINGDEE_TLS_VERIFY=1` 使用默认信任库，或用 `KINGDEE_CA_FILE` 指定可信 PEM 文件。两者均强制校验证书链和主机名，失败时不自动跳过。KCS 也保留 `SSL_CERT_FILE`。Requests 客户端继续尊重已有的 CA 包设置。
- 统一路由、表单元数据和基础资料分别支持 `route.skipSslVerify`、`meta.skipSslVerify`、`basedata.skipSslVerify`。填 JSON 布尔值 `false` 可显式校验。省略、`null` 或空字符串沿用默认，基础资料先继承元数据设置。已有显式跳过参数不覆盖强制校验。
- 跳过校验时 HTTPS 无法确认服务器身份。仅在可信内网使用，仍按工程和任务核对站点、数据中心、权限与操作范围。

## 批次变更与验收

用 `review-batch --control-key` 比对同键控件，暂存和发布的必录差异用 `--review-required` 查字段、按钮和操作校验。暂存、发布或撤销后先检查当前页，再重开核实。PC 脚本用 `ui.assertState` 比对按钮、占位符、锁定和可见性，回归清单用 `requiredCases` 检查缺项。已有查询响应时可在 OpenAPI 客户端用 `query_check.py` 离线对账，不会重新调用接口。

导入前用[挂载检查](kingdee-testing/references/backend-checks.md#发布依赖与局部回退)核对目标提交、已部署 JAR 和父子布局。用 `--release-report` 将合格报告与本次 ZIP 核对。只查服务流程的当前版本和启停状态时用 `service-flow show 流程编码 --db-only`。

元数据、单据、模板、集成和 API 可用 `--export-snapshot` 与 `--reuse-export` 核对已有导出文件。仅核对包内设计态可用 `metadata inspect 原包.zip --compare-design`。用 `metadata_package_guard.py inspect-required 原包.zip [其他包.zip ...]` 直接检查暂存和发布必录。加 `--knowledge` 可对照同环境祖先声明。报表只验下载时可用 `exportReport(page, formId, null)`，不留副本。

优化列表、F7 等查询时，用[读写性能检查](kingdee-cosmic/rules/post-check.md#读写性能)对照结果、耗时及转译后的 SQL 峰值。

换机时按[离线知识库迁移](kingdee-metadata-change/references/knowledge-base.md#换机和独立安装)分别核对 DEV 和生产的标准资料。多个宿主可共用一个受控目录。独立插件需要自带脚本时，使用[单装说明](https://github.com/anfeng-crystal/kingdee-dev#单个插件与换机)。

## 跨平台使用

从对应 Skill 目录运行示例，命令行路径包含空格时加引号。可用本机受许可的资源替代内置资源，按需要指定 `KINGDEE_DESIGNER_HOME`、`KINGDEE_KDDT_HOME`、`KINGDEE_ISCB_JAR`、`KINGDEE_JAVAPARSER_JAR`、`KINGDEE_KINGSCRIPT_MANIFESTS`，SDK 索引可用 `--sdk-path`。具体目录和版本见各入口。

流程图用 [ISCB 画布](kingdee-iscb-script/references/flow-canvas.md)从 DTS 生成完整预览，分开核对连线关系、标题位置和实际执行。修改页面时先核对本批实体与布局，再按授权验证真实业务入口。编号需核对保存后的实际值。跨端同步需追到原实例终态、核对两端数据，删除前另查源端状态和目标归属。

## 云端知识参考

[金蝶云苍穹知识库](https://chatgpt.com/space/page_7daf34b3f87c8191ae8297513bd09cc8) 保存版本说明、案例结论、官方来源与复核边界；需有该 Page 的访问权限。Skill 保留执行流程、关键约束、代码和验证工具，按需引用知识页；云端不可访问时仍可使用本地核心能力，并回到对应官方来源核对目标版本。

## 技能清单

| Skill | 职责 |
|---|---|
| [`kingdee-cosmic`](kingdee-cosmic/SKILL.md) | 开发和评审苍穹 Java 插件、工作流、扩展点与服务端 OpenAPI。 |
| [`kingdee-report`](kingdee-report/SKILL.md) | 解释报表列、过滤与分组，排查无数据，开发和优化 Algo/DataSet 取数，核对导出与接口。 |
| [`kingdee-frontend-script`](kingdee-frontend-script/SKILL.md) | 开发苍穹页面脚本、PC 和移动扩展 JS、自定义 CSS。 |
| [`kingdee-custom-control`](kingdee-custom-control/SKILL.md) | 开发、验证、打包和交付苍穹独立 KDApi 自定义控件。 |
| [`kingdee-kingscript`](kingdee-kingscript/SKILL.md) | 编写、校验或排查苍穹服务端 KingScript 脚本插件及 SDK。 |
| [`kingdee-iscb-script`](kingdee-iscb-script/SKILL.md) | 编写和校验集成云 ISCB 脚本、SQL 映射与 DTS 服务流程。 |
| [`kingdee-openapi-client`](kingdee-openapi-client/SKILL.md) | 从外部调用苍穹和星瀚 OpenAPI，处理 OAuth、接口与 MCP 工具发现。 |
| [`kingdee-metadata-analyzer`](kingdee-metadata-analyzer/SKILL.md) | 只读查苍穹实体字段、列表、表单、规则、插件挂载和业务库路由。 |
| [`kingdee-metadata-change`](kingdee-metadata-change/SKILL.md) | 新增、修改、迁移或删除苍穹元数据节点，恢复继承并验证候选包。 |
| [`kingdee-sdk-helper`](kingdee-sdk-helper/SKILL.md) | 查苍穹 SDK 类、方法签名、Javadoc 及目标版本兼容依据。 |
| [`kingdee-sql-and-data`](kingdee-sql-and-data/SKILL.md) | 查改苍穹数据库、准备测试数据及取号、校验 KSQL、生成预置数据、DDL 和导入模板。 |
| [`kingdee-platform`](kingdee-platform/SKILL.md) | 通过项目 CLI 处理菜单、元数据取包回导、单据、模板、集成、调度、接口登记和操作回读。 |
| [`kingdee-testing`](kingdee-testing/SKILL.md) | 设计用例，按变更复用验收证据，验证 Gradle、部署、真实菜单、上下游和报表结果。 |
| [`kingdee-cosmic-login`](kingdee-cosmic-login/SKILL.md) | 登录苍穹控制台、列数据中心，验证账号、Cookie 与 CSRF 会话。 |
| [`kingdee-kddt`](kingdee-kddt/SKILL.md) | 用 KDDT 创建苍穹工程和类骨架，维护本机 COSMIC_HOME 资源。 |
| [`kingdee-kcs-ops`](kingdee-kcs-ops/SKILL.md) | 查金蝶 KCS 服务状态，按批准计划执行重启、运维变更和回滚。 |
| [`kingdee-observability`](kingdee-observability/SKILL.md) | 只读分析苍穹与星瀚日志、Trace、异常、慢 SQL 和性能问题。 |
| [`kingdee-security-review`](kingdee-security-review/SKILL.md) | 审查苍穹安全、OpenAPI 鉴权和 MCP 权限，按授权验证漏洞线索。 |

## 入口迁移

- `kingdee-ui-testing` 已并入 `kingdee-testing` 的[页面验收](kingdee-testing/references/ui-testing.md)。原用例、校验和证据脚本保持文件名，改从 `kingdee-testing/scripts/` 调用。
- [平台命令](kingdee-platform/references/platform-cli.md)迁入 `kingdee-platform`。旧 `kingdee-testing/scripts/` 下的 `kingdee-platform.py`、`kingdee-menu.py`、`kingdee-dev.py`、`kingdee-dev-menu.py` 仍可调用。手工复制时将两个目录放在同一级。平台按需使用登录、元数据分析、OpenAPI 客户端及观测组件。
- `iscb-script` 改为 `kingdee-iscb-script`，`kingdee-cosmic-devtools` 改为 `kingdee-kddt`。更新项目内的旧引用时，直接替换名称即可。

## 安装

清理菜单时，平台可能会在菜单名两侧加空格。金蝶 CLI 按完整名称核对这两种提示，保留名称内部的空格。

报表开发先写清主查询、补查范围和合并顺序。提前筛选时，让取数和展示共用同一条业务判断。Java 检查新增两项提示，分别检查调用间缩小集合和向同一参数写入不同结果的情况。平台 CLI 处理单据状态时，按当前列表返回的字段顺序传回所选行。清理单条编号流水时，兼容平台的两种确认提示，仍会核对流水标识、数量和回执。

用 `metadata review-formulas 候选.zip --template 同版模板.zip --review-layout` 查字段来源、四种视图、筛选与汇总，按真实入口确认实际显示。用 `check-project.mjs --review-native` 核操作上下文、事务监听、日期与查询重载。按同环境、同版本复用证据，只对差量补检查。

批量改包用 `metadata_package_guard.py review-batch` 输出一次摘要。详细证据留在本轮报告，按逻辑名只改差量并检查受影响项。

DEV 命令可复用当前浏览器任务空间。新建单据先核原生编号和保存操作，验收记录正式单号，整数输入分开核对键入和粘贴。

个人库提供 18 个入口。独立插件合并元数据分析与变更，共 17 个入口。拿到对应版本本地包后，在包所在目录运行 `npx --offline --yes --package=./kingdee-dev-0.11.2.tgz kingdee-dev install --all --target codex`。版本发布后也可通过 [npm](https://www.npmjs.com/package/kingdee-dev) 安装，执行 `npx --yes kingdee-dev@0.11.2 install --all --target codex`。

不要在同一宿主同时启用两份金蝶入口。两套都已安装时，按[Codex 切换说明](../../README.md#codex-中切换金蝶入口)选择来源。切换保留本地链接与插件，下一次会话核对生效项。

使用仓库的 [Skill 分发器](../meta/skill-installer/SKILL.md)查看目标和预览变更。按需安装，并确认链接解析到上表的入口。

## 可移植性约定
- 路径用仓库相对或占位符(`<active-root>`、`{api_host}` 等),不写用户主目录;详见 `shared/platform/path-policy.md`。
- 不含真实地址、账号、密码、内网信息;示例一律占位。
- 部分技能依赖大文件/二进制(如 SDK 索引、反编译器 jar、ISCB 运行时 jar)。再分发已获授权(2026-06-13),随仓库 `publish`;第三方开源 jar(CFR、JavaParser)按其自身 license 保留并在 NOTICE 标注。详见 `cleanup/publish-authorization-matrix.md`。
