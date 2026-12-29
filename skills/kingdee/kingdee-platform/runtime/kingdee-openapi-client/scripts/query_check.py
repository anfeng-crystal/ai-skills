"""Validate read-only Cosmic queries without emitting response data."""
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import re
from urllib.parse import urlencode

from check_response import InvalidResponse, has_text, invalid_constant, unique_fields
from inspect_api_catalog import VERBS, inspect_catalog


NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,127}")
PATH = re.compile(r"/v[12](?:/[A-Za-z0-9_][A-Za-z0-9_.-]*){2,}")
CATALOG_PATH = re.compile(r"/v2/[A-Za-z0-9_][A-Za-z0-9_-]{0,63}/open/openapi_scriptapi/queryOpenApi")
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


def prepare_catalog(args):
    if not CATALOG_PATH.fullmatch(args.path):
        raise InvalidResponse("invalid_catalog_path")
    if (args.name is None) != (args.expected_path is None):
        raise InvalidResponse("incomplete_catalog_target")
    if args.name is not None:
        if (not args.name.strip() or len(args.name) > 256 or not args.name.isprintable()
                or "*" in args.name or "%" in args.name):
            raise InvalidResponse("invalid_catalog_name")
        if len(args.expected_path) > 512 or not PATH.fullmatch(args.expected_path):
            raise InvalidResponse("invalid_expected_path")
    for code in (args.expect_method_code, args.expect_version_code):
        if code is not None and not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", code):
            raise InvalidResponse("invalid_catalog_code")
    # In this configuration both LIKE conditions read data.name, including the one on number.
    return {"data": {"name": args.name or "queryOpenApi"}, "pageNo": 1, "pageSize": 5}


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


def query_response(body, result):
    if result["http_status"] != 200:
        raise InvalidResponse("query_http_error")
    doc = parse(body)
    if not isinstance(doc, dict):
        raise InvalidResponse("invalid_envelope")
    code = doc.get("errorCode")
    if doc.get("status") is not True or not (code == "0" or type(code) is int and code == 0):
        raise InvalidResponse("query_failed")
    result["error_code"] = "0"
    return doc


def check_catalog(body, args, params, result):
    doc = query_response(body, result)
    target = args.expected_path or args.path
    try:
        # The catalog definition can omit number. Match the independently registered route first.
        summary = inspect_catalog(doc, {"urlformat": target})
    except ValueError:
        raise InvalidResponse("invalid_catalog") from None
    result.update(rows=summary["rowCount"], matched_rows=summary["matchCount"])
    result.update(page_counts(doc["data"], params, summary["rowCount"]))
    if summary["result"] != "unique":
        raise InvalidResponse("catalog_" + summary["result"])
    match = summary["matches"][0]
    row = doc["data"]["rows"][match["row"] - 1]
    if not all(has_text(row.get(key)) for key in ("name", "status", "httpmethod", "version")):
        raise InvalidResponse("missing_catalog_field")
    result.update(number_present=has_text(row.get("number")),
                  method_title_present=has_text(row.get("httpmethod_title")),
                  version_title_present=has_text(row.get("version_title")))
    if (args.name is not None and row["name"] != args.name
            or args.expect_method_code is not None and row["httpmethod"] != args.expect_method_code
            or args.expect_version_code is not None and row["version"] != args.expect_version_code
            or result["method_title_present"] and row["httpmethod_title"] not in VERBS
            or target == args.path and result["method_title_present"] and row["httpmethod_title"] != "POST"
            or target == args.path and result["number_present"] and row["number"] != "queryOpenApi"):
        raise InvalidResponse("catalog_definition_mismatch")
    result.update(status="pass", header_count=match["headerCount"], response_count=match["responseCount"],
                  error_count=match["errorCount"])


def check_query(body, args, params, expected, result):
    doc = query_response(body, result)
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


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Validate an already captured read-only query locally.",
                                     allow_abbrev=False)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--response", required=True, type=Path)
    parser.add_argument("--http-status", required=True, type=int)
    parser.add_argument("--path", required=True)
    parser.add_argument("--rows-key", default="rows")
    parser.add_argument("--field", required=True, action="append")
    args = parser.parse_args()
    result = {"status": "fail", "http_status": args.http_status}
    try:
        with args.request.open("rb") as stream:
            _, params, expected = prepare_query(args, stream)
        with args.response.open("rb") as stream:
            body = stream.read(16 * 1024 * 1024 + 1)
        if len(body) > 16 * 1024 * 1024:
            raise InvalidResponse("response_too_large")
        check_query(body, args, params, expected, result)
    except (InvalidResponse, OSError) as error:
        reason = str(error) if isinstance(error, InvalidResponse) else "local_input_unavailable"
        # A valid page may still disagree with the reference. Retain only counts and
        # coverage, never the request, response rows or diagnostic payload.
        counts = ("rows", "page_no", "page_size", "total_count", "coverage", "expected_rows",
                  "matched_rows", "missing_rows", "unexpected_rows")
        summary = {k: result[k] for k in counts if k in result} if reason == "row_mismatch" else {}
        result = {"status": "fail", "reason": reason, **summary}
    print(json.dumps(result))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
