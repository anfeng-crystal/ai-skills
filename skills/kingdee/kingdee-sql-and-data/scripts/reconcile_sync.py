#!/usr/bin/env python3
"""Reconcile de-identified event receipts and two snapshots, without opening a database."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field or action ID")
        result[key] = value
    return result


def invalid_number(_):
    raise ValueError("not a JSON number")


def text(value):
    return isinstance(value, str) and bool(value.strip())


def records(items):
    if not isinstance(items, list) or any(not isinstance(r, dict) or not text(r.get("id")) for r in items):
        raise ValueError("expected an array of records with action IDs")
    return unique((r["id"], r) for r in items)


def timestamp(snapshot):
    value = snapshot.get("modified")
    if not text(value) or not re.fullmatch(r"\d{4}-\d\d-\d\dT[0-9:.+\-]+Z?", value):
        return None
    try:
        return value if datetime.fromisoformat(value).tzinfo else None
    except ValueError:
        return None


def same(left, right):
    # Python treats False == 0, including inside a data row or list of entries.
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same(x, y) for x, y in zip(left, right))
    return left == right


def reconcile(data, same_modified=False):
    if not isinstance(data, dict) or data.get("kind") != "events":
        raise ValueError("expected an events manifest")
    expected, observed = records(data.get("expected")), records(data.get("observed"))
    if not expected:
        raise ValueError("no expected actions")
    identity = ("direction", "version", "action", "record")
    instances = Counter(r["instance"] for r in observed.values() if text(r.get("instance")))
    audit = []
    for key, action in expected.items():
        fields, values = action.get("fields"), action.get("values", {})
        if (any(not text(action.get(k)) for k in identity) or not isinstance(fields, list)
                or not fields or not all(text(f) for f in fields) or len(set(fields)) != len(fields)
                or not isinstance(values, dict) or not values.keys() <= set(fields)):
            raise ValueError("invalid expected action or field selection")
        receipt = observed.get(key, {})
        src, dst = receipt.get("source"), receipt.get("target")
        src = src if isinstance(src, dict) else {}
        dst = dst if isinstance(dst, dict) else {}
        start, end = timestamp(src), timestamp(dst)
        reasons = []
        if not receipt:
            reasons.append("missing_receipt")
        else:
            if any(receipt.get(k) != action[k] for k in identity):
                reasons.append("wrong_target")
            instance = receipt.get("instance")
            if not text(instance) or instances[instance] != 1:
                reasons.append("missing_or_reused_instance")
            if receipt.get("mode") != "EVENT" or receipt.get("status") != "Complete":
                reasons.append("event_not_completed")
            if not start or not end:
                reasons.append("missing_or_invalid_modified")
            elif same_modified and datetime.fromisoformat(start) != datetime.fromisoformat(end):
                reasons.append("different_modified")
            if any(f not in src or f not in dst for f in fields):
                reasons.append("missing_field")
            if any(not same(src[f], dst[f]) or (f in values and not same(src[f], values[f]))
                   for f in fields if f in src and f in dst):
                reasons.append("value_mismatch")
        audit.append({"id": key, "result": "BLOCK" if reasons else "PASS", "issues": reasons,
                      "source_modified": start, "target_modified": end,
                      "compared_fields": len(fields), "expected_values": len(values)})
    extra = sorted(observed.keys() - expected.keys())
    blocked = extra or any(row["issues"] for row in audit)
    return {"result": "BLOCK" if blocked else "PASS", "audit": audit, "unexpected": extra}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--same-modified", action="store_true", help="Require both modification times to refer to the same instant")
    args = parser.parse_args()
    try:
        data = json.loads(args.manifest.read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                          parse_constant=invalid_number, parse_float=Decimal)
        result = reconcile(data, args.same_modified)
    except (OSError, ValueError, RecursionError, InvalidOperation):
        print("Invalid or unreadable events manifest. Check IDs, fields and JSON types.", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["result"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
