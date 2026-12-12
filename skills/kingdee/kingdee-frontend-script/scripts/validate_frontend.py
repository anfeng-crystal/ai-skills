#!/usr/bin/env python3
"""Deterministic checks for Kingdee frontend JavaScript and custom CSS."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from javascript_view import EventCall, javascript_code_view


SUPPORTED_SUFFIXES = {".js": "javascript", ".jsx": "javascript", ".css": "css"}


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    path: str
    line: int


@dataclass(frozen=True)
class AnalysisWarning:
    path: str
    line: int
    reason: str


def resolve_user_path(raw_path: str, cwd: Path | None = None) -> Path:
    """Resolve native paths and relative Windows separators without guessing drives."""
    base = cwd or Path.cwd()
    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        candidate = base / candidate
    if candidate.exists():
        return candidate.resolve()
    if os.name != "nt" and "\\" in raw_path and not re.match(r"^[A-Za-z]:\\", raw_path):
        portable = Path(raw_path.replace("\\", "/")).expanduser()
        if not portable.is_absolute():
            portable = base / portable
        if portable.exists():
            return portable.resolve()
    return candidate.resolve()


def line_number(text: str, offset: int) -> int:
    return (1 + sum(text.count(c, 0, offset) for c in "\n\r\u2028\u2029")
            - text.count("\r\n", 0, offset))


def raw_event_calls(text: str) -> list[EventCall]:
    pattern = re.compile(r"\b(addEventListener|removeEventListener)\s*\(\s*(['\"])([^'\"]+)\2")
    return [EventCall(match.group(1), match.group(3), match.start()) for match in pattern.finditer(text)]


# Only compare simple references. Aliases, calls and computed members require review.
REFERENCE = r"[\w$]+(?:\s*\.\s*[\w$]+)*"
EVENT_TARGET = re.compile(rf"(?<![\w$.])({REFERENCE})\s*(?:\.|\?\.)\s*\Z")
EVENT_ARGS = re.compile(rf"\s*,\s*({REFERENCE})\s*(?:,\s*(true|false|\{{[^{{}}()]*\}})?\s*)?\)")
TIMER_TARGET = re.compile(rf"(?<![\w$.])({REFERENCE})\s*=\s*(?:(?:window|globalThis)\s*\.\s*)?\Z")
TIMER_ARG = re.compile(rf"\s*({REFERENCE})\s*\)")


def compact_ref(value: str) -> str:
    return "".join(value.split())


def event_identity(text: str, event: EventCall) -> tuple[str, str, bool] | None:
    if event.argument_end is None:
        return None
    # Limit look-behind on generated/minified input. A missing receiver after '.'
    # usually means a call or computed property, not a global event target.
    start = max(0, event.offset - 256)
    target = EVENT_TARGET.search(text, start, event.offset)
    if not target and text[start:event.offset].rstrip().endswith("."):
        return None
    args = EVENT_ARGS.match(text, event.argument_end)
    if not args:
        return None
    options = args[2] or "false"
    if options.startswith("{"):
        capture = False
        for pair in options[1:-1].split(","):
            if not pair.strip():
                continue
            key, colon, value = pair.partition(":")
            if not colon or key.strip() not in {"capture", "passive", "once", "signal"}:
                return None
            if key.strip() == "capture":
                if value.strip() not in {"true", "false"}:
                    return None
                capture = value.strip() == "true"
    else:
        capture = options == "true"
    return compact_ref(target[1]) if target else "window", compact_ref(args[1]), capture


def javascript_issues(text: str, path: str, events: list[EventCall], *,
                      warnings: list[AnalysisWarning] | None = None) -> list[Issue]:
    issues: list[Issue] = []

    def uncertain(offset: int, reason: str) -> None:
        if warnings is not None:
            warnings.append(AnalysisWarning(path, line_number(text, offset), reason))

    removed = {}
    for event in events:
        if event.operation == "removeEventListener":
            removed.setdefault(event.name, set()).add(event_identity(text, event))

    reported = set()
    additions = [e for e in events if e.operation == "addEventListener"]
    for event in additions:
        key = event_identity(text, event)
        matches = removed.get(event.name, set())
        if key is not None and key in matches:
            continue
        if matches and (key is None or None in matches):
            uncertain(event.offset, "需复核动态监听目标、回调引用和 capture 参数")
            continue
        if (event.name, key) not in reported:
            issues.append(Issue("JS001", f"事件 {event.name!r} 未按相同目标、回调和 capture 移除",
                                path, line_number(text, event.offset)))
            reported.add((event.name, key))

    cleared = set()
    for clear in re.finditer(r"\bclearInterval\s*\(", text):
        arg = TIMER_ARG.match(text, clear.end())
        cleared.add(compact_ref(arg[1]) if arg else None)
    for timer in re.finditer(r"\bsetInterval\s*\(", text):
        target = TIMER_TARGET.search(text, max(0, timer.start() - 256), timer.start())
        if target and compact_ref(target[1]) in cleared:
            continue
        if cleared and (not target or None in cleared):
            uncertain(timer.start(), "需复核定时器句柄与清理对象")
            continue
        issues.append(Issue("JS002", "setInterval 缺少对应句柄的 clearInterval 清理",
                            path, line_number(text, timer.start())))

    append = re.search(r"\b(?:appendChild|insertBefore|append)\s*\(", text)
    if append and not re.search(r"\b(?:removeChild|remove)\s*\(", text):
        issues.append(Issue("JS003", "动态插入的 DOM 缺少卸载删除动作", path, line_number(text, append.start())))

    message = next((e for e in additions if e.name == "message"), None)
    if message and not re.search(r"\b(?:event|evt|e|ev|msg|message)\s*(?:\.|\?\.)\s*origin\b(?!\s*=(?!=))", text):
        issues.append(Issue("JS004", "message 监听缺少读取来源的证据，请核对白名单", path,
                            line_number(text, message.offset)))
    return issues


def validate_javascript(text: str, path: str, *, warnings: list[AnalysisWarning] | None = None) -> list[Issue]:
    view = javascript_code_view(text)
    issues = javascript_issues(view.text, path, view.events, warnings=warnings)
    if view.limitations:
        # Preserve both scanned-code hints and the previous raw-text hints. Neither
        # is conclusive across an unclassified span; the CLI must expose partial.
        issues = list(dict.fromkeys(issues + javascript_issues(text, path, raw_event_calls(text))))
        if warnings is not None:
            warnings.extend(AnalysisWarning(path, line_number(text, item.offset), item.reason)
                            for item in view.limitations)
    return issues


def mask_css_comments(text: str, *, hide_literals: bool = False) -> str:
    """Mask comments, respecting string/escape/url tokens and source offsets."""
    def consume_escape(start: int) -> tuple[str, int]:
        cursor = start + 1
        if cursor == len(text):
            return "\ufffd", cursor
        if text[cursor] in "0123456789abcdefABCDEF":
            end = cursor
            while end < min(cursor + 6, len(text)) and text[end] in "0123456789abcdefABCDEF":
                end += 1
            value = int(text[cursor:end], 16)
            char = chr(value) if 0 < value <= 0x10FFFF and not 0xD800 <= value <= 0xDFFF else "\ufffd"
            if end < len(text) and text[end] in " \t\n\r\f":
                end += 2 if text.startswith("\r\n", end) else 1
            return char, end
        return text[cursor], cursor + 1

    masked = list(text)

    def hide(start: int, end: int) -> None:
        for pos in range(start, end):
            if text[pos] not in "\r\n":
                masked[pos] = " "

    index = 0
    quoted_url = -1
    in_attribute = False
    while index < len(text):
        char = text[index]
        if char in ("'", '"'):
            cursor = index + 1
            while cursor < len(text):
                if text[cursor] == "\\":
                    _, cursor = consume_escape(cursor)
                elif text[cursor] == char:
                    cursor += 1
                    break
                else:
                    cursor += 1
            # The platform's theme token is the only quoted value checked here.
            if hide_literals and (index == quoted_url or in_attribute or text[index:cursor] != '"themeColor"'):
                hide(index, cursor)
            index = cursor
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            end = len(text) if end == -1 else end + 2
            hide(index, end)
            index = end
            continue
        if char in "[]":
            in_attribute = char == "["
        elif char.isalnum() or char in "_-\\" or ord(char) >= 128:
            # Consume a name as a unit: escaped quotes/slashes are not delimiters.
            name: list[str] = []
            cursor = index
            while cursor < len(text):
                current = text[cursor]
                if current == "\\" and cursor + 1 < len(text) and text[cursor + 1] not in "\r\n\f":
                    decoded, end = consume_escape(cursor)
                    if hide_literals:
                        hide(cursor, end)
                    cursor = end
                    name.append(decoded)
                elif current.isalnum() or current in "_-" or ord(current) >= 128:
                    name.append(current)
                    cursor += 1
                else:
                    break
            token = "".join(name)
            if hide_literals and in_attribute and token == "themeColor":
                hide(index, cursor)
            if token.lower() == "url" and cursor < len(text) and text[cursor] == "(":
                cursor += 1
                while cursor < len(text) and text[cursor] in " \t\r\n\f":
                    cursor += 1
                if cursor < len(text) and text[cursor] in "\"'":
                    quoted_url = cursor
                elif cursor < len(text):
                    value_start = cursor
                    # Inside an unquoted URL, /* is URL content, not a comment.
                    while cursor < len(text):
                        if text[cursor] == "\\":
                            _, cursor = consume_escape(cursor)
                        elif text[cursor] == ")":
                            cursor += 1
                            break
                        else:
                            cursor += 1
                    if hide_literals:
                        hide(value_start, cursor)
            index = max(cursor, index + 1)
            continue
        index += 1
    return "".join(masked)


def validate_css(text: str, path: str) -> list[Issue]:
    text = mask_css_comments(text, hide_literals=True)
    issues: list[Issue] = []
    for match in re.finditer(r"(?m)(?:^|(?<=[;{}]))[^\S\r\n]*@[A-Za-z_-][A-Za-z0-9_-]*", text):
        issues.append(Issue("CSS001", "自定义样式不支持 at-rule", path, line_number(text, match.start())))

    for match in re.finditer(r"\$(?=[.\[>])", text):
        issues.append(Issue("CSS002", "$ 与后代或子选择器之间必须有空格", path, line_number(text, match.start())))

    for match in re.finditer(r"(?<![\w.-])themeColor(?![\w-])", text):
        issues.append(Issue("CSS003", "themeColor 必须使用单引号", path, line_number(text, match.start())))
    return issues


def iter_inputs(path: Path, forced_kind: str | None) -> Iterable[tuple[Path, str]]:
    if path.is_file():
        kind = forced_kind or SUPPORTED_SUFFIXES.get(path.suffix.lower())
        if not kind:
            raise ValueError(f"cannot infer input kind from suffix: {path.suffix or '<none>'}")
        yield path, kind
        return
    if not path.is_dir():
        raise FileNotFoundError(path)
    for child in sorted(path.rglob("*")):
        if child.is_file() and child.suffix.lower() in SUPPORTED_SUFFIXES:
            yield child, forced_kind or SUPPORTED_SUFFIXES[child.suffix.lower()]


def validate_path(path: Path, forced_kind: str | None = None, *, warnings: list[AnalysisWarning] | None = None) -> list[Issue]:
    issues: list[Issue] = []
    found = False
    for input_path, kind in iter_inputs(path, forced_kind):
        found = True
        text = input_path.read_text(encoding="utf-8")
        display_path = str(input_path)
        if kind == "javascript":
            issues.extend(validate_javascript(text, display_path, warnings=warnings))
        elif kind == "css":
            issues.extend(validate_css(text, display_path))
        else:
            raise ValueError(f"unsupported kind: {kind}")
    if not found:
        raise ValueError("no supported page files (.js, .jsx, .css) in directory")
    return issues


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="JavaScript/CSS file or directory")
    parser.add_argument("--kind", choices=("javascript", "css"), help="Override suffix detection")
    parser.add_argument("--format", choices=("text", "json"), default="text", dest="output_format")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        target = resolve_user_path(args.path)
        warnings: list[AnalysisWarning] = []
        issues = validate_path(target, args.kind, warnings=warnings)
    except (OSError, UnicodeError, ValueError) as error:
        payload = {"status": "error", "error": str(error)}
        if args.output_format == "json":
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"ERROR: {error}", file=sys.stderr)
        return 2

    if args.output_format == "json":
        payload = {"status": "fail" if issues else "partial" if warnings else "pass", "issues": [asdict(issue) for issue in issues]}
        if warnings:
            payload.update(analysis="partial", warnings=[asdict(item) for item in warnings])
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif warnings:
        for issue in issues:
            print(f"{issue.path}:{issue.line}: {issue.code} {issue.message}")
        for item in warnings:
            print(f"{item.path}:{item.line}: PARTIAL: {item.reason}")
    elif not issues:
        print("PASS: no deterministic frontend findings")
    else:
        for issue in issues:
            print(f"{issue.path}:{issue.line}: {issue.code} {issue.message}")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
