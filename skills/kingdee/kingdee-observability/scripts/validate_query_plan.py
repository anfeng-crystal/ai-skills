#!/usr/bin/env python3
"""Validate a bounded, credential-free observability query plan without network access."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from output_guard import write_output
from redact import normalized_key, redact_value


MODES = {"dev-query", "prod-readonly"}
QUERY_TYPES = {"trace", "time-window", "service", "exception", "slow-sql"}
FORBIDDEN_KEY_PARTS = {
    "password",
    "passwd",
    "secret",
    "token",
    "cookie",
    "authorization",
    "csrf",
    "session",
    "storagestate",
    "connectionstring",
    "jdbc",
    "header",
}
FORBIDDEN_VALUE = re.compile(
    r"(?i)[\"']?(password|passwd|secret|token|cookie|authorization|csrf|session|storage[_-]?state)[\"']?\s*[:=]"
    r"|\b(?:bearer|basic)\s+\S+|\bjdbc:"
)


def parse_datetime(value: str) -> datetime:
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def contains_credentials(value: Any) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = normalized_key(key)
            if any(part in normalized for part in FORBIDDEN_KEY_PARTS) or contains_credentials(item):
                return True
    if isinstance(value, list):
        return any(contains_credentials(item) for item in value)
    return isinstance(value, str) and bool(FORBIDDEN_VALUE.search(value))


def is_reference(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\n" not in value and "\r" not in value


def validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    mode = plan.get("mode")
    query_type = plan.get("queryType")
    target_ref = plan.get("targetRef")
    filters = plan.get("filters")
    max_records = plan.get("maxRecords")

    if contains_credentials(plan):
        errors.append("credential/session fields are forbidden")
    if not isinstance(mode, str) or mode not in MODES:
        errors.append("mode must be dev-query or prod-readonly")
    if not isinstance(query_type, str) or query_type not in QUERY_TYPES:
        errors.append("unsupported queryType")
    if not is_reference(plan.get("scopeId")):
        errors.append("scopeId is required")
    if not is_reference(target_ref) or "://" in target_ref:
        errors.append("targetRef must be a configured non-URL alias")
    if plan.get("redaction") is not True:
        errors.append("redaction must be true")
    if not isinstance(max_records, int) or isinstance(max_records, bool) or not 1 <= max_records <= 5000:
        errors.append("maxRecords must be an integer from 1 to 5000")
    if mode == "prod-readonly":
        if not is_reference(plan.get("approvalRef")):
            errors.append("prod-readonly requires approvalRef")
        if isinstance(max_records, int) and max_records > 1000:
            errors.append("prod-readonly maxRecords cannot exceed 1000")
    if not isinstance(filters, dict):
        errors.append("filters must be an object")
    else:
        trace_id = filters.get("traceId")
        start = filters.get("start")
        end = filters.get("end")
        if query_type == "trace" or "traceId" in filters:
            if not is_reference(trace_id) or any(c in trace_id for c in "*?"):
                errors.append("trace query requires an exact filters.traceId")
        if any(isinstance(value, str) and not value.strip() for value in filters.values()):
            errors.append("filter values must not be blank")
        if query_type != "trace" or "start" in filters or "end" in filters:
            if not isinstance(start, str) or not isinstance(end, str):
                errors.append("bounded filters.start and filters.end are required")
            else:
                try:
                    start_dt = parse_datetime(start)
                    end_dt = parse_datetime(end)
                    if end_dt <= start_dt:
                        errors.append("filters.end must be after filters.start")
                    elif mode == "prod-readonly" and (end_dt - start_dt).total_seconds() > 3600:
                        errors.append("prod-readonly time window cannot exceed 60 minutes")
                except (ValueError, OverflowError):
                    errors.append("timestamps must be valid ISO-8601 values with a timezone")
    if errors:
        raise ValueError("; ".join(errors))

    # Distinct approved account/tenant filters can have identical redacted displays.
    canonical = json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {
        "valid": True,
        "contractDigest": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "plan": redact_value(plan),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a read-only observability query plan.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    try:
        path = Path(args.input).expanduser().resolve()
        plan = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(plan, dict):
            raise ValueError("plan root must be an object")
        result = validate_plan(plan)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"invalid query plan: {exc}", file=sys.stderr)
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
