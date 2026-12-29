#!/usr/bin/env python3
"""Write a compact, redacted Kingdee review report from local JSON findings."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

# Keep the upstream masking pattern without importing unrelated target-scope tooling.
SENSITIVE_HEADER_PARTS = re.compile(
    r"authorization|cookie|token|csrf|secret|password|passwd|credential|apikey|accesskey|tenant|accountid|session"
)


SEVERITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Info": 4}
REDACTED = "[redacted]"
LABEL = re.compile(r"""(?<![\w.-])([\w.-]+)["']?\s*[:=：]""")
PRIVATE_TEXT = re.compile(
    r"(?i)https?://|\bbearer\s+\S+|\bbasic\s+[A-Za-z0-9+/]{8,}={0,2}"
    r"|(?:密码|口令|凭据|令牌|租户|账套|会话)\s*(?:ID|编号|标识)?\s*[:=：]"
)
SOURCE_LOCATION = re.compile(
    r"(?<![\w.-])(?:[\w.-]+[/\\])*[\w.-]+\."
    r"(?:java|kt|kts|groovy|py|js|mjs|cjs|ts|tsx|jsx|vue|xml|json|ya?ml|properties|sql)"
    r":\d+(?::\d+|-\d+)?(?![a-z0-9_])", re.I
)
MARKDOWN = str.maketrans({"|": r"\|", "\\": "&#92;", "`": "&#96;", "[": "&#91;", "]": "&#93;"})


def load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("input JSON must be an object")
    return data


def md_escape(value: object) -> str:
    """Render one summary field. Never stringify structured evidence or a raw message."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return REDACTED
    text = str(value).strip()
    if len(text.splitlines()) > 1 or text.startswith(("{", "[")) or PRIVATE_TEXT.search(text):
        return REDACTED
    # TokenService.java:27 is a code reference, not a header assignment.
    for match in LABEL.finditer(SOURCE_LOCATION.sub(" ", text)):
        key = re.sub(r"[_.-]", "", match[1]).casefold()
        if SENSITIVE_HEADER_PARTS.search(key) or key in {"pwd", "sid", "location", "contentlocation"}:
            # Mask the entire field, including spaces in authorization values and cookie pairs.
            return REDACTED
    return html.escape(text, quote=False).translate(MARKDOWN)


def evidence_summary(item: dict) -> object:
    if "evidenceSummary" in item:
        return item["evidenceSummary"]
    evidence = item.get("evidence")
    if evidence is None or evidence == "":
        return ""
    # A legacy evidence field may contain an opaque response with no recognizable keys.
    return evidence if isinstance(evidence, str) and SOURCE_LOCATION.fullmatch(evidence) else REDACTED


def render_report(data: dict) -> str:
    items = data.get("findings", [])
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("findings must be an array of objects")
    aliases: dict[str, str] = {}

    def target_alias(value: object) -> str:
        if value is None or value == "":
            return ""
        if not isinstance(value, str):
            return REDACTED
        return aliases.setdefault(value, f"target-{len(aliases) + 1}")

    target = target_alias(data.get("target"))
    item_targets = [target_alias(item.get("target")) for item in items]
    identifiers = set(aliases)
    for name in aliases:
        if "://" in name:
            host = urlsplit(name).hostname
            if host:
                identifiers.add(host)
    target_names = "|".join(re.escape(name) for name in sorted(identifiers, key=len, reverse=True))
    target_pattern = re.compile(r"(?<![a-z0-9_])(?:" + target_names + r")(?![a-z0-9_])", re.I) if target_names else None

    def public(value: object) -> str:
        if isinstance(value, str) and target_pattern and target_pattern.search(value):
            return REDACTED
        return md_escape(value)

    findings = []
    for item, item_target in zip(items, item_targets):
        findings.append({
            "id": public(item.get("id")),
            "severity": public(item.get("severity")) or "Info",
            "title": public(item.get("title")),
            "target": item_target,
            "verification": public(item.get("verification")) or "unverified",
            "evidence": public(evidence_summary(item)),
            "recommendation": public(item.get("recommendation")),
        })
    findings.sort(key=lambda item: SEVERITY_ORDER.get(item["severity"], 9))
    title = public(data.get("title")) or "Kingdee Security Review Report"
    mode = public(data.get("mode")) or "audit"
    scope = public(data.get("scope"))
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        f"# {title}",
        "",
        "## Summary",
        "",
        f"- Mode: `{mode}`",
        f"- Target: `{target}`",
        f"- Scope: `{scope}`",
        f"- Generated: `{now}`",
        f"- Findings: `{len(findings)}`",
        "",
        "## Findings",
        "",
        "| ID | Severity | Title | Target | Verification |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in findings:
        lines.append("| {id} | {severity} | {title} | {target} | {verification} |".format_map(item))

    for item in findings:
        lines.extend(
            [
                "",
                f"### {item['id'] or 'FINDING'} - {item['title']}",
                "",
                f"- Severity: `{item['severity']}`",
                f"- Target: `{item['target']}`",
                f"- Verification: `{item['verification']}`",
                f"- Evidence: {item['evidence']}",
                f"- Recommendation: {item['recommendation']}",
            ]
        )
    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate a redacted Markdown review from local JSON findings.")
    parser.add_argument("--input", required=True, help="JSON with title/mode/target/scope/findings. Prefer evidenceSummary.")
    parser.add_argument("--output", help="Markdown output path. Omit to print to stdout.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = render_report(load_json(args.input))
        if not args.output:
            print(report, end="")
            return 0
        path = Path(args.output)
        if path.exists() and path.samefile(args.input):
            print("Report output must differ from input.", file=sys.stderr)
            return 2
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(report)
            os.replace(temp_name, path)
        finally:
            Path(temp_name).unlink(missing_ok=True)
        print(str(path))
    except (ValueError, OSError, RecursionError):
        print("Cannot generate report. Check the JSON object, findings array and file paths.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
