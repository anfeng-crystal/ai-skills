# Environment Update

Related version and resource notes: [SDK and resource knowledge](https://chatgpt.com/space/page_4da965c745c88191a07bc024728e39f1).

## Directories

`COSMIC_HOME` is the resource root. The script resolves it in this order:

1. explicit `--cosmic-home`
2. `systemProp.cosmic_home` in `gradle.properties`
3. environment variable `COSMIC_HOME`

Standard target directories:

- libs: `<COSMIC_HOME>/mservice-cosmic/lib`
- static resources: `<COSMIC_HOME>/static-file-service`
- cache: `<COSMIC_HOME>/.kddt-cache`
- staging jobs: `<COSMIC_HOME>/.kddt-staging/<job_id>`
- backups: `<COSMIC_HOME>/.kddt-backups/apply-<unique_id>`

Paths are shown with `/` as documentation separators; the CLI uses the host platform path rules at runtime.

## Resource Ownership

Before `start` or `apply`, inspect project configuration and the target directory's owner/manager. The [official KDDT update feed](https://tool.kingdee.com/kddt/idea-updatePlugins.xml), in its 2.4.2-GA notes, distinguishes a separate developer-assistant `cosmic_home` from a CosmicStudio environment directory. It directs overlapping directories to CosmicStudio management or to an independent resource directory; `apppackage-cosmic.zip` and `static-file-service.zip` are cited as diagnostic evidence, not proof of ownership by themselves.

This skill's downloader can understand a Studio-style source manifest, but that does not authorize replacing the Studio-managed environment. If the target overlaps, continue read-only diagnosis and any already authorized independent staging; do not apply there through this updater. Resolve another authorized target or use the environment's supported manager. This is a product/tool compatibility boundary, not an OS-specific path rule.

## Update Sources

The updater uses `update.json`. Only HTTP 403/404 or a missing local manifest permits fallback to a nonempty `update.md5`. Timeouts, malformed JSON, empty lists and invalid digests fail the job. Check the source before retrying. The legacy marker is not verified as a per-package checksum.

`update.json` mode:

- Parses `webapp.path` and `webapp.files`.
- Parses `appstore.path` and appstore libraries under `biz`, `bos`, `trd`, `cus`.
- For HTTP sources, a path beginning with `/` starts at the configured origin. Other paths are relative to the configured resource directory. Local feeds stay below their own directory. Foreign origins and parent traversal in manifest paths are rejected.
- Uses per-entry MD5 values to reuse verified downloads. Count all entries separately from names ending in `.zip`. Check the actual contents of each entry. For mixed library groups, keep verified standalone JAR, XML, XML-based `.lib` and JSON files intact. The dated XML and ZIP backups marked `.backNNNN` and `.zipbackNNNN` (four digits) keep their original names and bytes. Never expand a backup into the active classpath. Unrecognized or invalid standalone files stop preparation.

`update.md5` mode:

- MC-style URLs use `cosmic.zip` and `webapp.zip`.
- Studio-style URLs use `apppackage-cosmic.zip` and `static-file-service.zip`.
- This mode is package-level only; it cannot be as precise as `update.json`.

## Job Lifecycle

- `start`: create job manifest and launch the worker. Downloads go to cache and staging only.
- `status`: read current manifest and log path.
- `resume`: continue a failed or canceled job without discarding verified downloads.
- `cancel`: mark the job as canceled; the worker stops at the next checkpoint.
- `apply`: verify all staged packages, prepare their contents, back up affected resource components, then write them into `COSMIC_HOME`.
- `rollback`: validate all backup components before restoring them; retain the original backup and hold replaced resources under its `replaced-*` directory.

Run these commands from the Skill root. Choose the action appropriate to the observed state. Use the reviewed job ID even when only one job exists. Without a selector, status reads the most recently modified job and mutations reject ambiguous targets. Use either a job ID or a job file, or select a backup alone for rollback.

```bash
python scripts/kddt_devtools.py update-env start --project <project> --cosmic-home <home> --res-url <source> --foreground
python scripts/kddt_devtools.py update-env status --cosmic-home <home> --job-id <id>
python scripts/kddt_devtools.py update-env cancel --cosmic-home <home> --job-id <id>
python scripts/kddt_devtools.py update-env resume --cosmic-home <home> --job-id <id> --foreground
python scripts/kddt_devtools.py update-env apply --cosmic-home <home> --job-id <id>
python scripts/kddt_devtools.py update-env rollback --cosmic-home <home> --backup <backup>
```

Read the source privately from project configuration when possible. The status and inspection summaries redact resource URLs. Job files retain download sources for resume. Never paste them into reports. The foreground worker uses stderr. Only a background worker has a worker log. Start in the foreground for uncertain sources. Background launch acknowledges dispatch only.

A job lock prevents simultaneous download workers. An interrupted pending or running job can resume after the old worker exits. Cancellation is checked before the manifest and between transfers, including after the last one. A busy worker, a missing log for a background job, or inconsistent counts require a status check. Resume only after resolving a transient fault. A new attempt after a failed application requires reconciling the live files and backup first. Rollback preserves moved files in a new `replaced-*` directory. Its presence blocks a second automatic rollback, including after interruption. Inspect the original backup and that directory before any manual recovery.

## Network Recovery

- Downloads use `.part` files.
- If the server supports HTTP Range, resume continues the partial file.
- If Range is not supported, only the current failed file is restarted.
- A partial response must begin at the requested offset and reach the declared end. A truncated transfer with a known length remains partial. An MD5 mismatch preserves the prior cache and isolates the new file as `.mismatch`.
- Verified MD5 cache entries are reusable across jobs. Without a per-package MD5, reuse is limited to the same job. Confirm ZIP integrity and publisher/version separately.

Failure handling rules:

- `0` staged files or missing expected contents is a failure. Report it as failed and keep the old target unchanged.
- MD5 mismatch means the file is not trusted. Keep the file in cache/staging for inspection, but do not apply it.
- HTTP 404/403 on `update.json` may fall back to `update.md5`; HTTP errors on the actual package zips do not count as success.
- macOS shell examples should avoid GNU-only options such as `find -printf`; use Python or portable `find` output when generating reports.
- Finder-visible package checks are not evidence of correctness. Always verify on disk with absolute paths, counts, and hashes.

## Layout Validation

Resource packages must be normalized before apply or manual absorption:

- `mservice-cosmic/lib/bos`, `biz`, `trd`, and `cus` should contain jar files directly.
- A module ZIP may enclose all entries in one directory matching the ZIP stem. When that directory contains direct JARs, preparation removes that wrapper for library targets only. Other nested JARs in a library manifest require review. Duplicate or aliased output paths stop preparation.
- If nested jars are found, generate a report of source path, flattened target path, sha1, and conflict action. Move only after checking that the flattened target does not already contain a different jar with the same basename.
- Static resources belong under `static-file-service`; jar files accidentally extracted there should be reported and not loaded.

## Apply Safety

Before the first resource write, every item must have a staged file inside its job, a matching recorded SHA256 (and remote MD5 when present), valid content for its type and safe, conflict-free destination paths. Standalone library files also require the manifest MD5. Preparation verifies standalone files and reads all archive contents in temporary staging before any target backup or replacement. A bad later package leaves all old resource targets unchanged. A temporary path mirror checks aliases using the filesystem's naming rules. Staging and targets must share that filesystem. These checks establish local integrity against the recorded manifest. Publisher authenticity requires separate verification.

Legacy `cosmic/apppackage-cosmic` entries map to `mservice-cosmic/lib`; legacy static wrappers map to `static-file-service`. Backups cover affected resource components, never the whole `COSMIC_HOME` or updater staging/cache/backups. Rollback checks every source before moving a target and preserves its own backup. Old root-wide backup manifests are rejected; inspect and restore their resource components separately. Runtime I/O failures after writes begin are reported as failed with a backup for recovery; apply is not a filesystem transaction.

An authorized update includes preparation in its cache, staging, and backup directories; a hidden directory alone does not require another confirmation. Stop the affected write if actual permissions are insufficient, privilege elevation is needed, or the target is outside the authorized paths. Applying the update still requires the review summary and authorization defined in `SKILL.md`.

Manual package absorption follows the same safety model:

- Absorb only missing or demonstrably more complete custom packages after recording source and target hashes. An invisible folder in a file manager alone is insufficient evidence of loss.
- Keep platform extension candidates, such as Qing/DPP, ISC/DTS, Eye, and KingScript jars, in separate batches. Validate each batch by compiling and launching the local debug module.
- Move duplicates or superseded versions to `.quarantine` and record how to restore them. Verify actual presence or absence after each isolation or restoration. Deletion requires explicit authorization.
