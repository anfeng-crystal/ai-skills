#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path


# CLI and file-backed import callers both resolve sibling bundled helpers.
SCRIPTS_ROOT = Path(__file__).resolve().parent
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))
from dml_service_flow import ContractError, scan_sql
from script_static_analysis import Finding, ScriptAnalysis, call_findings, source_views

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_SCRIPT_RUNTIME = REPO_ROOT / "scripts" / "script_runtime_real.py"
MANIFEST_PATH = REPO_ROOT / "scripts" / "engine_api_manifest.json"
PLATFORM_MANIFEST_PATH = REPO_ROOT / "scripts" / "platform_api_manifest.json"
JAR_PATH = Path(os.environ.get("KINGDEE_ISCB_JAR") or REPO_ROOT / "assets" / "isc-iscb-util.jar").expanduser().resolve()
CURATED_CASES_ROOT = REPO_ROOT / "assets" / "cases"
CURATED_CASES_PATH = CURATED_CASES_ROOT / "manifest.json"

SIGNATURE_RE = re.compile(
    r"(?P<name>[A-Za-z_$][A-Za-z0-9_$.%]*)\((?P<args>[^)\n]*)\)\s*->\s*(?P<ret>[A-Za-z0-9_<>\[\]|? .]+)"
)
QUOTED_ARGUMENT = r"""(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""
BIZQUERY_STRING_CONNECTION_RE = re.compile(rf"bizQuery\s*\(\s*{QUOTED_ARGUMENT}", re.S)
HMAC_STRING_ARGS_RE = re.compile(
    rf"Hmac\w*\s*\(\s*{QUOTED_ARGUMENT}\s*,\s*{QUOTED_ARGUMENT}\s*\)", re.S
)

IGNORE_GLOBAL_CALLS = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "return",
    "throw",
    "println",
    "print",
}
ENGINE_EXTERNAL_GLOBALS = {
    "query_value",
    "query_row",
    "query_row2",
    "query_list",
    "query_list2",
    "query_column",
    "execute_update",
    "execute_batch",
    "execute_call",
    "HttpGet",
    "HttpPost",
    "HttpInvoke",
    "HttpAccess",
    "HttpAccess2",
    "HttpDownloadFile",
    "HttpUploadFile",
    "HttpUploadFileX",
    "CallWebService",
}
ENGINE_EXTERNAL_NAMESPACES = {
    "Ftp",
    "OpenAPI",
    "Http",
    "MinIO",
    "Ldap",
    "Mongo",
    "ClickHouse",
    "ClickHouseClient",
    "DataFile",
    "AttachPanel",
    "AttachField",
    "BusinessFlowDataService",
    "PrivacyTool",
}
CORE_ENGINE_EXTERNAL_PREFIXES = ("query_", "execute_", "Http", "CallWebService")
JAVASCRIPT_FENCE_RE = re.compile(r"```javascript\n(.*?)\n```", re.S)
CURATED_VALIDATION_MODES = {"engine_compile", "engine_run", "mapping_static", "reference_only"}
LEAN_SKILL_SIGNATURE_LIMIT = 12

PLATFORM_NAMESPACE_REQUIREMENTS = {
    "Ftp": "FTP/SFTP 连接资源或资源别名",
    "OpenAPI": "OpenAPI / WebAPI 连接资源或资源别名",
    "Http": "HTTP / WebAPI 连接资源或资源别名",
    "MinIO": "MinIO 连接资源或资源别名",
    "Ldap": "LDAP 连接资源或资源别名",
    "Mongo": "MongoDB 连接资源或资源别名",
    "ClickHouse": "ClickHouse 连接资源或资源别名",
    "ClickHouseClient": "ClickHouse 连接资源或资源别名",
    "DataFile": "数据文件资源或资源别名",
    "AttachPanel": "附件面板或平台资源上下文",
    "AttachField": "附件字段或平台资源上下文",
    "BusinessFlowDataService": "业务流程或平台资源上下文",
    "PrivacyTool": "苍穹平台隐私标签与脱敏上下文",
}
PLATFORM_GLOBAL_REQUIREMENTS = {
    "query_value": "数据源连接或资源别名",
    "query_row": "数据源连接或资源别名",
    "query_row2": "数据源连接或资源别名",
    "query_list": "数据源连接或资源别名",
    "query_list2": "数据源连接或资源别名",
    "query_column": "数据源连接或资源别名",
    "execute_update": "数据源连接或资源别名",
    "execute_batch": "数据源连接或资源别名",
    "execute_call": "数据源连接或资源别名",
    "HttpGet": "HTTP / WebAPI 连接资源或资源别名",
    "HttpPost": "HTTP / WebAPI 连接资源或资源别名",
    "HttpInvoke": "HTTP / WebAPI 连接资源或资源别名",
    "HttpAccess": "HTTP / WebAPI 连接资源或资源别名",
    "HttpAccess2": "HTTP / WebAPI 连接资源或资源别名",
    "HttpDownloadFile": "HTTP / WebAPI 连接资源或资源别名",
    "HttpUploadFile": "HTTP / WebAPI 连接资源或资源别名",
    "HttpUploadFileX": "HTTP / WebAPI 连接资源或资源别名",
    "CallWebService": "WebService 连接资源或资源别名",
}
PLATFORM_CONTEXT_NAMES = {
    "src": "数据集成上下文，或允许使用 `src` 的脚本位置",
    "tar": "数据集成上下文，或允许使用 `tar` 的脚本位置",
    "param": "值转换规则上下文或固定输入参数定义",
    "cn": "实际连接资源别名",
}
PLATFORM_CONTEXT_MARKERS = (
    (re.compile(r"\$src\b"), "`$src`", "来源数据源连接，或允许使用 `$src` 的平台上下文"),
    (re.compile(r"\$tar\b"), "`$tar`", "目标数据源连接，或允许使用 `$tar` 的平台上下文"),
    (re.compile(r"\$this\b"), "`$this`", "当前苍穹环境连接，或允许使用 `$this` 的平台上下文"),
    (re.compile(r"\$process\b"), "`$process`", "服务流程上下文"),
    (re.compile(r"\$cn\b"), "`$cn`", "连接资源或 WebAPI / HTTP 上下文"),
    (re.compile(r"#request\b"), "`#request`", "请求对象结构或字段定义"),
    (re.compile(r"#DEFINE\b"), "`#DEFINE`", "当前平台节点定义对象"),
    (re.compile(r"#RUNTIME\.#(?:DEFINE|ID)\b"), "`#RUNTIME`", "服务流程运行实例上下文"),
    (
        re.compile(r"\bnew\s+java\.util\.ArrayList\s*\("),
        "`java.util.ArrayList`",
        "支持 Java 集合构造的平台脚本节点",
    ),
)

MAPPING_DIRECT_MACRO_RE = re.compile(
    r"^#\{(?:new_boid\((?P<bostype>[^()]+)\)|new_int_id\(\)|new_string_id\(\)|"
    r"new_uuid\(\)|now|today|now-(?:(?P<span>\d+)(?P<unit>day|hour|minute)|(?P<timespan>TIMESPAN)))\}$"
)
MAPPING_SIMPLE_OPERATORS = {"count", "date", "decimal", "int", "long"}
MAPPING_CALL_OPERATORS = {
    "join",
    "split",
    "rtrim",
    "default",
    "if",
    "null_if",
    "to_eas_id",
}
MAPPING_CALL_RE = re.compile(r"^(?P<name>[a-z_]+)\((?P<args>.*)\)$")
MAPPING_INDEX_SELECTOR_RE = re.compile(r"^\[(?P<index>-?[0-9]+)\]$")
MAPPING_FIELD_SELECTOR_RE = re.compile(r"^\[(?P<field>[^=\[\]]+)=(?P<value>[^\[\]]+)\]$")


def add_unique(items: list[str], value: str, seen: set[str]) -> None:
    if value in seen:
        return
    items.append(value)
    seen.add(value)


def summarize_hits(items: list[str], limit: int = 3) -> str:
    if not items:
        return "平台依赖"
    if len(items) <= limit:
        return "、".join(items)
    shown = "、".join(items[:limit])
    return f"{shown} 等 {len(items)} 项"


def summarize_missing_items(items: list[str]) -> str:
    return "；".join(items)


def analyze(script: str | ScriptAnalysis) -> ScriptAnalysis:
    return script if isinstance(script, ScriptAnalysis) else ScriptAnalysis(script)


def collect_platform_dependencies(script: str | ScriptAnalysis) -> dict[str, object]:
    references: list[str] = []
    missing_items: list[str] = []
    seen_references: set[str] = set()
    seen_missing_items: set[str] = set()
    analysis = analyze(script)
    code = analysis.code
    platform_manifest = load_platform_manifest()
    platform_globals = set(platform_manifest["globals"])
    platform_globals.update(platform_manifest["deprecated"])
    platform_globals.update(
        token
        for token in platform_manifest["operators"]
        if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", token)
    )
    platform_namespaces = set(platform_manifest["namespaces"])

    for call in analysis.calls:
        if not call.member or call.partial_receiver or call.receiver is None or analysis.is_local(call.receiver, call.start):
            continue
        namespace, method = call.receiver, call.name
        if namespace not in ENGINE_EXTERNAL_NAMESPACES and namespace not in platform_namespaces:
            continue
        add_unique(references, f"`{namespace}.{method}()`", seen_references)
        add_unique(
            missing_items,
            PLATFORM_NAMESPACE_REQUIREMENTS.get(namespace, "平台连接资源或资源别名"),
            seen_missing_items,
        )

    for call in analysis.global_calls:
        global_name = call.name
        if global_name in IGNORE_GLOBAL_CALLS:
            continue
        if global_name not in ENGINE_EXTERNAL_GLOBALS and global_name not in platform_globals:
            continue
        add_unique(references, f"`{global_name}()`", seen_references)
        add_unique(
            missing_items,
            PLATFORM_GLOBAL_REQUIREMENTS.get(global_name, "平台连接资源或资源别名"),
            seen_missing_items,
        )

    resources = platform_manifest["resources"]
    for resource_name in [*resources["available"], *resources["declared_unavailable"]]:
        if not analysis.references_name(resource_name):
            continue
        add_unique(references, f"`{resource_name}`", seen_references)
        add_unique(
            missing_items,
            "当前节点实际引入的资源实例与别名",
            seen_missing_items,
        )

    for name, requirement in PLATFORM_CONTEXT_NAMES.items():
        if analysis.references_name(name):
            add_unique(references, f"`{name}`", seen_references)
            add_unique(missing_items, requirement, seen_missing_items)
    for pattern, label, requirement in PLATFORM_CONTEXT_MARKERS:
        if not pattern.search(code):
            continue
        add_unique(references, label, seen_references)
        add_unique(missing_items, requirement, seen_missing_items)

    return {
        "has_dependency": bool(references),
        "references": references,
        "missing_items": missing_items,
    }


def build_platform_dependency_message(mode: str, dependencies: dict[str, object]) -> str:
    refs = summarize_hits(list(dependencies["references"]))
    missing_items = summarize_missing_items(list(dependencies["missing_items"]))
    if mode == "engine":
        return (
            f"检测到平台资源/上下文依赖（{refs}）。待补齐项：{missing_items}。"
            "这类脚本不在 `check-script --mode engine` 的 engine-only 静态校验范围内；"
            "补齐资源/上下文后，请到苍穹集成平台或使用真实 runtime 验证。"
        )
    return (
        f"检测到平台层参考脚本依赖（{refs}）。待补齐项：{missing_items}。"
        "`check-script --mode platform` 仅做 reference-only 弱预检；"
        "bundled manifest 不能完整覆盖平台方法签名，因此不能据此宣称可运行。"
        "补齐资源/上下文后，请到苍穹集成平台或使用真实 runtime 验证。"
    )


def bizquery_connection_findings(script: str | ScriptAnalysis) -> list[Finding]:
    analysis = analyze(script)
    return [
        Finding("error", "bizquery-string-connection",
                "`bizQuery()` 首参必须是 ConnectionWrapper（如 `$src`、`$tar`、`$this`），不能传字符串连接别名。",
                "script")
        for call in analysis.global_calls
        if call.name == "bizQuery" and BIZQUERY_STRING_CONNECTION_RE.match(analysis.views.literals, call.start)
    ]


@lru_cache(maxsize=1)
def load_manifest() -> dict[str, object]:
    if not MANIFEST_PATH.exists():
        raise SystemExit(f"missing engine api manifest: {MANIFEST_PATH}")

    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    for key in ("namespaces", "globals", "signatures"):
        if key not in payload:
            raise SystemExit(f"invalid engine api manifest: missing `{key}` in {MANIFEST_PATH}")
    return payload


@lru_cache(maxsize=1)
def load_platform_manifest() -> dict[str, object]:
    if not PLATFORM_MANIFEST_PATH.exists():
        raise SystemExit(f"missing platform api manifest: {PLATFORM_MANIFEST_PATH}")

    payload = json.loads(PLATFORM_MANIFEST_PATH.read_text(encoding="utf-8"))
    for key in (
        "context_symbols",
        "operators",
        "globals",
        "namespaces",
        "resources",
        "deprecated",
    ):
        if key not in payload:
            raise SystemExit(
                f"invalid platform api manifest: missing `{key}` in {PLATFORM_MANIFEST_PATH}"
            )
    resources = payload["resources"]
    if not isinstance(resources, dict) or not all(
        isinstance(resources.get(key), list) for key in ("available", "declared_unavailable")
    ):
        raise SystemExit(f"invalid platform api manifest resources: {PLATFORM_MANIFEST_PATH}")
    return payload


def platform_reference_tokens() -> list[str]:
    payload = load_platform_manifest()
    tokens = [
        *payload["context_symbols"],
        *payload["operators"],
        *payload["globals"],
        *payload["resources"]["available"],
        *payload["resources"]["declared_unavailable"],
        *payload["deprecated"],
    ]
    for namespace, methods in payload["namespaces"].items():
        tokens.extend(f"{namespace}.{method}" for method in methods)
    return list(dict.fromkeys(tokens))


@lru_cache(maxsize=1)
def current_jar_sha256() -> str | None:
    if not JAR_PATH.exists():
        return None
    digest = hashlib.sha256()
    with JAR_PATH.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_doc_signatures(path: Path) -> list[tuple[str, str, str]]:
    text = path.read_text(encoding="utf-8")
    return [(m.group("name"), m.group("args"), m.group("ret").strip()) for m in SIGNATURE_RE.finditer(text)]


def doc_paths() -> list[Path]:
    return [REPO_ROOT / "SKILL.md", *sorted((REPO_ROOT / "references").glob("*.md"))]


def load_curated_case_manifest() -> dict[str, object]:
    if not CURATED_CASES_PATH.exists():
        raise SystemExit(f"missing curated cases manifest: {CURATED_CASES_PATH}")
    payload = json.loads(CURATED_CASES_PATH.read_text(encoding="utf-8"))
    cases = payload.get("cases")
    if not isinstance(cases, list):
        raise SystemExit(f"invalid curated cases manifest: missing `cases` list in {CURATED_CASES_PATH}")
    return payload


def resolve_curated_case_path(script_path: str) -> Path:
    candidate = REPO_ROOT / script_path
    if candidate.exists():
        return candidate
    if script_path.startswith("cases/"):
        return REPO_ROOT / "assets" / script_path
    return CURATED_CASES_ROOT / script_path


def is_core_engine_signature(name: str) -> bool:
    if name.startswith(CORE_ENGINE_EXTERNAL_PREFIXES):
        return False
    return True


def bundle_findings(require_jar: bool = False) -> list[Finding]:
    payload = load_manifest()
    findings: list[Finding] = []
    jar_meta = payload.get("jar", {})
    expected_sha256 = jar_meta.get("sha256")
    actual_sha256 = current_jar_sha256()

    if require_jar and actual_sha256 is None:
        findings.append(
            Finding(
                "error",
                "missing-jar",
                f"Missing runtime jar `{JAR_PATH.name}`; set KINGDEE_ISCB_JAR to the authorized engine JAR.",
                "bundle",
            )
        )
        return findings

    if expected_sha256 and actual_sha256 and expected_sha256 != actual_sha256:
        findings.append(
            Finding(
                "warn",
                "jar-checksum-mismatch",
                f"Bundled manifest expects jar sha256 `{expected_sha256}`, but found `{actual_sha256}`.",
                "bundle",
            )
        )
    return findings


def audit_skill() -> dict[str, object]:
    manifest_index = load_manifest()
    manifest_signatures = set(manifest_index["signatures"])
    lower_to_actual = {sig.lower(): sig for sig in manifest_signatures}
    findings: list[Finding] = bundle_findings()
    skill_signature_count = len(extract_doc_signatures(REPO_ROOT / "SKILL.md"))

    checked_entries: list[tuple[str, str]] = []
    docs_to_scan = [
        (
            REPO_ROOT / "references" / "functions-engine.md",
            extract_doc_signatures(REPO_ROOT / "references" / "functions-engine.md"),
        ),
    ]

    platform_reference_path = REPO_ROOT / "references" / "functions-platform-official.md"
    platform_tokens = platform_reference_tokens()
    if not platform_reference_path.exists():
        findings.append(
            Finding(
                "error",
                "missing-platform-reference",
                "Missing official platform reference catalog.",
                str(platform_reference_path.relative_to(REPO_ROOT)),
            )
        )
        platform_reference_text = ""
    else:
        platform_reference_text = platform_reference_path.read_text(encoding="utf-8")
    missing_platform_tokens = [
        token for token in platform_tokens if token not in platform_reference_text
    ]
    for token in missing_platform_tokens:
        findings.append(
            Finding(
                "error",
                "missing-platform-token",
                f"Official platform token `{token}` is missing from the platform reference.",
                str(platform_reference_path.relative_to(REPO_ROOT)),
            )
        )

    for path, signatures in docs_to_scan:
        for name, _args, _ret in signatures:
            if not is_core_engine_signature(name):
                continue
            checked_entries.append((str(path.relative_to(REPO_ROOT)), name))
            if name in manifest_signatures:
                continue
            if name.lower() in lower_to_actual:
                findings.append(
                    Finding(
                        "error",
                        "case-mismatch",
                        f"`{name}` does not match bundled manifest case; bundled manifest uses `{lower_to_actual[name.lower()]}`.",
                        str(path.relative_to(REPO_ROOT)),
                    )
                )
            else:
                findings.append(
                    Finding(
                        "error",
                        "unknown-signature",
                        f"`{name}` is documented but was not found in the bundled engine manifest.",
                        str(path.relative_to(REPO_ROOT)),
                    )
                )

    if skill_signature_count > LEAN_SKILL_SIGNATURE_LIMIT:
        findings.append(
            Finding(
                "error",
                "skill-too-many-signatures",
                f"`SKILL.md` documents {skill_signature_count} signature-style entries; keep detailed function indexes in references/ and keep the main skill lean.",
                "SKILL.md",
            )
        )

    special_rules = [
        (
            REPO_ROOT / "SKILL.md",
            r"String\.getBytes2\(str, charset\?\)\s*->\s*String",
            "error",
            "getbytes2-return-type",
            "`String.getBytes2()` is documented as `String`, but the bundled compatibility rules expect `byte[]`.",
        ),
        (
            REPO_ROOT / "references" / "functions-engine.md",
            r"String\.getBytes2\(str, charset\?\)\s*->\s*String",
            "error",
            "getbytes2-return-type",
            "`String.getBytes2()` is documented as `String`, but the bundled compatibility rules expect `byte[]`.",
        ),
        (
            REPO_ROOT / "SKILL.md",
            r"String\.htmlEncode\(str\)",
            "error",
            "htmlencode-case",
            "`String.htmlEncode()` is documented in lower camel case, but the bundled compatibility rules expose `String.HTMLEncode()`.",
        ),
        (
            REPO_ROOT / "references" / "functions-engine.md",
            r"String\.htmlEncode\(str\)",
            "error",
            "htmlencode-case",
            "`String.htmlEncode()` is documented in lower camel case, but the bundled compatibility rules expose `String.HTMLEncode()`.",
        ),
        (
            REPO_ROOT / "SKILL.md",
            r"Boolean\.X\(value\)",
            "error",
            "boolean-x-namespace",
            "`Boolean.X()` is documented, but the bundled compatibility rules only expose the global alias `X()`.",
        ),
        (
            REPO_ROOT / "references" / "functions-engine.md",
            r"Boolean\.X\(value\)",
            "error",
            "boolean-x-namespace",
            "`Boolean.X()` is documented, but the bundled compatibility rules only expose the global alias `X()`.",
        ),
        (
            REPO_ROOT / "SKILL.md",
            r"DateDiff\(d1, d2\)",
            "error",
            "date-global-alias",
            "`DateDiff`/`DateAdd` style global helpers are documented, but no matching global aliases exist in the bundled manifest.",
        ),
        (
            REPO_ROOT / "references" / "functions-engine.md",
            r"DateDiff\(d1, d2\)",
            "error",
            "date-global-alias",
            "`DateDiff`/`DateAdd` style global helpers are documented, but no matching global aliases exist in the bundled manifest.",
        ),
        (
            REPO_ROOT / "SKILL.md",
            r"JwkToRSAPrivateKey\(jwk\)\s*->\s*PrivateKey",
            "error",
            "jwk-return-type",
            "`JwkToRSAPrivateKey()` is documented as `PrivateKey`, but the bundled compatibility rules expect a PEM string.",
        ),
    ]

    for path, pattern, severity, code, message in special_rules:
        text = path.read_text(encoding="utf-8")
        if re.search(pattern, text):
            findings.append(Finding(severity, code, message, str(path.relative_to(REPO_ROOT))))

    example_rules = [
        (
            REPO_ROOT / "references" / "patterns.md",
            r'Hash\.HmacSHA256\(\s*"[^"]+"\s*,\s*"[^"]+"\s*\)',
            "error",
            "hmac-string-args",
            "HMAC example passes raw strings, but the bundled compatibility rules require `byte[]`.",
        ),
        (
            REPO_ROOT / "references" / "conventions.md",
            r"parseInt 不是此 DSL 的函数",
            "warn",
            "bare-parseint",
            "The guidance bans bare `parseInt()`, but the bundled compatibility rules also support `Number.parseInt()`; wording should be narrowed to the bare global form.",
        ),
        (
            REPO_ROOT / "SKILL.md",
            r"不是 `parseInt\(\)` 等",
            "warn",
            "parseint-wording",
            "The anti-hallucination rule should distinguish bare `parseInt()` from bundled-supported `Number.parseInt()`.",
        ),
    ]

    for path, pattern, severity, code, message in example_rules:
        text = path.read_text(encoding="utf-8")
        if re.search(pattern, text):
            findings.append(Finding(severity, code, message, str(path.relative_to(REPO_ROOT))))

    exact_matches = 0
    for _location, signature in checked_entries:
        if signature in manifest_signatures:
            exact_matches += 1
    return {
        "checked_signature_count": len(checked_entries),
        "exact_match_count": exact_matches,
        "manifest_signature_count": len(manifest_signatures),
        "platform_reference_token_count": len(platform_tokens),
        "missing_platform_token_count": len(missing_platform_tokens),
        "skill_signature_count": skill_signature_count,
        "findings": [asdict(finding) for finding in findings],
        "manifest_index": manifest_index,
    }


def audit_examples() -> dict[str, object]:
    preflight = bundle_findings(require_jar=True)
    if any(finding.severity == "error" for finding in preflight):
        return {
            "file_count": len(doc_paths()),
            "checked_block_count": 0,
            "passed_block_count": 0,
            "failed_block_count": len(preflight),
            "failures": [
                {
                    "location": finding.location,
                    "fence_index": 0,
                    "start_line": 0,
                    "message": finding.message,
                }
                for finding in preflight
            ],
        }

    files = doc_paths()
    failures: list[dict[str, object]] = []
    checked_count = 0
    passed_count = 0

    for path in files:
        text = path.read_text(encoding="utf-8")
        relative = str(path.relative_to(REPO_ROOT))
        for index, match in enumerate(JAVASCRIPT_FENCE_RE.finditer(text), 1):
            checked_count += 1
            block = match.group(1)
            start_line = text[: match.start()].count("\n") + 1
            runtime_result = runtime_compile(block)
            if runtime_result["status"] == "pass":
                passed_count += 1
                continue
            message = runtime_result["error"] or runtime_result["output"] or "Runtime compile failed."
            failures.append(
                {
                    "location": relative,
                    "fence_index": index,
                    "start_line": start_line,
                    "message": message.splitlines()[0],
                }
            )

    return {
        "file_count": len(files),
        "checked_block_count": checked_count,
        "passed_block_count": passed_count,
        "failed_block_count": len(failures),
        "failures": failures,
    }


def audit_curated_cases() -> dict[str, object]:
    preflight = bundle_findings(require_jar=True)
    if any(finding.severity == "error" for finding in preflight):
        return {
            "case_count": 0,
            "passed_case_count": 0,
            "failed_case_count": len(preflight),
            "engine_runnable_count": 0,
            "mode_counts": {mode: 0 for mode in sorted(CURATED_VALIDATION_MODES)},
            "failures": [
                {
                    "id": "bundle",
                    "location": finding.location,
                    "message": finding.message,
                }
                for finding in preflight
            ],
        }

    manifest = load_curated_case_manifest()
    cases = manifest["cases"]
    failures: list[dict[str, object]] = []
    passed_count = 0
    seen_ids: set[str] = set()
    mode_counts = {mode: 0 for mode in sorted(CURATED_VALIDATION_MODES)}
    engine_runnable_count = 0

    for index, raw_case in enumerate(cases, 1):
        if not isinstance(raw_case, dict):
            failures.append(
                {
                    "id": f"case#{index}",
                    "location": str(CURATED_CASES_PATH.relative_to(REPO_ROOT)),
                    "message": "Curated case entry must be an object.",
                }
            )
            continue

        case_id = str(raw_case.get("id", f"case#{index}"))
        script_path = str(raw_case.get("script_path", ""))
        location = script_path or str(CURATED_CASES_PATH.relative_to(REPO_ROOT))

        def fail(message: str) -> None:
            failures.append({"id": case_id, "location": location, "message": message})

        required_fields = ("id", "intent", "context", "script_path", "validation_mode", "notes")
        missing_fields = [
            field
            for field in required_fields
            if not isinstance(raw_case.get(field), str) or not str(raw_case.get(field)).strip()
        ]
        if missing_fields:
            fail(f"Missing required string fields: {', '.join(missing_fields)}.")
            continue

        if case_id in seen_ids:
            fail("Duplicate curated case id.")
            continue
        seen_ids.add(case_id)

        validation_mode = str(raw_case["validation_mode"])
        if validation_mode not in CURATED_VALIDATION_MODES:
            fail(
                "Unsupported validation_mode; expected one of "
                + ", ".join(sorted(CURATED_VALIDATION_MODES))
                + "."
            )
            continue
        mode_counts[validation_mode] += 1

        context = str(raw_case["context"])
        script_file = resolve_curated_case_path(script_path)
        if not script_file.exists():
            fail("Referenced script_path does not exist.")
            continue
        script = script_file.read_text(encoding="utf-8")
        if not script.strip():
            fail("Referenced script is empty.")
            continue

        if validation_mode in {"engine_compile", "engine_run"}:
            engine_runnable_count += 1
            if context != "engine":
                fail("Engine validation modes must use `context: engine`.")
                continue
        elif validation_mode == "mapping_static" and context != "data_mapping":
            fail("mapping_static cases must use `context: data_mapping`.")
            continue

        if validation_mode == "engine_compile":
            payload = check_script_with_runtime(script, "engine", True)
            if payload["status"] != "pass":
                findings = payload.get("findings", [])
                runtime = payload.get("runtime") or {}
                if findings:
                    fail(str(findings[0]["message"]))
                else:
                    fail(str(runtime.get("error") or runtime.get("output") or "Engine compile failed."))
                continue

        elif validation_mode == "engine_run":
            payload = check_script(script, "engine")
            if payload["status"] != "pass":
                findings = payload.get("findings", [])
                fail(str(findings[0]["message"]) if findings else "Engine preflight failed.")
                continue
            bindings_json_path = raw_case.get("bindings_json_path")
            bindings_json = None
            if bindings_json_path is not None:
                if not isinstance(bindings_json_path, str) or not bindings_json_path.strip():
                    fail("bindings_json_path must be a non-empty string when provided.")
                    continue
                resolved_bindings = resolve_curated_case_path(bindings_json_path)
                if not resolved_bindings.exists():
                    fail("bindings_json_path does not exist.")
                    continue
                bindings_json = str(resolved_bindings)
            runtime_result = run_script_with_runtime(script, bindings_json)
            if runtime_result["status"] != "pass":
                fail(str(runtime_result["error"] or runtime_result["output"] or "Engine run failed."))
                continue
            expected_output = raw_case.get("expected_output")
            if expected_output is not None and runtime_result["output"] != expected_output:
                fail(
                    f"Expected runtime output `{expected_output}`, but got `{runtime_result['output']}`."
                )
                continue

        elif validation_mode == "mapping_static":
            payload = check_mapping_expression(script)
            if payload["status"] == "fail":
                findings = payload.get("findings", [])
                fail(str(findings[0]["message"]) if findings else "Mapping validation failed.")
                continue

        else:
            if context == "engine":
                fail("reference_only cases must use a non-engine context.")
                continue
            platform_dependencies = collect_platform_dependencies(script)
            if not platform_dependencies["has_dependency"]:
                fail(
                    "reference_only script must contain an explicit platform dependency marker such as src/tar/$process/#request/cn, or a known platform namespace/global."
                )
                continue
            payload = check_script(script, "platform")
            if payload["status"] == "fail":
                findings = payload.get("findings", [])
                fail(str(findings[0]["message"]) if findings else "Reference-only preflight failed.")
                continue

        passed_count += 1

    return {
        "case_count": len(cases),
        "passed_case_count": passed_count,
        "failed_case_count": len(failures),
        "engine_runnable_count": engine_runnable_count,
        "mode_counts": mode_counts,
        "failures": failures,
    }


def audit_bundle() -> dict[str, object]:
    skill = audit_skill()
    examples = audit_examples()
    runtime = run_runtime_selftest()
    curated = audit_curated_cases()

    failures: list[dict[str, object]] = []
    if skill["findings"]:
        for finding in skill["findings"]:
            failures.append(
                {
                    "component": "audit-skill",
                    "location": finding["location"],
                    "message": finding["message"],
                }
            )
    if examples["failures"]:
        for failure in examples["failures"]:
            failures.append(
                {
                    "component": "audit-examples",
                    "location": failure["location"],
                    "message": failure["message"],
                }
            )
    if runtime["status"] != "pass":
        failures.append(
            {
                "component": "runtime-selftest",
                "location": "bundle",
                "message": runtime["error"] or runtime["output"] or "Runtime selftest failed.",
            }
        )
    if curated["failures"]:
        for failure in curated["failures"]:
            failures.append(
                {
                    "component": "audit-curated-cases",
                    "location": failure["location"],
                    "message": failure["message"],
                }
            )

    return {
        "status": "pass" if not failures else "fail",
        "audit_skill": skill,
        "audit_examples": examples,
        "runtime_selftest": runtime,
        "audit_curated_cases": curated,
        "failure_count": len(failures),
        "failures": failures,
    }


def looks_like_mapping_expression(value: str | ScriptAnalysis) -> bool:
    expression = analyze(value).code.strip()
    if not expression or "\n" in expression or "\r" in expression:
        return False
    if expression.startswith("#{") and expression.endswith("}"):
        return True
    if "::" in expression:
        return True
    if expression in MAPPING_SIMPLE_OPERATORS:
        return True
    if MAPPING_INDEX_SELECTOR_RE.fullmatch(expression) or MAPPING_FIELD_SELECTOR_RE.fullmatch(expression):
        return True
    call = MAPPING_CALL_RE.fullmatch(expression)
    return bool(call and call.group("name") in MAPPING_CALL_OPERATORS)


def embedded_mapping_finding() -> Finding:
    return Finding("error", "embedded-mapping-unsupported",
                   "本地工具未覆盖 <%...%> 容器。保留原容器，按实际上下文单独预检内层脚本，完整映射需在目标编辑器验证。",
                   "mapping")


def check_mapping_expression(value: str) -> dict[str, object]:
    expression = value.strip()
    findings: list[Finding] = []
    if expression.startswith("<%"):
        findings.append(embedded_mapping_finding())
    elif not expression:
        findings.append(Finding("error", "empty-mapping-expression", "映射表达式不能为空。", "mapping"))
    elif "\n" in expression or "\r" in expression:
        findings.append(
            Finding("error", "multiline-mapping-expression", "映射表达式必须是单个字段值。", "mapping")
        )
    else:
        macro = MAPPING_DIRECT_MACRO_RE.fullmatch(expression)
        if expression.startswith("#{"):
            if macro is None:
                findings.append(
                    Finding(
                        "error",
                        "unknown-mapping-macro",
                        "未知的直接赋值/过滤宏；使用官方 `#{new_*}`、`#{now}`、`#{today}` 或 `#{now-<n><unit>}` 形式。",
                        "mapping",
                    )
                )
            elif macro.group("bostype") is not None:
                bostype = macro.group("bostype").strip()
                if not re.fullmatch(r"[0-9A-Fa-f]{8}", bostype):
                    findings.append(
                        Finding(
                            "warn",
                            "unverified-bostype",
                            "`new_boid` 的 BOSTYPE 应由目标 EAS/BOS 实体证据确认，通常为 8 位十六进制值。",
                            "mapping",
                        )
                    )
            elif macro.group("timespan") is not None:
                findings.append(
                    Finding(
                        "warn",
                        "unresolved-timespan",
                        "将 `TIMESPAN` 替换为 `1day`、`2hour`、`3minute` 等实际范围。",
                        "mapping",
                    )
                )
        else:
            operators = expression.split("::")
            for index, operator in enumerate(operators, 1):
                token = operator.strip()
                if not token:
                    findings.append(
                        Finding(
                            "error",
                            "empty-mapping-operator",
                            f"第 {index} 个聚合运算为空。",
                            "mapping",
                        )
                    )
                    continue
                if token in MAPPING_SIMPLE_OPERATORS:
                    continue
                index_selector = MAPPING_INDEX_SELECTOR_RE.fullmatch(token)
                if index_selector:
                    if not index_selector.group("index").lstrip("-").strip("0"):
                        findings.append(
                            Finding(
                                "error",
                                "zero-mapping-selector",
                                "分录选择器从 `[1]` 或 `[-1]` 开始，`[0]` 没有官方语义。",
                                "mapping",
                            )
                        )
                    continue
                selector = MAPPING_FIELD_SELECTOR_RE.fullmatch(token)
                if selector:
                    if not selector["field"].strip() or not selector["value"].strip():
                        findings.append(Finding("error", "invalid-mapping-condition",
                                                "分录条件缺少字段名或比较值。", "mapping"))
                    continue
                call = MAPPING_CALL_RE.fullmatch(token)
                if call and call.group("name") in MAPPING_CALL_OPERATORS:
                    name = call.group("name")
                    args = call.group("args").strip()
                    if not args:
                        findings.append(
                            Finding(
                                "error",
                                "missing-mapping-argument",
                                f"`{name}` 缺少官方表达式要求的参数。",
                                "mapping",
                            )
                        )
                    elif name in {"if", "null_if"} and not all(part.strip() for part in args.partition("=")):
                        findings.append(
                            Finding(
                                "error",
                                "invalid-mapping-condition",
                                f"`{name}` 必须使用 `field=value` 条件。",
                                "mapping",
                            )
                        )
                    continue
                findings.append(
                    Finding(
                        "error",
                        "unknown-mapping-operator",
                        f"第 {index} 个聚合运算不在官方映射表达式目录中或格式错误。",
                        "mapping",
                    )
                )

    status = "pass"
    if any(finding.severity == "error" for finding in findings):
        status = "fail"
    elif findings:
        status = "warn"
    return {
        "mode": "mapping",
        "status": status,
        "finding_count": len(findings),
        "findings": [asdict(finding) for finding in findings],
    }


SQL_BIND_CALLS = {"query_value", "query_row", "query_row2", "query_list", "query_list2",
                  "query_column", "execute_update", "execute_batch"}


def literal_items(expression: str, opening: str = "[") -> list[str] | None:
    """Read a full literal only. Leave computed lists and ambiguous shapes to runtime."""
    if not expression.startswith(opening):
        return None
    # The parent analysis already removed comments. Mask strings before scanning commas.
    view = source_views(expression)
    if view.unterminated_string:
        return None
    closing = {"[": "]", "{": "}", "(": ")"}
    stack = []
    items = []
    start = 1
    for index, char in enumerate(view.code):
        if char in closing:
            stack.append(closing[char])
        elif char in "])}":
            if not stack or char != stack.pop():
                return None
            if not stack and index != len(expression) - 1:
                return None
        elif char == "," and len(stack) == 1:
            items.append(expression[start:index].strip())
            start = index + 1
    if stack:
        return None
    if expression[start:-1].strip():
        items.append(expression[start:-1].strip())
    if any(not item or item.startswith("...") for item in items):
        return None
    return items


STRING_LITERAL = re.compile(r"""(?:'[^'\\]*'|"[^"\\]*")""")


