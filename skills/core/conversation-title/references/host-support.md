# Host adapters

Use only an adapter already available in the current host. A Skill link makes the instructions discoverable. It does not register hooks or install an extension.

| Host | Activation and result |
|---|---|
| Codex and WorkBuddy | Use the native current-task title tool once. If the session was created with a title, keep it. When no action is exposed, skip direct naming. |
| Claude Code | With the hook configured, `scripts/title-core.mjs` receives JSON on stdin. Only `SessionStart` with source `startup` and no custom name records eligibility. `UserPromptSubmit` rechecks `session_title` and may return `hookSpecificOutput.sessionTitle` once. A hook response proves only that a title was proposed. |
| Pi | The host loads `scripts/pi-extension.ts` and supplies TypeBox. On `session_start`, check the reason, parent, name, creation timestamp and prior entries. Initial model and thinking settings are compatible with a fresh session. A substantive user turn enables `set_conversation_title`. Use the supplied Shanghai date. The tool calls `pi.setSessionName()` once. |
| Antigravity CLI | In an interactive `agy` session, a host-run terminal command can use the service adapter below. If the host exposes direct interactive commands, `/rename` is also available. |
| Antigravity with ConversationService | Use the local adapter below only when the host provides the service and its required environment. |
| OpenCode | No adapter bundled. Only configure an optional session-update plugin when requested on a supported host. |

## Antigravity CLI

Only act in a confirmed new root conversation or on an explicit request to rename the current root. Use one available path. For a host-run terminal command, follow the service adapter below. On `agy` 1.5.29, an interactive session supplied all three fields to its terminal command while an ACP session supplied an empty token. Never infer service access from a successful sign-in.

When an integration can submit a command directly to the active interactive `agy` prompt, it can instead send [`/rename <name>`](https://antigravity.google/docs/cli/reference/) once. Preserve an existing title unless the user explicitly requests a rename. Use the creation time and title format from the Skill. For example, a conversation created on December 5 in Shanghai could use `/rename 1205 | 修复 | 采购回写异常`.

Verify both `conversation_id` and `conversation_title` in the host's [status line data](https://antigravity.google/docs/cli/statusline/). Keep the rest of the payload private. An unchanged or missing title is unverified. Never replay an uncertain write, open the session picker or change account preferences to enable naming.

The `/title` command controls the terminal window. Print mode cannot run `/rename`. A Skill listed by `agy acp` does not by itself grant an action for renaming a conversation. If the active host exposes neither a native rename action nor the service below, skip the write.

## Antigravity with ConversationService

The caller determines whether a conversation was resumed. The host must supply `ANTIGRAVITY_LS_ADDRESS` (loopback host and port), a nonempty `ANTIGRAVITY_CSRF_TOKEN` and `ANTIGRAVITY_CONVERSATION_ID` through the environment. Never print or reconstruct the token. From the Skill directory, preview a proposal with a concrete type and topic.

```bash
node scripts/antigravity-title.mjs --type 修复 --topic "采购回写异常" --dry-run
```

Omit `--dry-run` to apply under the naming contract. Use `--force` only for an explicit rename of this root conversation. It can replace an existing name or a local attempt marker. It cannot bypass an ID mismatch, parent, unknown root, or missing creation time.

The adapter uses the host’s local `ConversationService`. It checks `GetConversation` for a matching ID, `metadata.rootConversationId`, and `metadata.createTime`. It preserves an existing title when its origin is unknown. `updated` requires the matching ID and title from `UpdateConversation` or a readback. On `unverified`, check the host’s actual title before any further action. A missing endpoint, an ineligible session or invalid input returns `skipped`. Inspect the status even on exit 0.

## Local checks

These self-tests run without renaming a session.

```bash
node scripts/title-core.mjs --self-test
node scripts/antigravity-title.mjs --self-test
```
