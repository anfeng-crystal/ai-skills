"""Validate one licensed, read-only Cosmic GET contract and count matching rows without emitting data."""
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import re
from urllib.parse import urlencode

from check_response import InvalidResponse, invalid_constant, unique_fields


NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,127}")
PATH = re.compile(r"/v[12](?:/[A-Za-z0-9_][A-Za-z0-9_.-]*){2,}")
PRIVATE = {"accesstoken", "idtoken", "token", "clientsecret", "password", "authorization", "cookie"}


def parse(raw):
    try:
        return json.loads(raw, object_pairs_hook=unique_fields, parse_constant=invalid_constant, parse_float=Decimal)
    except (ValueError, RecursionError, InvalidOperation):
        raise InvalidResponse("invalid_json") from None


def row_key(row, fields):
    if not isinstance(row, dict):
        raise InvalidResponse("invalid_row")
    values = [row.get(field) for field in fields]
    if any(type(v) not in (str, int, bool, Decimal) or (isinstance(v, str) and not v.strip()) for v in values):
        raise InvalidResponse("invalid_field")
    # A string identifier, integer and boolean must not compare as the same business value.
    return tuple((type(v), v) for v in values)


def prepare_query(args, stream):
    if len(args.path) > 512 or not PATH.fullmatch(args.path):
        raise InvalidResponse("invalid_query_path")
    if (not NAME.fullmatch(args.rows_key) or not all(NAME.fullmatch(k) for k in args.field)
            or len(set(args.field)) != len(args.field)):
        raise InvalidResponse("invalid_fields")
    raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise InvalidResponse("query_input_too_large")
    doc = parse(raw)
    if not isinstance(doc, dict) or doc.keys() - {"params", "expected_rows"}:
        raise InvalidResponse("invalid_query_input")
    params = doc.get("params", {})
    if not isinstance(params, dict):
        raise InvalidResponse("invalid_parameters")
    for key, value in params.items():
        if (not NAME.fullmatch(key) or re.sub(r"[_.-]", "", key).lower() in PRIVATE
                or type(value) not in (int, str, bool, Decimal)):
            raise InvalidResponse("invalid_parameters")
    try:
        query = urlencode({k: str(v).lower() if type(v) is bool else v for k, v in params.items()})
    except (ValueError, UnicodeError):
        raise InvalidResponse("invalid_parameters") from None
    if len(query) > 8192:
        raise InvalidResponse("query_too_long")
    expected = None
    if "expected_rows" in doc:
        rows = doc["expected_rows"]
        if not isinstance(rows, list) or not rows:
            raise InvalidResponse("invalid_expected_rows")
        expected = Counter(row_key(row, args.field) for row in rows)
    return args.path + ("?" + query if query else ""), params, expected


def page_counts(data, params, count):
    keys = ("pageNo", "pageSize", "totalCount")
    if all(key not in data for key in keys):
        return {"coverage": "single_response"}
    numbers = []
    for key in keys:
        value = data.get(key)
        if type(value) not in (str, int) or not re.fullmatch(r"[0-9]{1,18}", str(value)) or int(value) < 1:
            raise InvalidResponse("invalid_pagination")
        if key != "totalCount" and key in params and str(params[key]) != str(value):
            raise InvalidResponse("page_mismatch")
        numbers.append(int(value))
    no, size, total = numbers
    if count != min(size, total - (no - 1) * size):
        raise InvalidResponse("inconsistent_row_count")
    return {"page_no": no, "page_size": size, "total_count": total,
            "coverage": "complete" if count == total else "one_page"}


def check_query(body, args, params, expected, result):
    if result["http_status"] != 200:
        raise InvalidResponse("query_http_error")
    doc = parse(body)
    if not isinstance(doc, dict):
        raise InvalidResponse("invalid_envelope")
    code = doc.get("errorCode")
    if doc.get("status") is not True or not (code == "0" or type(code) is int and code == 0):
        raise InvalidResponse("query_failed")
    result["error_code"] = "0"
    data = doc.get("data")
    rows = data.get(args.rows_key) if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise InvalidResponse("missing_or_empty_rows")
    result.update(rows=len(rows), field_count=len(args.field))
    result.update(page_counts(data, params, len(rows)))
    received = Counter(row_key(row, args.field) for row in rows)
    if expected is not None:
        matched = sum((received & expected).values())
        wanted = sum(expected.values())
        result.update(expected_rows=wanted, matched_rows=matched, missing_rows=wanted - matched,
                      unexpected_rows=len(rows) - matched)
        if received != expected:
            raise InvalidResponse("row_mismatch")
    result["status"] = "pass"