def scalar_or_map(value: str) -> bool:
    return bool(STRING_LITERAL.fullmatch(value)
                or re.fullmatch(r"-?\d+(?:\.\d+)?|null|true|false", value)
                or literal_items(value, "{") is not None)


def binding_issue(analysis: ScriptAnalysis, name: str, position: int, parts: list[str]) -> tuple[str, str] | None:
    if len(parts) not in (2, 3, 4):
        return None
    sql = parts[1]
    params = parts[2] if len(parts) >= 3 else "[]"
    typed = literal_items(parts[3]) if len(parts) == 4 else None
    values = literal_items(params)
    rows = []
    if name == "execute_batch":
        if len(parts) == 2 or scalar_or_map(params):
            return "batch", "批量操作需要二维值列表。"
        query = re.match(r"(query_list2?)\s*\(", params)
        if (query and not analysis.is_local(query[1], position)
                and literal_items(params[query.end() - 1:], "(") is not None):
            return "batch", "先按占位符顺序把查询记录转换为二维值列表。"
        for row in values or []:
            if scalar_or_map(row):
                return "batch", "批量参数的每行必须是值列表。"
            rows.append(literal_items(row))
    else:
        rows.append(values)
    if typed and any(STRING_LITERAL.fullmatch(t) for t in typed):
        return "type", "类型列表应使用平台类型常量。"
    widths = {len(row) for row in rows + [typed] if row is not None}
    if not widths:
        return None
    if STRING_LITERAL.fullmatch(sql):
        # Bracket/backtick identifiers, JSON operators and templates need dialect evidence.
        text = sql[1:-1]
        try:
            _, count, masked = scan_sql(text)
        except ContractError:
            pass
        else:
            # A marker following an identifier may be an operator (for example JSON existence).
            if not re.search(r"[\[\]$\x60]|\?[?&|]|[\w)\]]\s*\?|#\{", masked):
                widths.add(count)
    if len(widths) > 1:
        return "width", "核对 SQL 占位符、每行参数和类型列表的数量。"
    return None


