---
name: conversation-title
description: "Name the current new root conversation once when its main goal becomes clear, or rename it on explicit request. Skip subagents, auto-renaming on resume, and requests for document, project or historical chat titles."
---

# Conversation title

> Cross-platform Agent Skill: use the host’s native title action for the current root conversation only.

## Trigger and workflow

- On a new root conversation, wait through greetings, acknowledgements, host commands and attachment-only turns. Act silently once the first substantive request identifies the main deliverable. If several tasks have no clear priority, wait.
- Leave resumed sessions and existing titles alone during automatic naming. Later messages, a changed goal, screenshots or logs do not restart naming. A direct request to rename the current conversation allows a new title.
- Choose the type from the intended outcome. Research followed by implementation is `功能`, diagnosis followed by a fix is `修复`, comparison alone is `研究`, and a proof of concept is `探索`.

## Output contract

`MMDD | 类型 | 主题`

- Use the creation instant in `Asia/Shanghai`. A confirmed new session’s first lifecycle event can stand in for a missing creation time. Skip if neither is reliable.
- Use one of `功能`, `设计`, `修复`, `优化`, `发布`, `探索`, `文档`, `研究`.
- Name the object and action or problem. Prefer 4–14 Chinese characters or 2–8 English words. Keep relevant product names and abbreviations. Omit repeated type labels, generic phrases such as `项目任务` and `问题讨论`, sentences, emoji, quotes, line breaks, extra pipes and final punctuation.

## Failure handling

Use a supported current-conversation action. See [host adapters](references/host-support.md) for lifecycle events, invocation and verification. If unavailable, skip the write. Use the same format if the host itself requests a title. Never scan history, rename other chats or projects, edit transcripts, or simulate a rename through internal files or caches. An uncertain write must not be replayed automatically or delay the user’s task.
