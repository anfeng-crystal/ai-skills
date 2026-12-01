#!/usr/bin/env bash
# 用项目的 DEV 配置启动当前 Skill 的元数据分析器。
set -eu
if [[ $# -ne 1 ]]; then
	echo "用法: $0 <实体标识>" >&2
	exit 2
fi
script_dir="$(cd "$(dirname "$0")" && pwd)"
if [[ -n "${METADATA_SKILL_ROOT:-}" ]]; then
	script_dir="$METADATA_SKILL_ROOT/scripts"
fi
project_dir="${KINGDEE_PROJECT_ROOT:-$PWD}"
config_file="${OK_COSMIC_CONFIG:-$project_dir/ok-cosmic.dev.json}"
exec python3 "$script_dir/bootstrap-python-env.py" -- "$script_dir/cosmic-metadata-analyzer.py" analyze "$1" --config "$config_file"