def sql_binding_findings(analysis: ScriptAnalysis) -> list[Finding]:
    findings = []
    for call in analysis.global_calls:
        if call.name not in SQL_BIND_CALLS:
            continue
        start = analysis.code.index("(", call.start)
        if start not in analysis.pairs:
            continue
        args = literal_items(analysis.views.literals[start:analysis.pairs[start] + 1], "(")
        issue = binding_issue(analysis, call.name, call.start, args) if args else None
        if issue:
            code, message = issue
            line = analysis.code.count("\n", 0, call.start) + 1
            findings.append(Finding("error", "sql-bind-" + code, message, f"script:{line}"))
    return findings


def platform_sql_findings(script: str | ScriptAnalysis) -> list[Finding]:
    findings: list[Finding] = []
    analysis = analyze(script)
    matches = re.finditer(r"\b(?:var\s+)?[A-Za-z_$][A-Za-z0-9_$]*[Ss][Qq][Ll]\s*=\s*['\"][^;]*['\"]\s*\+", analysis.views.literals, re.S)
    if any(analysis.code_match(match) for match in matches):
        findings.append(
            Finding(
                "warn",
                "platform-sql-concat",
                "官方平台节点兼容默认值是把 SQL 写成单个字符串；本地 engine 接受 `+` 拼接不等于目标平台已验证。",
                "script",
            )
        )
    return findings


