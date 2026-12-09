# UI Execution Contract

用 `scripts/validate_execution_contract.py` 校验页面用例。`generate` 只生成用例。开发和测试环境用 `safe-smoke` 只读或 `approved-crud` 执行已授权写入。生产用 `prod-safe-smoke` 只读或 `approved-prod-e2e` 执行已授权操作。按实际动作区分写入与导航。

## Required fields

| Field | Requirement |
| --- | --- |
| `taskId` | Current task identifier |
| `mode` | One of the five UI modes above |
| `environmentClass` | `none`, `local`, `dev-test`, or `prod` as allowed by mode |
| `targetRef` | Configured non-URL environment alias for execution modes |
| `caseIds` | Exact normalized cases permitted |
| `allowedActions` | Exact action names permitted across those cases |
| `maxCases` | Upper bound for executed cases |
| `maxWrites` | Zero for read-only modes; explicit positive bound for approved write modes |
| `approvalRef` | Required for approved writes and both production modes |

Do not store URLs, usernames, passwords, tokens, cookies, request headers, browser storage, or session files in the contract.

## Write-mode fields

`approved-crud` and `approved-prod-e2e` also require:

- `testDataPrefix`: a 6–40 character batch tag using letters, digits, `_`, or `-`. Use a permitted editable marker that does not affect the assertion. Never overwrite a system number, user value or field under test just to add the tag.
- `beforeAssertions`: non-empty stable checks captured before writes.
- `afterAssertions`: non-empty checks proving the intended result.
- `cleanup`: bounded strategy and steps for precisely identified task records at the agreed time. A prefix match alone cannot authorize deletion.
- `rollback`: bounded strategy and steps for restoring the before state.

For immutable identifiers or a database-prepared fixture, bind the tag in the task record to the exact environment, object, primary key, business identifier and before state. For an authorized create with an automatic number, capture the returned key and independently verify the new record before any dependent write. If identity or ownership is ambiguous, stop dependent writes and do not delete by search results. Restore existing rows only within the approved scope.

Use the existing task authorization for all covered steps. Stop at a different target, new operation, extra case, unexpected write effect or failed before assertion.

## Failure handling

- On an assertion failure, stop dependent writes and preserve evidence.
- On cleanup failure, stop all further writes and report residual identifiers.
- On rollback failure, do not retry broadly or search/delete by partial text.
- Never reinterpret `prod-safe-smoke` as write permission.
