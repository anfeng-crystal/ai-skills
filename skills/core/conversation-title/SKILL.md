---
name: conversation-title
description: "Name a new root chat once its goal is clear. Explicitly requested renames include resumed chats. Skip subagents, documents and other chats."
---

# Conversation title

> Cross-platform Agent Skill · Use the host’s native action for the current root conversation only.

## Trigger and workflow

- Auto-name an untitled new root silently when its main deliverable is clear. Wait through greetings, acknowledgements, host commands, attachment-only turns and tasks with no clear priority.
- Keep existing titles, including after a handoff or context reset. Resuming or changing topics never restarts automatic naming. An explicit request to rename this root can replace its title.
- Classify the requested outcome. A review checkpoint, lookup or build step does not replace the main goal. Research followed by implementation is `功能`, diagnosis followed by a fix is `修复`, comparison alone is `研究`, and a proof of concept is `探索`.

## Output contract

`MMDD | 类型 | 主题`

- Use the creation time in `Asia/Shanghai`. If missing, use the first lifecycle event of a confirmed new session. Skip if neither is reliable.
- Use one of `功能`, `设计`, `修复`, `优化`, `发布`, `探索`, `文档`, `研究`.
- Name the object and action or problem. Prefer 4–14 Chinese characters or 2–8 English words. Keep product names and abbreviations. Omit repeated types, filler like `项目任务` or `问题讨论`, sentences, emoji, quotes, line breaks, extra pipes and final punctuation.

## Failure handling

See [host adapters](references/host-support.md) for eligibility, invocation and verification. Skip writes without a supported action. If the host asks for a title, return it in the same format. A proposal alone does not confirm a rename. Never auto-retry an uncertain write, delay the task, scan history, rename other chats or projects, or edit transcripts, internal files or caches.