def platform_catalog_findings(script: str | ScriptAnalysis) -> list[Finding]:
    analysis = analyze(script)
    payload = load_platform_manifest()
    findings: list[Finding] = []
    for name in payload["deprecated"]:
        if any(call.name == name for call in analysis.global_calls):
            findings.append(
                Finding(
                    "warn",
                    "deprecated-platform-api",
                    f"`{name}()` 已由官方速查标为废弃；维护旧脚本时保留识别，新代码改用目标版本确认的 `OpenAPI.*` API。",
                    "script",
                )
            )
    for resource_name in payload["resources"]["declared_unavailable"]:
        if analysis.references_name(resource_name):
            findings.append(
                Finding(
                    "warn",
                    "platform-resource-unavailable",
                    f"官方随附速查将 `{resource_name}` 标为暂不支持/未开发；目标版本有新证据时可覆盖该状态。",
                    "script",
                )
            )
    return findings


def check_script(script: str, mode: str) -> dict[str, object]:
    if mode == "mapping":
        return check_mapping_expression(script)
    if mode == "general":
        mode = "platform"

    manifest_index = load_manifest()
    platform_manifest = load_platform_manifest()
    findings: list[Finding] = bundle_findings()

    analysis = analyze(script)
    if not analysis.views.literals.strip():
        findings.append(Finding("error", "empty-script", "缺少脚本内容。", "script"))
    elif analysis.code.lstrip().startswith("<%"):
        findings.append(embedded_mapping_finding())
    elif looks_like_mapping_expression(analysis):
        findings.append(
            Finding(
                "error",
                "mapping-expression-profile",
                "检测到数据集成映射表达式；改用 `check-script --mode mapping`，不要送入脚本 engine/platform 校验。",
                "script",
            )
        )

    findings.extend(analysis.balance_findings())
    findings.extend(bizquery_connection_findings(analysis))
    if mode == "platform":
        findings.extend(platform_sql_findings(analysis))
        findings.extend(sql_binding_findings(analysis))
        findings.extend(platform_catalog_findings(analysis))

    platform_dependencies = collect_platform_dependencies(analysis)
    findings.extend(call_findings(analysis, mode, manifest_index, platform_manifest,
        IGNORE_GLOBAL_CALLS, ENGINE_EXTERNAL_GLOBALS, ENGINE_EXTERNAL_NAMESPACES))

    if platform_dependencies["has_dependency"]:
        if mode == "engine":
            findings.append(
                Finding(
                    "error",
                    "external-resource",
                    build_platform_dependency_message("engine", platform_dependencies),
                    "script",
                )
            )
        else:
            findings.append(
                Finding(
                    "warn",
                    "platform-reference-only",
                    build_platform_dependency_message("platform", platform_dependencies),
                    "script",
                )
            )

    for call in analysis.global_calls:
        if call.name not in {"parseInt", "parseLong", "parseDouble", "parseDecimal"}:
            continue
        bare_name = call.name
        findings.append(
            Finding(
                "warn",
                "bare-parse",
                f"Bare `{bare_name}()` is ambiguous; prefer `I()/L()/D()/N()` or `Number.{bare_name}()`.",
                "script",
            )
        )

    if any(call.receiver == "Hash" and not call.partial_receiver
           and not analysis.is_local("Hash", call.start)
           and HMAC_STRING_ARGS_RE.match(analysis.views.literals, call.start)
           for call in analysis.calls):
        findings.append(
            Finding(
                "error",
                "hmac-string-args",
                "HMAC calls must pass `byte[]`; use `String.getBytes()` or `String.getBytes2()` first.",
                "script",
            )
        )

    status = "pass"
    if any(f.severity == "error" for f in findings):
        status = "fail"
    elif findings:
        status = "warn"

    return {
        "mode": mode,
        "status": status,
        "finding_count": len(findings),
        "findings": [asdict(finding) for finding in findings],
    }


