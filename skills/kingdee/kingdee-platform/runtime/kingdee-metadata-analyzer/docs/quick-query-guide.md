# 快速查询

从项目目录使用实际安装路径和[当前环境配置](../references/config.md)。脚本按需安装数据库驱动。配置关闭在线采集时，改用已有字段缓存或设计 XML。

## 调用

macOS 和 Linux 使用以下示例。按任务选择一条命令，每次只用一种查询模式。

```bash
METADATA_SKILL_ROOT="/path/to/kingdee-metadata-analyzer"
python3 "$METADATA_SKILL_ROOT/scripts/quick-query.py" --search "销售" --config ok-cosmic.dev.json
python3 "$METADATA_SKILL_ROOT/scripts/quick-query.py" --list --module sal --config ok-cosmic.dev.json
python3 "$METADATA_SKILL_ROOT/scripts/quick-query.py" sal_order --config ok-cosmic.dev.json --fields --inherit --cache-dir /path/to/dev-cache
python3 "$METADATA_SKILL_ROOT/scripts/quick-query.py" sal_order --config ok-cosmic.dev.json --ops
python3 "$METADATA_SKILL_ROOT/scripts/quick-query.py" sal_order --config ok-cosmic.dev.json --plugins
python3 "$METADATA_SKILL_ROOT/scripts/quick-query.py" sal_order --config ok-cosmic.dev.json --enums
python3 "$METADATA_SKILL_ROOT/scripts/quick-query.py" sal_order --config ok-cosmic.dev.json --all
```

Windows PowerShell 沿用相同参数。

```powershell
$env:METADATA_SKILL_ROOT = "<当前 kingdee-metadata-analyzer 安装目录>"
py -3 "$env:METADATA_SKILL_ROOT/scripts/quick-query.py" --search "销售" --config ok-cosmic.dev.json
```

## 结果边界

| 模式 | 如何使用结果 |
| --- | --- |
| `--search`、`--list --module` | 未知标识时按名称或编码模糊搜，最多 20 条。按模块前缀列出最多 50 条。后续用准确编码，查不到先核环境、大小写和派生实体。 |
| `--fields` | 默认查当前层，加 `--inherit` 向上遍历。按 `sourceEntity` 区分同名候选，保留 `fieldEvidence` 与警告。分录、关联和物理列另按[字段证据](../references/field-evidence.md)确认。 |
| `--ops`、`--plugins` | 前者列操作及插件数，后者合并实体操作和关联表单的页面插件，兼容 `ClassName` 和 `oid`。按关联或编号匹配的表单最多 50 条。核实目标入口和 `edit#N[oid]` 语义见[页面挂载](../references/page-binding.md)。 |
| `--all` 或只给实体 | 查当前设计概览，枚举最多展示 5 个字段、每字段 3 项。完整枚举用 `--enums`，继承字段改用 `--fields --inherit`。 |

需要源码或 JAR 时使用 [analyze](../references/config.md#快捷入口)。它会在实体未精确命中时模糊匹配，关联表单最多取 20 条。核对清单的 `entity.fnumber` 和目标页面后再引用。没有命中或未采集的设计层不能据此判定为不存在。

## 缓存与排查

每次快查重新读库。仅 `--fields` 保存字段缓存，默认路径按实体命名。对比多个项目或环境时，分别指定 `--cache-dir`，避免同名覆盖。已有 JSON 可离线生成[跨 Skill 摘要](../references/output-contract.md#生成方式)。

连接失败先核目标项目、配置开关与[凭据来源](../references/config.md#密码解析)，再核服务和网络。清理缓存时先预览文件清单，仅在授权范围内给 `clean` 追加 `--apply`。它会清理所选目录中的所有普通文件。

```bash
python3 "$METADATA_SKILL_ROOT/scripts/cache_manager.py" --cache-dir /path/to/dev-cache clean
```
