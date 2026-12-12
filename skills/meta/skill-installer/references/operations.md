# 安装、迁移和更新的失败恢复

先检查逐项目标和实际写入。已完成源写入而宿主同步未完成时，保留独立成功的链接，检查 `syncVerification` 和 `syncError`。修复冲突后按[逐目标执行](commands-and-targets.md)仅重试链接。不要重新安装、迁移或下载已落地的源。

## 安装

复制失败返回 `install_incomplete` / `ok:false`，退出 `2`，不执行宿主同步。`installError` 提供失败阶段和稳定错误码；`sourceInstalled:false` 表示复制未完成，`applied:false` 不代表从未产生临时写入。`targetCreated` / `targetExists` 的 `null` 表示对应状态无法确认。

目标在计划后出现时返回 `target_exists`，保留目录、文件或断链。复制失败的清理仅对本次确认创建的文件执行 `unlink`、空目录执行 `rmdir`；外部新增、替换、修改或复制异常后归属不明的残留会保留。`cleanup.status` 为 `not_needed`、`removed` 或 `incomplete`。确认 `targetExists:false` 后可重试安装；目标仍在或未知时先核对 `cleanup.errors` 与精确路径，不递归删除。此恢复不保证文件系统事务或抵御检查与操作之间的恶意置换。

## 迁移

`migrate --apply` 完成移动后核对选定宿主链接；`migrated_sync_incomplete` 返回 `2` 并保留已移动的源和成功链接。按结果中的新 `targetRelativePath` 修复后只重试同步。零个根级候选时不执行链接同步；迁入 `incoming` 的对象保持待审核。

移动阶段失败返回 `migration_incomplete` / `ok:false`，退出 `2`；逐项 `migrated` 表示已确认移动、`failed` 表示该项操作失败、`planned` 表示尚未尝试，`migrationError` 保留阶段、稳定错误码和源/目标路径。保留已移目录，停止后续移动，仍同步已确认迁移且非 `incoming` 的子集；`synced` 只表示该子集的宿主同步结果，不代表整批迁移成功。迁移和宿主同步异常只记录稳定系统错误码与固定说明，不回显底层异常原文。失败操作不保证目录完全未变，`applied:false` 也不保证没有临时写入；重试前先核对失败项路径与已移项链接。

## 版本检查、更新和历史

用标准 HTTPS GitHub 仓库地址安装时，若包内没有 `.skill-meta.json`，`install --apply` 随源文件登记本次检出的分支、commit 和仓内目录。仓库根目录记作 `.`。已有元数据沿用原件。本地路径、含凭据的地址及其他不支持的来源不自动登记。预览不写入安装目录。安装后用 `--check-updates --skill <分类路径> --dry-run --json` 核对版本，`no_source` 表示没有可检查的来源。

`diff` 的获取/本地文件失败、`update` 的获取失败和 `--check-updates` 的检查失败返回 `2`；未记录上游或有效本地源仍是可识别的跳过/成功状态。`update --all` 保留检查失败证据，即使没有可更新项也不报告成功。`history` 文件不存在时返回空结果；其他读取错误返回 `1`，不伪装成空历史。

`--check-updates` 未指定 Skill 及 `update --all` 复用分发入口的源发现规则，覆盖根级和分类路径，默认排除隐藏目录和 `incoming/`。`update --sync` 沿用 `--home`、`--tool` 与配置选择目标，执行后重新核对链接；`updated_sync_incomplete` 返回 `2`，表示源已更新而宿主同步未完成。根据 `syncVerification` / `syncError` 修复目标，再用默认同步入口的 `--skill <分类路径> --tool <目标> --apply` 仅重试链接；`update --all` 也在汇总中保留该失败。

`update` / `diff` 先解析来源分支的 commit，再按该 commit 下载一次 `SKILL.md`；版本字段 `lastUpstreamHash` / `upstreamHash` / `toHash` 使用 commit。更新只替换 `SKILL.md`，不更新上游其他脚本或资源。无法解析 commit 或获取内容时返回失败并保留本地源；单项和全量 `update --dry-run` 不写源内容、元数据、历史或宿主链接。

缺少 `lastUpstreamHash` 时，检查返回 `baseline_unknown` 和已查询到的 `upstreamHash`，退出 `2`；不会把远端版本当作本地已安装版本写入，也不会宣称已是最新。先用 `diff <skill>` 核对内容，再按授权显式 `update <skill>`，由成功下载的 commit 建立基线。`update --all` 保留未知对象为 `checkErrors`，继续更新其他已知版本且可更新的对象；dry-run 同样暴露未知状态并保持文件不变。

`--check-updates --only-updatable` 的 `skills` 仅列出可更新项，检查失败（含未知基线）保留在 `checkErrors`，文本输出也展示失败对象和原因。`summary`、`ok` 和退出码仍按全部已检查对象计算；没有可更新项不等于所有检查成功。未加过滤选项时保持完整 `skills` 输出。

单项检查中发生异常（如检查时间无法写入元数据）时，批量结果将该项标记为 `check_failed` 并保留错误 `code`，继续检查后续对象，退出 `2`。`update --all` 也保留该项在 `checkErrors`，只更新检查成功且可更新的对象。

元数据文件缺失仍视为未记录来源；非法 JSON 或其他读取错误不再视为成功跳过。显式 `diff` / `update` 返回 `metadata_read_failed` / `ok:false`，退出 `2`，保留 Skill 和稳定错误码，并继续后续独立对象；检查与 `update --all` 沿用 `check_failed` / `checkErrors`。这些初次读取失败不改源、元数据、历史或链接，也不获取上游内容；原始解析/I/O异常文本不进入结果。合法 JSON 的来源字段仍按既有规则处理，读取器不承担完整元数据 schema 校验。
## 更新持久化失败

`update_incomplete` / `ok:false` 表示本项更新在持久化阶段未完成，退出 `2`；`updateError.phase` 区分 `source_write`、`metadata_write`、`update_history`、`sync_history`，`code` 仅保留已识别系统错误码或 `METADATA_UNAVAILABLE`，错误摘要不含原始异常。显式批量和 `update --all` 保留每项结果并继续其他独立对象。

`sourceUpdated`、`metadataUpdated`、`updateHistoryRecorded`、`syncHistoryRecorded` 分别表示源内容、版本元数据、更新历史和同步历史的写入状态：`true` 为调用确认完成，`false` 为未尝试该写入，`null` 为已尝试但异常后无法确认。异常可能发生在部分或全部写入之后，不能把 `null` 当作未改动；`METADATA_UNAVAILABLE` 表示写源后无法再次读取元数据，未尝试写版本基线。先核对实际文件及错误阶段，保留已完成内容，不盲目重跑下载、追加历史或回滚。

`syncAttempted` 区分是否进入宿主同步；同步后的历史写入失败仍保留 `synced`、`syncedTools` 和 `syncVerification` 的实际结果。`summary.updated` 只统计完整的 `updated` 项，可能少于 `sourceUpdated:true` 的项数；`summary.failed` 包含持久化失败，`summary.syncIncomplete` 只统计已尝试但未完成同步的项。dry-run 不进入以上写入阶段。