def run_runtime_selftest() -> dict[str, object]:
    result = subprocess.run(
        [sys.executable, str(REAL_SCRIPT_RUNTIME), "selftest"],
        text=True,
        capture_output=True,
    )
    output = (result.stdout or "").strip()
    error = (result.stderr or "").strip()
    status = "pass" if result.returncode == 0 else "fail"
    return {
        "status": status,
        "returncode": result.returncode,
        "output": output,
        "error": error,
    }


def runtime_compile(script: str) -> dict[str, object]:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".iscb", delete=False) as handle:
        handle.write(script)
        temp_path = Path(handle.name)
    try:
        result = subprocess.run(
            [sys.executable, str(REAL_SCRIPT_RUNTIME), "compile", str(temp_path)],
            text=True,
            capture_output=True,
        )
    finally:
        temp_path.unlink(missing_ok=True)

    output = (result.stdout or "").strip()
    error = (result.stderr or "").strip()
    status = "pass" if result.returncode == 0 else "fail"
    return {
        "status": status,
        "returncode": result.returncode,
        "output": output,
        "error": error,
    }


def runtime_eval(script: str, bindings_json: str | None = None) -> dict[str, object]:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".iscb", delete=False) as handle:
        handle.write(script)
        temp_path = Path(handle.name)
    try:
        args = [sys.executable, str(REAL_SCRIPT_RUNTIME), "eval", str(temp_path)]
        if bindings_json:
            args.extend(["--bindings-json", bindings_json])
        result = subprocess.run(
            args,
            text=True,
            capture_output=True,
        )
    finally:
        temp_path.unlink(missing_ok=True)

    output = (result.stdout or "").strip()
    error = (result.stderr or "").strip()
    status = "pass" if result.returncode == 0 else "fail"
    return {
        "status": status,
        "returncode": result.returncode,
        "output": output,
        "error": error,
    }


