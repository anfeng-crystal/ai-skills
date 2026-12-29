#!/usr/bin/env python3
"""Check a redacted Cosmic enhanced-token response locally, without retaining tokens."""
import argparse
import json
import sys


class InvalidResponse(ValueError):
    """Only constant reason codes may reach the output."""


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise InvalidResponse("invalid_json")
        obj[key] = value
    return obj


def invalid_constant(_):
    raise InvalidResponse("invalid_json")


def remaining_ms(value):
    # JSON booleans are Python ints. Never convert truthiness or round a float.
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            raise InvalidResponse("invalid_lifetime") from None
    if type(value) is not int or value <= 0:
        raise InvalidResponse("invalid_lifetime")
    return value


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def check_response(body, *, endpoint, http_status, token_kind="access_token"):
    """Return only the selected lifetime at response time, never a cache decision."""
    if endpoint not in ("getToken", "verifyToken") or token_kind not in ("access_token", "id_token"):
        raise InvalidResponse("unsupported_context")
    if type(http_status) is not int or not 200 <= http_status < 300 or http_status in (204, 205):
        raise InvalidResponse("http_error")
    try:
        payload = json.loads(body, object_pairs_hook=unique_fields, parse_constant=invalid_constant)
    except (ValueError, RecursionError, TypeError):
        raise InvalidResponse("invalid_json") from None
    if not isinstance(payload, dict):
        raise InvalidResponse("invalid_envelope")
    code = payload.get("errorCode")
    if payload.get("status") is not True or not (code == "0" or (type(code) is int and code == 0)):
        raise InvalidResponse("request_failed")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise InvalidResponse("invalid_data")

    lifetime = "expires_in"
    if endpoint == "verifyToken":
        # Even for a JWT, verification describes the token named by token_type_hint.
        if data.get("active") is False:
            raise InvalidResponse("inactive")
        if data.get("active") is not True:
            raise InvalidResponse("invalid_active")
    else:
        if not has_text(data.get(token_kind)):
            raise InvalidResponse("missing_token")
        if token_kind == "id_token":
            lifetime = "id_token_expires_in"
        elif not has_text(data.get("token_type")):
            raise InvalidResponse("missing_token_type")
    return {"status": "pass", "token_kind": token_kind, "remaining_ms": remaining_ms(data.get(lifetime))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("endpoint", choices=("getToken", "verifyToken"))
    parser.add_argument("--http-status", type=int, required=True, help="HTTP status from the same response")
    parser.add_argument("--token-kind", choices=("access_token", "id_token"), default="access_token",
                        help="Selected credential type or original verifyToken hint")
    args = parser.parse_args(argv)
    try:
        result = check_response(sys.stdin.buffer.read(), **vars(args))
    except InvalidResponse as error:
        print(json.dumps({"status": "fail", "reason": str(error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
