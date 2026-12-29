# 配置与环境

## 定位输入

从当前目录向上定位项目根。优先目标环境显式配置，其次同项目通用配置；项目索引为 `${AI_KNOWLEDGE_ROOT}/kingdee/cosmic/projects/config-table.md` 的 `ok-cosmic 配置` 列。其它环境配置仅作对照。

| 输入 | 来源与用途 |
|---|---|
| 元数据库 | `metadataAnalyzer.database`，用于实体和页面设计；不是业务库或管理中心库 |
| 数据中心 | 当前任务明确 ID 优先，其次同环境项目/登录配置的 `accountId`，缺失才按元数据库映射反查 |
| 管理中心、业务库 | 按 [业务库定位](database-routing.md) 从现有入口和路由配置确定 |
| 凭据 | 复用当前环境配置，按下文顺序解析；不为查询迁移或另建凭据 |

数据中心仅在业务路由查询中需要。路由入口自动查找项目及子模块的 `login-<env>.properties`，可用 `--login-config` 指定其它已知路径，或用 `--datacenter-id` 传入任务明确值；已有值无需复制到元数据配置。候选不唯一时补配置来源，不能任取第一条。

## metadataAnalyzer 字段

| 字段 | 说明 |
|---|---|
| `enabled` | 是否允许连接与在线采集 |
| `envFiles` | 项目级 `.env` 文件列表，相对项目根目录 |
| `database.host/port/dbname/user` | PostgreSQL 元数据库连接 |
| `database.schema` | 元数据表所在 schema |
| `database.connectTimeoutSeconds` | 连接超时秒数 |
| `database.passwordEnv` | 密码环境变量名 |
| `database.envFiles` | 凭据专用 `.env` 列表，同名变量优先级低于项目级 `envFiles` |
| `database.password` | 仅兼容既有明文配置；不复制到新模板、报告或日志 |
| `workspace.projectRoot` | 二开源码根目录 |
| `jarLibPaths` | 服务端 JAR 搜索目录 |
| `decompiler.enabled/cfrJarPath` | CFR 开关及路径 |
| `output.reportDir` | 分析产物目录；默认使用系统缓存 |

快速查询和业务库定位只需对应的数据库连接与凭据。全量采集首次使用配置时运行 `check-config`，它还校验源码、JAR 和已启用的反编译资源。

## 密码解析

1. `passwordEnv` 指向的当前进程变量。
2. `metadataAnalyzer.envFiles`、`database.envFiles` 中同名变量。
3. 同名环境文件、配置目录 `.env`、项目根目录 `.env`。
4. 既有 `database.password`。

只输出来源类型。新配置优先用项目 `.env`；明文迁移属于配置写入，须有任务授权并保留备份与回滚。

## 运行与产物

- 查库时优先复用能导入 `psycopg2` 的解释器。缺件时按 `KINGDEE_METADATA_ANALYZER_VENV`、本目录已有的 `.venv`、用户目录下的 `.cache/kingdee-metadata/python-env` 顺序选位置，安装 `psycopg2-binary` 并继续原命令。目录非空且无可用虚拟环境时，保留原文件并使用其 `.metadata-recovery` 子目录。指定安装源用 `KINGDEE_METADATA_ANALYZER_PIP_INDEX_URLS`（逗号或分号分隔）或 `KINGDEE_METADATA_ANALYZER_PIP_INDEX_URL`。未指定时按默认源、内置镜像的顺序尝试。
- 快速查询在终端显示结果。`--fields` 另存 `scripts/.metadata_cache/<实体>.json`，用 `--cache-dir` 可指定目录。
- `analyze` 找到插件时返回 `__INVENTORY_PATH__` 和 `__OUTPUT_DIR__`。产物默认使用 `KINGDEE_METADATA_ANALYZER_OUTPUT_DIR` 或系统缓存，相对 `reportDir` 仅作历史产物线索。输出指向 Git 工作树时会重定向缓存，显式使用 `--allow-git-output` 或 `KINGDEE_METADATA_ANALYZER_ALLOW_GIT_OUTPUT=1` 可写入工作树。

## 快捷入口

POSIX 用 `python3`，Windows 用 `py -3`。`<skill-root>` 取宿主提供的实际安装目录。

查单项可用下列命令，其他选项及结果范围见[快速查询](../docs/quick-query-guide.md)。

```text
<python> <skill-root>/scripts/quick-query.py <entity> --fields --config <config>
```

插件及源码采集使用以下两个子命令。Bash 的 `scripts/run-metadata-analyzer.sh 实体标识` 也可启动 `analyze`。

```text
<python> <skill-root>/scripts/cosmic-metadata-analyzer.py check-config --config <config>
<python> <skill-root>/scripts/cosmic-metadata-analyzer.py analyze <entity> --config <config>
```