def run_script_with_runtime(script: str, bindings_json: str | None = None) -> dict[str, object]:
    runtime_result = runtime_eval(script, bindings_json)
    return {
        "status": runtime_result["status"],
        "returncode": runtime_result["returncode"],
        "output": runtime_result["output"],
        "error": runtime_result["error"],
    }


def check_script_with_runtime(script: str, mode: str, runtime: bool) -> dict[str, object]:
    payload = check_script(script, mode)
    if not runtime:
        return payload
    if mode != "engine":
        payload["runtime"] = None
        payload["findings"].append(asdict(Finding(
            "warn", "runtime-not-applicable", "仅 engine 支持本地编译。此次只做静态检查。", payload["mode"])))
        payload["finding_count"] = len(payload["findings"])
        if payload["status"] == "pass":
            payload["status"] = "warn"
        return payload

    runtime_result = None
    if payload["status"] != "fail":
        runtime_result = runtime_compile(script)
        if runtime_result["status"] != "pass":
            message = runtime_result["error"] or runtime_result["output"] or "Runtime compile failed."
            findings = list(payload["findings"])
            findings.append(
                asdict(
                    Finding(
                        "error",
                        "runtime-compile-failed",
                        f"Real Script runtime compile failed: {message}",
                        "script",
                    )
                )
            )
            payload["findings"] = findings
            payload["finding_count"] = len(findings)
            payload["status"] = "fail"

    payload["runtime"] = runtime_result
    return payload


