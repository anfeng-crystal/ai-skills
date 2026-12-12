# 决策矩阵

## 典型 `allow`
- 只有 `SKILL.md`、`references/`、少量只读脚本
- 没有安装脚本
- 没有宿主目录写入
- 没有 destructive 命令和远程执行

## 典型 `review_needed`
- 安装脚本或钩子的实际副作用尚未查清，或存在管理员权限、单文件清理等路径
- 有 `npm install`、`git clone`、`uv tool install`
- 有 `AGENTS.md`、`CLAUDE.md`、宿主命令目录
- 有软链接、复制、目标目录写入逻辑
- 有硬编码用户路径或凭据占位

## 典型 `block`
- 安装脚本里直接 `rm -rf` 宿主目标目录
- `curl | sh`、`wget | bash`
- 强覆盖宿主技能目录且无人工确认门禁
- 明显 destructive + 宿主写入同时出现

## 使用建议
- `allow` 通过静态筛查，实际安装和分发仍按授权执行。
- `review_needed` 先看脚本和宿主集成文件，再决定是否安装。
- `block` 暂停安装。即使用户接受具名风险，改写后的实现也应重新审查。

## 能力处置

安全且有引入价值的内容可归为 `absorb`。独有能力的实现不可信时归为 `rebuild`，只从已核验事实重新实现。现有能力已覆盖或内容无效时归为 `reject`，说明原因。证据不足或未评估能力价值时填 `unassessed`。
