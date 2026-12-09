# Kingdee Cosmic Skills

按任务选择入口。已有环境、元数据和验收证据可复用时直接继续，具体命令和验证规则按需查看。

## 云端知识参考

[金蝶云苍穹知识库](https://chatgpt.com/space/page_7daf34b3f87c8191ae8297513bd09cc8) 保存版本说明、案例结论、官方来源与复核边界；需有该 Page 的访问权限。Skill 保留执行流程、关键约束、代码和验证工具，按需引用知识页；云端不可访问时仍可使用本地核心能力，并回到对应官方来源核对目标版本。

## 技能清单

| Skill | 职责 |
|---|---|
| [`kingdee-cosmic`](kingdee-cosmic/SKILL.md) | 开发和评审苍穹 Java 插件、工作流、扩展点与服务端 OpenAPI。 |
| [`kingdee-report`](kingdee-report/SKILL.md) | 开发苍穹报表取数、Algo/DataSet 流水线，核对报表与接口结果。 |
| [`kingdee-frontend-script`](kingdee-frontend-script/SKILL.md) | 开发苍穹页面脚本、PC 和移动扩展 JS、自定义 CSS。 |
| [`kingdee-custom-control`](kingdee-custom-control/SKILL.md) | 开发、验证、打包和交付苍穹独立 KDApi 自定义控件。 |
| [`kingdee-kingscript`](kingdee-kingscript/SKILL.md) | 编写、校验或排查苍穹服务端 KingScript 脚本插件及 SDK。 |
| [`kingdee-iscb-script`](kingdee-iscb-script/SKILL.md) | 编写和校验集成云 ISCB 脚本、SQL 映射与 DTS 服务流程。 |
| [`kingdee-openapi-client`](kingdee-openapi-client/SKILL.md) | 从外部调用苍穹和星瀚 OpenAPI，处理 OAuth、接口与 MCP 工具发现。 |
| [`kingdee-metadata-analyzer`](kingdee-metadata-analyzer/SKILL.md) | 只读查苍穹实体字段、列表、表单、规则、插件挂载和业务库路由。 |
| [`kingdee-metadata-change`](kingdee-metadata-change/SKILL.md) | 新增、修改、迁移或删除苍穹元数据节点，恢复继承并验证候选包。 |
| [`kingdee-sdk-helper`](kingdee-sdk-helper/SKILL.md) | 查苍穹 SDK 类、方法签名、Javadoc 及目标版本兼容依据。 |
| [`kingdee-sql-and-data`](kingdee-sql-and-data/SKILL.md) | 查改苍穹数据库、准备测试数据及取号、校验 KSQL、生成预置数据、DDL 和导入模板。 |
| [`kingdee-testing`](kingdee-testing/SKILL.md) | 执行苍穹插件、接口、页面和本地启动测试，或用 CLI 查菜单、导入导出、操作集成云和调度。 |
| [`kingdee-cosmic-login`](kingdee-cosmic-login/SKILL.md) | 登录苍穹控制台、列数据中心，验证账号、Cookie 与 CSRF 会话。 |
| [`kingdee-kddt`](kingdee-kddt/SKILL.md) | 用 KDDT 创建苍穹工程和类骨架，维护本机 COSMIC_HOME 资源。 |
| [`kingdee-kcs-ops`](kingdee-kcs-ops/SKILL.md) | 查金蝶 KCS 服务状态，按批准计划执行重启、运维变更和回滚。 |
| [`kingdee-observability`](kingdee-observability/SKILL.md) | 只读分析苍穹与星瀚日志、Trace、异常、慢 SQL 和性能问题。 |
| [`kingdee-security-review`](kingdee-security-review/SKILL.md) | 审查苍穹安全、OpenAPI 鉴权和 MCP 权限，按授权验证漏洞线索。 |

## 入口迁移

- `kingdee-ui-testing` 已并入 `kingdee-testing` 的[页面验收](kingdee-testing/references/ui-testing.md)。原用例、校验和证据脚本保持文件名，改从 `kingdee-testing/scripts/` 调用。插件测试和[平台命令](kingdee-testing/references/platform-cli.md)沿用原路径。
- `iscb-script` 改为 `kingdee-iscb-script`，`kingdee-cosmic-devtools` 改为 `kingdee-kddt`。更新项目内的旧引用时，直接替换名称即可。

## 安装

使用仓库的 [Skill 分发器](../meta/skill-installer/SKILL.md)查看目标和预览变更。按需安装，并确认链接解析到上表的入口。

## 可移植性约定
- 路径用仓库相对或占位符(`<active-root>`、`{api_host}` 等),不写用户主目录;详见 `shared/platform/path-policy.md`。
- 不含真实地址、账号、密码、内网信息;示例一律占位。
- 部分技能依赖大文件/二进制(如 SDK 索引、反编译器 jar、ISCB 运行时 jar)。再分发已获授权(2026-06-13),随仓库 `publish`;第三方开源 jar(CFR、JavaParser)按其自身 license 保留并在 NOTICE 标注。详见 `cleanup/publish-authorization-matrix.md`。