def print_text(payload: dict[str, object], command: str) -> None:
    if command == "index":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if command == "audit-skill":
        findings = payload["findings"]
        print(
            f"checked_signatures={payload['checked_signature_count']} "
            f"skill_signatures={payload['skill_signature_count']} "
            f"exact_matches={payload['exact_match_count']} "
            f"manifest_signatures={payload['manifest_signature_count']} "
            f"platform_tokens={payload['platform_reference_token_count']}"
        )
        if not findings:
            print("findings=0")
            return
        print(f"findings={len(findings)}")
        for finding in findings:
            print(
                f"[{finding['severity'].upper()}] {finding['code']} "
                f"{finding['location']}: {finding['message']}"
            )
        return
    if command == "audit-examples":
        print(
            f"files={payload['file_count']} "
            f"checked_blocks={payload['checked_block_count']} "
            f"passed_blocks={payload['passed_block_count']}"
        )
        if not payload["failures"]:
            print("failures=0")
            return
        print(f"failures={payload['failed_block_count']}")
        for failure in payload["failures"]:
            print(
                f"[FAIL] {failure['location']} fence#{failure['fence_index']} "
                f"line={failure['start_line']}: {failure['message']}"
            )
        return
    if command == "audit-curated-cases":
        print(
            f"cases={payload['case_count']} "
            f"passed_cases={payload['passed_case_count']} "
            f"engine_runnable={payload['engine_runnable_count']}"
        )
        print(
            "mode_counts="
            + ",".join(f"{mode}:{count}" for mode, count in sorted(payload["mode_counts"].items()))
        )
        if not payload["failures"]:
            print("failures=0")
            return
        print(f"failures={payload['failed_case_count']}")
        for failure in payload["failures"]:
            print(f"[FAIL] {failure['id']} {failure['location']}: {failure['message']}")
        return
    if command == "audit-bundle":
        print(f"status={payload['status']} failures={payload['failure_count']}")
        print(
            f"audit_skill_findings={len(payload['audit_skill']['findings'])} "
            f"audit_examples_failures={payload['audit_examples']['failed_block_count']} "
            f"runtime_selftest={payload['runtime_selftest']['status']} "
            f"curated_case_failures={payload['audit_curated_cases']['failed_case_count']}"
        )
        if not payload["failures"]:
            return
        for failure in payload["failures"]:
            print(f"[FAIL] {failure['component']} {failure['location']}: {failure['message']}")
        return
    if command == "runtime-selftest":
        print(f"status={payload['status']} returncode={payload['returncode']}")
        if payload["output"]:
            print(payload["output"])
        if payload["error"]:
            print(payload["error"])
        return
    if command == "run-script":
        print(f"status={payload['status']} returncode={payload['returncode']}")
        if payload["output"]:
            print("return_value:")
            print(payload["output"])
        if payload["error"]:
            print("runtime_error:")
            print(payload["error"])
        return
    if command == "check-script":
        runtime = payload.get("runtime")
        runtime_text = ""
        if runtime is not None:
            runtime_text = f" runtime={runtime['status']}"
        print(
            f"status={payload['status']} mode={payload['mode']} findings={payload['finding_count']}{runtime_text}"
        )
        for finding in payload["findings"]:
            print(f"[{finding['severity'].upper()}] {finding['code']}: {finding['message']}")
        if runtime:
            if runtime["output"]:
                print(runtime["output"])
            if runtime["error"]:
                print(runtime["error"])


