---
name: kingdee-kddt
description: "用 KDDT 创建苍穹工程、模块及插件或服务骨架，查 COSMIC_HOME，下载、续传、应用或回滚本地资源。业务实现、构建部署和 KCS 操作除外。"
license: MIT
metadata:
  author: "anfeng"
  version: "1.0.0"
  tags: "kingdee, cosmic, kddt, scaffold, cosmic-home, resource-pack"
---

# Kingdee KDDT & Local Resources
> Cross-platform Agent Skill: use host-neutral paths and current project commands.

## 任务路由与工程输入

从本 Skill 根运行，使用 Python 3.9+ 标准库。工程或插件骨架生成后，由实际语言入口补业务行为。已有项目先用 `inspect` 查布局和配置来源。仅补模块或单类时沿用项目约定，不重建整套工程，也不连带升级运行资源。调试沿用原启动任务、环境与静态资源，不为绕过故障另建工程。

```bash
python scripts/kddt_devtools.py --help
python scripts/kddt_devtools.py inspect --project <工程根目录>
python scripts/kddt_devtools.py templates
```

Windows 可用 `py -3 scripts\kddt_devtools.py --help`。业务逻辑和运行诊断用 `kingdee-cosmic`，挂载与字段用 `kingdee-metadata-analyzer`，签名用 `kingdee-sdk-helper`。Gradle 构建、部署和页面验收沿用项目任务及 `kingdee-testing`。KCS 请求转 `kingdee-kcs-ops`，不代发。

## 工程与类骨架生成流程

- [模板映射](references/template-map.md)对应随包的 [KDDT 2.3.5-GA](assets/kddt/2.3.5-GA/)。工具版本、项目布局和苍穹运行版本分别确认。生成成功不证明目标 SDK 的类型、重载和依赖可用。沿用指定平台版本，未确认时只交候选骨架并列出缺口，不升级依赖。
- 新工程用 `create-project`。现有工程用 `add-module`，已有 `project_flag` 选 `*-2-sub.zip`，无标识选 `*-sub.zip` 并保持为空，未经迁移授权不补写。核对模块、`settings.gradle` 和调试依赖增量。
- 类骨架用 `create-plugin --kind inherit|extend|service`。保留同名文件和用户改动，明确授权覆盖后才用 `--force`。缺项且允许交互时可加 `--interactive`。查[参数与示例](README.md)。返回相对路径和未覆盖项，生成代码不写排查经过或临时路径。

## 本机资源更新与失败恢复

只审已有记录时，逐个目标判断任务停在哪一步、已完成的内容和允许的下一步。按提供的工具能力作答，实际调用再查对应版本的命令选项。

1. 按[资源协议和命令](references/env-update.md)核对目标归属、磁盘、写权限、占用、库与静态目录。CosmicStudio 托管目录归原管理器处理。已授权的独立目录可继续准备缓存、staging 和备份。权限、路径超出授权时只暂停相关写入。
2. 已有下载先按原任务核对状态、目标和清单。服务恢复后只读复核。仅当 `update.json` 返回 403、404 或本地文件缺失时可退到非空 `update.md5`。新下载用 `start`，只写缓存和 staging。中断查 `status`、前台错误或后台日志，并核实实际进程与锁。取消等到 `canceled`。仅下载中断、旧进程已退出、锁已释放且故障解除时，按原目标和 `job_id` 用 `resume` 复用校验通过的包。不重放仍在执行、已应用或应用结果不明的任务。
3. 核对包数、总量、摘要、ZIP 内容与目录平铺。嵌套包先列路径、SHA-1 和冲突清单，确认无冲突才修正。缺件、摘要异常或归属未明时保留原目标。先汇报新增、覆盖、同摘要跳过、版本替换、启动需保留项和隔离项。仅在已明确授权且审核过该任务后执行 `apply`，否则止于 staging。
4. 记录备份和实际变更，检查 `cosmic_libs_path`、项目 Gradle wrapper、debug/test 任务和本地登录页。应用中或失败时先核实已写入范围和备份可用性，再按授权恢复或 `rollback`。发现 `replaced-*` 不再自动回滚。生产包吸收、扩展点分组和隔离恢复按资源协议执行。

## 更新输出与交接

交付任务状态、清单和校验摘要、备份、隔离与回滚结果，区分下载、应用和启动验证。原始任务文件仅留本地。输出与日志隐去凭据、Cookie、账号、租户、数据中心、内部 URL、签名和敏感路径。
