---
name: skill-installer
description: "本地 Skill 入库、跨宿主同步、迁移、移除托管链接、分发审计及 Hermes 接入。仅下载 Codex 精选或 GitHub Skill 用系统同名入口。"
license: MIT
metadata:
  author: "anfeng"
  version: "0.3.1"
  tags: "skills, symlink, sync, distribution"
---

# 本地 Skill 分发

> Cross-platform Agent Skill: 用包内 Node CLI 区分源目录写入、宿主链接和实际验证结果。

## 触发与分发契约

改正文先看宿主加载路径。指向源的链接通常无需重装，独立副本、插件缓存和打包清单要核对是否包含更新。第三方安全审查用 `skill-vetter`。只列举或下载 Codex 精选、GitHub Skill 时使用系统安装器。明确要纳入本地统一源时用本包，先确认来源与目标，勿混用两个同名入口的参数。

## 执行流程

1. 读[入口与目标](references/commands-and-targets.md)确定分类根、检出根、宿主和实际目录。只用支持的工具名，检查 `targetDirs` 覆盖。Hermes 同名入口、`external_dirs` 或重复安装疑问见 [Hermes 排障](references/hermes.md)。
2. 链接审计用包内 `bin/skill-installer.mjs` 加 `--dry-run --json`，指定用户要求的 `--skill`、`--tool`。根 `install.mjs` 默认写入。组合入口的预览只打印命令。只读检查上游也要加 `--dry-run`，`update` 省略它就会写入。
3. 安装、同步、移除、迁移、更新、拉取各按用户请求或已批准方案执行。全量或未限定 Skill、迁移根级目录、遇到冲突或显式 Hermes 缺配置时先说明影响范围。核对预览中的全部变更是否仅涉及获准目标和动作。确认无冲突后保持相同选择范围再应用。单装核对运行依赖，全量检查同名冲突。预览结果只能说明计划。不要把一次同步授权扩展到拉取、清源或覆盖。

## 冲突与失败恢复

- `already_linked`、`managed_via_external_dir` 通过。`optional_host_unavailable` 是全量审计的跳过项。`planned` 或 `ready_to_migrate` 仍需核对计划。`needs_review` 只留在 `incoming`，审核归类后再分发。
- 缺源、无效目标、重名、`target_exists`、真实目录、外部链接、Hermes 遮挡或缺少配置时，保留现场并指出精确冲突。仅对可独立选择且已获授权的目标继续。共享前置条件失效或命令整批阻塞时，不拆分规避。
- 只替换已核对的旧托管布局或同源别名链接。全量同步可清理指向当前源内部的托管断链 `orphan_link`。不递归清理未知文件或已被他人替换的目标。
- `installed_sync_incomplete`、`migrated_sync_incomplete`、`updated_sync_incomplete` 表明源已写入。保留成功项，冲突解除后只预览受影响的链接，核实计划再重试。复制、迁移、更新、历史写入异常或版本基线未知时，按[逐项恢复](references/operations.md)先查实际落地状态，再决定是否重试。

## 验证与输出

应用后按原范围重新审计，检查实际源文件、链接指向及 Hermes 配置。按目标用简体中文报告源和宿主路径、预览摘要、实际命令、写入与回读结果。区分已同步、待应用、跳过和阻塞。