def load_script(args: argparse.Namespace) -> str:
    if args.stdin:
        return sys.stdin.read()
    if args.path:
        return Path(args.path).read_text(encoding="utf-8")
    raise SystemExit("script input is required")


def result_exit_code(payload: dict[str, object], command: str) -> int:
    if command == "index":
        return 0
    if command == "audit-skill":
        return 1 if payload["findings"] else 0
    if command == "audit-examples":
        return 1 if payload["failures"] else 0
    if command == "audit-curated-cases":
        return 1 if payload["failures"] else 0
    return 1 if payload.get("status") == "fail" else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit and validate the ISCB skill against its bundled engine manifest and jar runtime."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    index_parser = subparsers.add_parser("index", help="Dump the bundled engine api manifest.")
    index_parser.add_argument("--format", choices=("text", "json"), default="text")

    audit_parser = subparsers.add_parser("audit-skill", help="Audit engine docs against the bundled manifest.")
    audit_parser.add_argument("--format", choices=("text", "json"), default="text")

    examples_parser = subparsers.add_parser(
        "audit-examples", help="Compile all markdown javascript examples with the real Script runtime."
    )
    examples_parser.add_argument("--format", choices=("text", "json"), default="text")

    curated_parser = subparsers.add_parser(
        "audit-curated-cases", help="Audit curated regression cases and run the required validation mode for each."
    )
    curated_parser.add_argument("--format", choices=("text", "json"), default="text")

    bundle_parser = subparsers.add_parser(
        "audit-bundle", help="Run audit-skill, audit-examples, runtime-selftest, and curated case regression."
    )
    bundle_parser.add_argument("--format", choices=("text", "json"), default="text")

    check_parser = subparsers.add_parser(
        "check-script", help="Static-check an engine script, platform reference script, or mapping expression."
    )
    check_parser.add_argument("path", nargs="?", help="Path to a script file.")
    check_parser.add_argument("--stdin", action="store_true", help="Read script from stdin.")
    check_parser.add_argument(
        "--mode", choices=("engine", "platform", "mapping", "general"), default="engine"
    )
    check_parser.add_argument("--runtime", action="store_true", help="Compile engine scripts with the bundled JAR without executing them.")
    check_parser.add_argument("--format", choices=("text", "json"), default="text")

    runtime_parser = subparsers.add_parser("runtime-selftest", help="Run real Script runtime self-tests.")
    runtime_parser.add_argument("--format", choices=("text", "json"), default="text")

    run_parser = subparsers.add_parser("run-script", help="Run a Script and print its actual return value or runtime error.")
    run_parser.add_argument("path", nargs="?", help="Path to a script file.")
    run_parser.add_argument("--stdin", action="store_true", help="Read script from stdin.")
    run_parser.add_argument("--bindings-json", help="Path to a JSON object file used as eval bindings.")
    run_parser.add_argument("--format", choices=("text", "json"), default="text")

    args = parser.parse_args(argv)

    if args.command == "index":
        payload = load_manifest()
    elif args.command == "audit-skill":
        payload = audit_skill()
    elif args.command == "audit-examples":
        payload = audit_examples()
    elif args.command == "audit-curated-cases":
        payload = audit_curated_cases()
    elif args.command == "audit-bundle":
        payload = audit_bundle()
    elif args.command == "runtime-selftest":
        payload = run_runtime_selftest()
    elif args.command == "run-script":
        payload = run_script_with_runtime(load_script(args), args.bindings_json)
    else:
        payload = check_script_with_runtime(load_script(args), args.mode, args.runtime)

    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_text(payload, args.command)
    return result_exit_code(payload, args.command)


if __name__ == "__main__":
    raise SystemExit(main())
