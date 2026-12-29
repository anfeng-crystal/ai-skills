#!/usr/bin/env python3
"""Locate exact candidates in a saved queryOpenApi result. Never send a request."""
import argparse
import json
from pathlib import Path

from check_response import invalid_constant, unique_fields


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps({"result": "invalid", "reason": "arguments"}))
        self.exit(2)


VERBS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE", "CONNECT"}


def natural(value, minimum=0):
    if value is not None and (type(value) is not int or value < minimum):
        raise ValueError("invalid pagination value")
    return value


def count(row, key):
    entries = row.get(key)
    if entries is not None and not isinstance(entries, list):
        raise ValueError("invalid definition list")
    return None if entries is None else len(entries)


def candidate(item, filters):
    """False excludes a row. None leaves a potentially matching row unresolved."""
    if not isinstance(item, dict):
        raise ValueError("invalid row")
    raw, label = item.get("httpmethod"), item.get("httpmethod_title")
    if isinstance(raw, str) and raw.strip().upper() in VERBS and isinstance(label, str):
        if raw.strip().upper() != label.strip().upper():
            raise ValueError("method conflict")
    missing = False
    for key, expected in filters.items():
        if expected is None:
            continue
        actual = item.get(key)
        if not isinstance(actual, str) or not actual.strip():
            missing = True
        elif actual != expected:
            return False
    return None if missing else True


def inspect_catalog(document, filters):
    pages = document if isinstance(document, list) else [document]
    if not pages:
        raise ValueError("empty export")
    seen = set()
    layout = None
    complete = True
    row_count = 0
    matches = []
    for page in pages:
        if not isinstance(page, dict) or page.get("status") is not True:
            raise ValueError("invalid response status")
        code = page.get("errorCode", "0")
        if not (code == "0" or (type(code) is int and code == 0)):
            raise ValueError("unsuccessful response")
        data = page.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
            raise ValueError("invalid page")
        no = natural(data.get("pageNo"), 1)
        size = natural(data.get("pageSize"), 1)
        total = natural(data.get("totalCount"))
        rows = data["rows"]
        if no in seen or (layout is not None and layout != (size, total)):
            raise ValueError("repeated page or inconsistent pagination")
        seen.add(no)
        layout = size, total
        if None in (no, size, total):
            complete = False
        else:
            offset = (no - 1) * size
            if (no > 1 and offset >= total) or len(rows) > min(size, total - offset):
                raise ValueError("out of range page")
            complete = complete and len(rows) == min(size, total - offset)
        row_count += len(rows)
        for index, item in enumerate(rows, 1):
            match = candidate(item, filters)
            if match is None:
                complete = False
                continue
            if not match:
                continue
            # Examples and headers can contain credentials. Only return counts and positions.
            matches.append({
                "page": no, "row": index,
                "headerCount": count(item, "headerentryentity"),
                "responseCount": count(item, "respentryentity"),
                "errorCount": count(item, "errorcodeentity"),
            })
    complete = complete and row_count == total
    matches.sort(key=lambda hit: (hit["page"] or 0, hit["row"]))
    if not complete:
        result = "incomplete"
    elif len(matches) > 1:
        result = "ambiguous"
    else:
        result = "unique" if matches else "not_found"
    return {"result": result, "rowCount": row_count, "matchCount": len(matches), "matches": matches[:100]}


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("input", type=Path)
    parser.add_argument("--number", help="exact number, optional when matching a registered path")
    parser.add_argument("--path", help="exact urlformat")
    parser.add_argument("--method", help="exact httpmethod_title")
    parser.add_argument("--version", help="exact version_title")
    args = parser.parse_args()
    if args.number is None and args.path is None:
        parser.error("number or path required")
    filters = {"number": args.number, "urlformat": args.path, "httpmethod_title": args.method,
               "version_title": args.version}
    try:
        if any(value is not None and not value.strip() for value in filters.values()):
            raise ValueError("empty filter")
        document = json.loads(args.input.read_text(encoding="utf-8-sig"),
                              object_pairs_hook=unique_fields, parse_constant=invalid_constant)
        result = inspect_catalog(document, filters)
    except (OSError, ValueError, RecursionError):
        print(json.dumps({"result": "invalid"}))
        return 2
    print(json.dumps(result))
    return 0 if result["result"] == "unique" else 1


if __name__ == "__main__":
    raise SystemExit(main())
