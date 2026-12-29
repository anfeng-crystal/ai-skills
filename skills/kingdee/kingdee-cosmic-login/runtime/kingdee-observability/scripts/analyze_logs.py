#!/usr/bin/env python3
"""Parse and classify redacted Kingdee runtime evidence deterministically."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from output_guard import write_output
from redact import redact_text, redact_value, sanitize_sql


ALIASES = {
    "timestamp": ("timestamp", "time", "@timestamp", "logTime", "occurTime"),
    "trace_id": ("traceId", "trace_id", "traceID", "trace"),
    "span_id": ("spanId", "span_id", "spanID"),
    "parent_span_id": ("parentSpanId", "parent_span_id", "parentId"),
    "service": ("service", "serviceName", "app", "application", "mservice"),
    "instance": ("instance", "instanceId"),
    "logger": ("logger", "loggerName", "class", "source"),
    "thread": ("thread", "threadName", "thread_name"),
    "level": ("level", "logLevel", "severity"),
    "duration": ("durationMs", "elapsedMs", "costMs", "duration", "elapsed", "cost"),
    "message": ("message", "msg", "content", "log", "text", "detail"),
    "exception": ("exception", "throwable", "stackTrace", "error"),
    "sql": ("sql", "statement", "query", "ksql"),
    "params": ("params", "parameters", "bindings", "binds", "args"),
    "operation": ("operation", "operationName", "spanName", "name"),
}
EXCEPTION_MARKER = re.compile(
    r"(?i)\b(exception|error|throwable|caused by|stacktrace|outofmemoryerror|deadlock)\b"
)
# Require a throwable-shaped header immediately followed by a Java frame in
# this message. A class-name mention or a frame in another event is not a stack.
JAVA_EXCEPTION_STACK = re.compile(
    r"(?m)^[ \t]*(?:[A-Za-z_$][\w$]*\.)*"
    r"(?:[A-Za-z_$][\w$]*)?(?:Exception|Error|Throwable)"
    r"(?::[^\r\n]*)?[ \t]*\r?\n[ \t]+at[ \t]+"
    r"(?:[^\s()/]*/){0,2}"  # Optional JVM module / class-loader prefixes.
    r"(?:[A-Za-z_$][\w$]*\.)+(?:[A-Za-z_$][\w$]*|<init>|<clinit>)"
    r"\((?:[\w$]+\.java:\d+|Native Method|Unknown Source)\)[ \t]*\r?$"
)
SQL_MARKER = re.compile(r"(?is)\b(select|insert|update|delete|merge)\b.+")
DURATION_MARKER = re.compile(r"\b(?:duration|elapsed|cost|took)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(ms|s)\b", re.IGNORECASE)
SQL_QUOTED = re.compile(r"'(?:''|\\.|[^'\\])*'" r'|"(?:""|\\.|[^"\\])*"')
SQL_TIMING_SUFFIX = re.compile(r"\s+" + DURATION_MARKER.pattern + r"\s*$", re.IGNORECASE)
SLOW_SQL_MARKER = re.compile(r"(?i)\b(slow\s*sql|sql\s*slow|slowquery)\b")
THREAD_MARKER = re.compile(
    r"(?i)\b(deadlock|blocked|thread[- ]?pool|rejectedexecution|queue\s+full|pool\s+exhausted|thread\s+dump)\b"
)
GC_MARKER = re.compile(
    r"(?i)\b(full\s+gc|gc\s+pause|allocation\s+failure|gc\s+overhead|metaspace|heap\s+pressure)\b"
)


def pick(event: dict[str, Any], alias: str, default: Any = None) -> Any:
    for name in ALIASES[alias]:
        if name in event and event[name] is not None:
            return event[name]
    return default


def finite_duration_ms(amount: int | float | str, unit: str = "ms") -> float | None:
    try:
        duration = float(amount) * (1000 if unit.lower() == "s" else 1)
    except (OverflowError, ValueError):
        return None
    return duration if math.isfinite(duration) and duration >= 0 else None


def parse_duration(value: Any, message: str) -> float | None:
    duration = None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        duration = finite_duration_ms(value)
    if isinstance(value, str):
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(ms|s)?\s*", value, re.IGNORECASE)
        if match:
            duration = finite_duration_ms(match.group(1), match.group(2) or "ms")
    if duration is not None:
        return duration
    if SQL_MARKER.search(message):
        message = SQL_QUOTED.sub("?", message)
    match = DURATION_MARKER.search(message)
    if match:
        return finite_duration_ms(match.group(1), match.group(2))
    return None


def load_events(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    text = path.read_text(encoding="utf-8-sig")
    warnings: list[str] = []
    suffix = path.suffix.lower()
    events: list[Any]
    if suffix == ".json":
        root = json.loads(text)
        if isinstance(root, list):
            events = root
        elif isinstance(root, dict):
            collection = next(
                (root[key] for key in ("events", "logs", "records", "items") if isinstance(root.get(key), list)),
                None,
            )
            events = collection if collection is not None else [root]
        else:
            raise ValueError("JSON root must be an object or array")
    elif suffix in {".jsonl", ".ndjson"}:
        events = []
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                warnings.append(f"line {line_number}: invalid JSON skipped")
    else:
        events = [{"message": line} for line in text.splitlines() if line.strip()]

    normalized: list[dict[str, Any]] = []
    for index, event in enumerate(events, start=1):
        if isinstance(event, dict):
            normalized.append(event)
        else:
            warnings.append(f"event {index}: non-object value converted to text")
            normalized.append({"message": str(event)})
    return normalized, warnings


def normalize_event(event: dict[str, Any], sequence: int) -> dict[str, Any]:
    raw_message = str(pick(event, "message", ""))
    exception_value = pick(event, "exception")
    if exception_value and not raw_message:
        raw_message = str(exception_value)
    raw_sql = pick(event, "sql")
    if raw_sql is None:
        match = SQL_MARKER.search(raw_message)
        raw_sql = SQL_TIMING_SUFFIX.sub("", match.group(0)) if match else None
    duration_ms = parse_duration(pick(event, "duration"), raw_message)
    message = redact_text(raw_message)
    level = str(pick(event, "level", "")).upper()
    return {
        "sequence": sequence,
        "timestamp": redact_text(str(pick(event, "timestamp", ""))),
        "traceId": redact_text(str(pick(event, "trace_id", ""))),
        "spanId": redact_text(str(pick(event, "span_id", ""))),
        "parentSpanId": redact_text(str(pick(event, "parent_span_id", ""))),
        "service": redact_text(str(pick(event, "service", ""))),
        "instance": redact_text(str(pick(event, "instance", ""))),
        "operation": redact_text(str(pick(event, "operation", ""))),
        "logger": redact_text(str(pick(event, "logger", ""))),
        "thread": redact_text(str(pick(event, "thread", ""))),
        "level": level,
        "durationMs": duration_ms,
        "message": message,
        "exception": redact_value(exception_value),
        # SQL redaction can collapse line breaks; retain only the source match,
        # never the unredacted text, for the later collection decision.
        "hasJavaStack": bool(JAVA_EXCEPTION_STACK.search(raw_message)),
        "sqlSignature": sanitize_sql(str(raw_sql)) if raw_sql else "",
        "hasSqlParams": pick(event, "params") is not None or "params" in raw_message.lower(),
    }


def evidence_item(event: dict[str, Any], include_sql: bool = False) -> dict[str, Any]:
    item = {
        "sequence": event["sequence"],
        "timestamp": event["timestamp"],
        "traceId": event["traceId"],
        "spanId": event["spanId"],
        "service": event["service"],
        "logger": event["logger"],
        "thread": event["thread"],
        "level": event["level"],
        "durationMs": event["durationMs"],
        "message": event["message"],
    }
    if event["instance"]:
        item["instance"] = event["instance"]
    if event["exception"]:
        item["exception"] = event["exception"]
    if include_sql:
        item["sqlSignature"] = event["sqlSignature"]
        item["parametersRedacted"] = event["hasSqlParams"]
    return item


def exception_reasons(event: dict[str, Any], searchable: str) -> list[str]:
    reasons = []
    if event["level"] in {"ERROR", "FATAL", "SEVERE"}:
        reasons.append("error_level")
    if event["exception"]:
        reasons.append("exception_field")
    if EXCEPTION_MARKER.search(searchable):
        reasons.append("text_marker")
    if event["hasJavaStack"]:
        reasons.append("java_stack")
    return reasons


def would_cycle(node_id: str, parent_id: str, parent_by_id: dict[str, str]) -> bool:
    seen = {node_id}
    current = parent_id
    while current:
        if current in seen:
            return True
        seen.add(current)
        current = parent_by_id.get(current, "")
    return False


def build_trace_trees(events: list[dict[str, Any]], warnings: list[str], *,
                      identities: list[str] | None = None) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for index, event in enumerate(events):
        identity = identities[index] if identities is not None else event["traceId"]
        if identity.strip():
            grouped[identity].append(event)
    traces: list[dict[str, Any]] = []
    for group in sorted(grouped.values(), key=lambda rows: rows[0]["traceId"]):
        trace_events = sorted(group, key=lambda item: item["sequence"])
        trace_id = trace_events[0]["traceId"]
        nodes: dict[str, dict[str, Any]] = {}
        original_to_first: dict[str, str] = {}
        for event in trace_events:
            base_id = event["spanId"] or f"event-{event['sequence']}"
            node_id = base_id
            suffix = 2
            while node_id in nodes:
                node_id = f"{base_id}#{suffix}"
                suffix += 1
            if event["spanId"]:
                original_to_first.setdefault(event["spanId"], node_id)
            nodes[node_id] = {
                "nodeId": node_id,
                "spanId": event["spanId"],
                "parentSpanId": event["parentSpanId"],
                "timestamp": event["timestamp"],
                "service": event["service"],
                "operation": event["operation"] or event["logger"],
                "durationMs": event["durationMs"],
                "sequence": event["sequence"],
                "children": [],
            }
            if event["instance"]:
                nodes[node_id]["instance"] = event["instance"]
        parent_by_id: dict[str, str] = {}
        roots: list[str] = []
        for node_id, node in nodes.items():
            parent_span = node["parentSpanId"]
            parent_id = original_to_first.get(parent_span, "") if parent_span else ""
            if parent_id and parent_id != node_id and not would_cycle(node_id, parent_id, parent_by_id):
                parent_by_id[node_id] = parent_id
            else:
                if parent_span and not parent_id:
                    node["missingParent"] = True
                if parent_id == node_id or (parent_id and would_cycle(node_id, parent_id, parent_by_id)):
                    node["cycleBroken"] = True
                    warnings.append(f"trace {trace_id}: cycle broken at span {node['spanId'] or node_id}")
                roots.append(node_id)
        for child_id, parent_id in parent_by_id.items():
            nodes[parent_id]["children"].append(nodes[child_id])
        for node in nodes.values():
            node["children"].sort(key=lambda item: item["sequence"])
        root_nodes = [nodes[node_id] for node_id in roots]
        root_nodes.sort(key=lambda item: item["sequence"])
        traces.append({"traceId": trace_id, "eventCount": len(trace_events), "roots": root_nodes})
    return traces


def sql_group_summary(signature: str, members: list[dict[str, Any]], warnings: list[str]) -> dict[str, Any]:
    timed = [e for e in members if e["durationMs"] is not None]
    longest = max(timed, key=lambda e: e["durationMs"], default=None)
    total = None
    if timed:
        try:
            total = math.fsum(e["durationMs"] for e in timed)
        except OverflowError:
            warnings.append(f"sqlBreakdown: duration sum overflow at sequence {members[0]['sequence']}")
    return {
        "traceId": members[0]["traceId"],
        "sqlFingerprint": hashlib.sha256(signature.encode("utf-8")).hexdigest()[:16],
        "firstSequence": members[0]["sequence"],
        "count": len(members),
        "timedCount": len(timed),
        "knownDurationSumMs": total,
        "longestMs": longest["durationMs"] if longest else None,
        "longestSequence": longest["sequence"] if longest else None,
    }


def analyze(
    events: list[dict[str, Any]],
    *,
    slow_sql_ms: float,
    n_plus_one_threshold: int,
    warnings: list[str] | None = None,
    sql_breakdown: bool = False,
) -> dict[str, Any]:
    warnings = list(warnings or [])
    normalized = []
    identities = []
    for index, source in enumerate(events, start=1):
        normalized.append(normalize_event(source, index))
        identities.append(str(pick(source, "trace_id", "")))
    exceptions: list[dict[str, Any]] = []
    slow_sql: list[dict[str, Any]] = []
    thread_evidence: list[dict[str, Any]] = []
    gc_evidence: list[dict[str, Any]] = []
    sql_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    unattributed_sql = 0

    # Separate requests can have identical redacted labels. Never emit the private keys.
    for identity, event in zip(identities, normalized):
        searchable = " ".join((event["message"], str(event["exception"] or "")))
        reasons = exception_reasons(event, searchable)
        if reasons:
            exceptions.append({**evidence_item(event), "classificationReasons": reasons})
        if event["sqlSignature"]:
            if identity.strip():
                sql_groups[(identity, event["sqlSignature"])].append(event)
            else:
                unattributed_sql += 1
            if (event["durationMs"] is not None and event["durationMs"] >= slow_sql_ms) or SLOW_SQL_MARKER.search(event["message"]):
                slow_sql.append(evidence_item(event, include_sql=True))
        if THREAD_MARKER.search(searchable):
            thread_evidence.append(evidence_item(event))
        if GC_MARKER.search(searchable):
            gc_evidence.append(evidence_item(event))

    n_plus_one = []
    breakdown = []
    for (_, signature), members in sorted(sql_groups.items(), key=lambda pair: (pair[1][0]["traceId"], pair[0][1])):
        if sql_breakdown:
            breakdown.append(sql_group_summary(signature, members, warnings))
        if len(members) >= n_plus_one_threshold:
            n_plus_one.append(
                {
                    "traceId": members[0]["traceId"],
                    "sqlSignature": signature,
                    "count": len(members),
                    "firstSequence": members[0]["sequence"],
                    "lastSequence": members[-1]["sequence"],
                    "confidence": "hypothesis",
                }
            )

    traces = build_trace_trees(normalized, warnings, identities=identities)
    result = {
        "summary": {
            "eventCount": len(normalized),
            "traceCount": len(traces),
            "exceptionCount": len(exceptions),
            "slowSqlCount": len(slow_sql),
            "possibleNPlusOneCount": len(n_plus_one),
            "threadEvidenceCount": len(thread_evidence),
            "gcEvidenceCount": len(gc_evidence),
        },
        "thresholds": {"slowSqlMs": slow_sql_ms, "nPlusOneRepeats": n_plus_one_threshold},
        "warnings": warnings,
        "redactionApplied": True,
    }
    if sql_breakdown:
        breakdown.sort(key=lambda row: (
            row["knownDurationSumMs"] is None, -(row["knownDurationSumMs"] or 0), row["firstSequence"]
        ))
        result["summary"]["sqlGroupCount"] = len(breakdown)
        result["summary"]["sqlWithoutTraceCount"] = unattributed_sql
    for key, rows in (("exceptions", exceptions), ("slowSql", slow_sql),
                      ("possibleNPlusOne", n_plus_one), ("threadEvidence", thread_evidence),
                      ("gcEvidence", gc_evidence), ("traceTrees", traces),
                      ("sqlBreakdown", breakdown if sql_breakdown else None)):
        if rows is None:
            continue
        result[key] = rows[:100]
        if len(rows) > 100:
            warnings.append(f"{key}: showing first 100 of {len(rows)}")
    return redact_value(result)


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze redacted Kingdee runtime log evidence.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output")
    parser.add_argument("--source-mode", choices=("offline", "dev-query", "prod-readonly"), default="offline")
    parser.add_argument("--approval-ref")
    parser.add_argument("--slow-sql-ms", type=float, default=1000.0)
    parser.add_argument("--n-plus-one-threshold", type=int, default=3)
    parser.add_argument("--sql-breakdown", action="store_true",
                        help="Rank per-trace SQL fingerprints by sum of measured durations")
    args = parser.parse_args()

    if args.source_mode == "prod-readonly" and not (args.approval_ref or "").strip():
        print("prod-readonly source mode requires --approval-ref", file=sys.stderr)
        return 2
    if not math.isfinite(args.slow_sql_ms) or args.slow_sql_ms < 0 or args.n_plus_one_threshold < 2:
        print("slow-SQL threshold must be finite and non-negative; N+1 repeats must be at least 2", file=sys.stderr)
        return 2

    path = Path(args.input).expanduser().resolve()
    try:
        events, warnings = load_events(path)
        result = analyze(
            events,
            slow_sql_ms=args.slow_sql_ms,
            n_plus_one_threshold=args.n_plus_one_threshold,
            warnings=warnings,
            sql_breakdown=args.sql_breakdown,
        )
        result["source"] = {
            "mode": args.source_mode,
            "name": redact_text(path.name),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "approvalRef": args.approval_ref,
        }
        result = redact_value(result)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"cannot analyze input: {exc}", file=sys.stderr)
        return 2

    payload = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
    try:
        write_output(payload, path, args.output)
    except (OSError, ValueError) as exc:
        print(f"cannot write output: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
