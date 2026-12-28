# 评测用量与回执

按阶段估算下一步的用量、耗时和执行方式。每个阶段结束或失败就把可核对的用量增量写入任务产物目录的脱敏 CSV，并立即查看总账。按实际影响决定复用、定向补测、改用本地批处理或停止。并行任务、失败、重试和压缩开销均保留，同一原生计量记录只归入一个步骤。已有原生累计量时先取相邻差值。确定性检查成批执行，供模型只读回汇总及相关失败证据。

- 每步用唯一 `step` 标识，同一步的多条增量会合计。可记录 `requests,inputTokens,cachedInputTokens,outputTokens,reasoningOutputTokens,totalTokens,estimatedStandardCredits`。输入含缓存，输出含推理，`totalTokens` 取输入加输出，可由两者推算。缓存和推理同时列为子项。空值或 `unknown` 计入缺失行数，明确测得的零填 `0`。历史记录标为 `metered=false` 时其模型计量按未知处理。只使用脱敏标识和可靠计量，可在独立列记录同一口径的耗时或实扣。
- `report` 按步骤首次出现的顺序输出增量、累计已知量和缺失行数。历史账表可用 `--step-column` 指定已有分组列，累计顺序随分组。可重复传入 `--metric` 汇总额外的同单位可加列，例如实扣或逐项执行时长。仅在有明确授权预算时增加 `--authorized-budget`，使用预算对应的度量列与上限。`--forecast` 可附加同单位的下一步估计。已核实用量达到预算上限，或加上下一步估计后超过上限时，退出码为 `1`。资料不足时为 `3`。
- 需要核对重复动作时，在同一 CSV 中增加 `inputId,versionId,goalId,status,receiptId,evidenceId` 列。按时间顺序记录同一动作的状态。只有经核对仍有效的脱敏回执标 `verified`，已失败的动作标 `failed`，保留证据编号供查因。`next` 以最近一条匹配记录的状态为准，返回 `reuse`、`continue` 或 `investigate`。失败且没有新证据时退出码为 `1`。时效确认、用户明确复测或恢复使用相应 `--reason`。报告预算及原任务授权独立适用。

从本目录运行，命令中的 `usage.csv`、标识和预算值按本次任务替换。

```sh
python3 check-step-cost.py report usage.csv
python3 check-step-cost.py report usage.csv --authorized-budget "<度量列>" "<上限>" --forecast "<预计增量>"
python3 check-step-cost.py next usage.csv --input-id input-01 --version-id version-02 --goal-id goal-01
```
