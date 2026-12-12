"""Response expectations, bounded JSON handling and memory-only redaction."""
from __future__ import annotations

import hashlib
import json
import math
import operator
import re
from typing import Any

from kcs_errors import fail


# A client output limit, not a KCS product contract. Leave ample headroom for
# expectation comparisons, redaction and the JSON report encoder.
MAX_RESPONSE_DEPTH = 100


SECRET_KEY_PARTS = {
    "accesstoken",
    "apikey",
    "authorization",
    "clientsecret",
    "cookie",
    "credential",
    "password",
    "refreshtoken",
    "secret",
    "sessionid",
    "sessionkey",
    "token",
    "ukey",
    "xsrftoken",
}

def json_equal(left: Any, right: Any) -> bool:
    # JSON booleans must not pass numeric KCS errcode or replica checks.
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(json_equal(left[k], right[k]) for k in left)
    return left == right


RELATION_OPERATORS = {
    "==": json_equal,
    "!=": lambda left, right: not json_equal(left, right),
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
}



def json_path_get(value: Any, path: str) -> Any:
    current = value
    for part in path.split("."):
        if isinstance(current, list):
            try:
                index = int(part)
            except ValueError:
                fail(f"JSON path {path} expects an array index at {part}")
            if index < 0 or index >= len(current):
                fail(f"JSON path not found: {path}")
            current = current[index]
        elif isinstance(current, dict) and part in current:
            current = current[part]
        else:
            fail(f"JSON path not found: {path}")
    return current



def ordered_value(path: str, value: Any) -> Any:
    # KCS can encode desired_count as a decimal string beside an integer run_count.
    if isinstance(value, str) and re.fullmatch(r"data\.[0-9]+\.(?:run_count|desired_count)", path):
        if re.fullmatch(r"[0-9]+", value):
            try:
                return int(value)
            except ValueError:
                pass
        fail(f"invalid KCS replica count at {path}")
    return value


def check_expect(action: dict[str, Any], status: int, parsed: Any) -> None:
    expect = action["expect"]
    if status not in expect["http_status"]:
        fail(f"action {action['id']} returned unexpected HTTP status {status}")
    needs_json = bool(expect.get("json_equals") or expect.get("json_relations"))
    if needs_json and parsed is None:
        fail(f"action {action['id']} expected JSON but response was not JSON")
    for path, expected in expect.get("json_equals", {}).items():
        if not json_equal(json_path_get(parsed, path), expected):
            fail(f"action {action['id']} failed JSON equality check at {path}")
    for relation in expect.get("json_relations", []):
        left = json_path_get(parsed, relation["left"])
        right = (
            json_path_get(parsed, relation["right_path"])
            if "right_path" in relation
            else relation["right"]
        )
        op = relation["op"]
        if op not in {"==", "!="}:
            left = ordered_value(relation["left"], left)
            right = ordered_value(relation.get("right_path", relation["left"]), right)
        comparable = (
            op in {"==", "!="}
            or (type(left) in (float, int) and type(right) in (float, int))
            or (isinstance(left, str) and isinstance(right, str))
        )
        passed = comparable and RELATION_OPERATORS[op](left, right)
        if not passed:
            fail(
                f"action {action['id']} failed JSON relation "
                f"{relation['left']} {relation['op']}"
            )



def secret_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", key.lower())
    return any(part in normalized for part in SECRET_KEY_PARTS)



def credential_string(value: str, runtime_credentials: tuple[str, ...]) -> bool:
    if any(secret and secret in value for secret in runtime_credentials):
        return True
    if re.search(r"(?i)\b(?:bearer|basic)\s+\S+", value):
        return True
    if re.search(r"(?i)(?:password|token|cookie|ukey)=", value):
        return True
    return False


def sanitize_string(value: str, runtime_credentials: tuple[str, ...] = ()) -> str:
    # Check before truncation, including echoes embedded in ordinary messages.
    # Empty environment values must not turn every response into a secret.
    if credential_string(value, runtime_credentials):
        return "<redacted>"
    if len(value) > 4096:
        return value[:4096] + "<truncated>"
    return value



def sanitize(value: Any, runtime_credentials: tuple[str, ...] = ()) -> Any:
    if isinstance(value, dict):
        return {
            ("<redacted>" if credential_string(str(key), runtime_credentials)
             else str(key)): (
                "<redacted>" if secret_key(str(key))
                else sanitize(item, runtime_credentials)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize(item, runtime_credentials) for item in value]
    if isinstance(value, str):
        return sanitize_string(value, runtime_credentials)
    # JSON can echo a numeric credential as a number instead of a string.
    if runtime_credentials and (
        str(value) in runtime_credentials or json.dumps(value) in runtime_credentials
    ):
        return "<redacted>"
    return value



def parse_response(body: bytes, content_type: str) -> Any | None:
    stripped = body.lstrip()
    declared_json = "json" in content_type.lower()
    if not body or (not declared_json and not stripped.startswith((b"{", b"["))):
        return None
    try:
        parsed = json.loads(body.decode("utf-8"))
    except RecursionError:
        fail("response JSON exceeds parser nesting capacity")
    except (UnicodeError, json.JSONDecodeError):
        if declared_json:
            fail("invalid JSON response")
        return None
    except ValueError:
        # For example, Python's bounded integer conversion; never expose the
        # parser exception text or silently accept it as a non-JSON success.
        fail("response JSON exceeds parser value limits")
    check_response_depth(parsed)
    return parsed


def check_response_depth(value: Any) -> None:
    # Iterators keep auxiliary space bounded by depth instead of array width.
    stack = [iter((value,))]
    while stack:
        try:
            item = next(stack[-1])
        except StopIteration:
            stack.pop()
            continue
        if isinstance(item, float) and not math.isfinite(item):
            fail("response JSON contains a non-finite number")
        if isinstance(item, (dict, list)):
            if len(stack) > MAX_RESPONSE_DEPTH:
                fail(f"response JSON exceeds {MAX_RESPONSE_DEPTH} container levels")
            stack.append(iter(item.values() if isinstance(item, dict) else item))



def response_view(
    body: bytes, parsed: Any, policy: str,
    runtime_credentials: tuple[str, ...] = (),
) -> dict[str, Any]:
    digest = hashlib.sha256(body).hexdigest()
    if policy == "sanitized-json" and parsed is not None:
        return {
            "type": "sanitized-json",
            "bytes": len(body),
            "sha256": digest,
            "body": sanitize(parsed, runtime_credentials),
        }
    return {"type": "summary", "bytes": len(body), "sha256": digest}
