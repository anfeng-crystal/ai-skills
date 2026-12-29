"""Check redacted report entries against local evidence boundaries. No network access."""
import argparse
import json
from pathlib import Path


def read_object(path):
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict):
        raise ValueError
    return obj


def check(report, boundary):
    # Keep authorized combinations together. Separate lists would accidentally admit cross-org access.
    fields = ("target", "organization", "subject", "action")
    approved = boundary.get("records")
    findings = report.get("findings")
    if not isinstance(approved, list) or not approved or not isinstance(findings, list):
        raise ValueError
    if any(not isinstance(row, dict) for row in [*approved, *findings]):
        raise ValueError
    if any(not set(row).issubset(fields) or "target" not in row for row in approved):
        raise ValueError
    required = [field for field in fields if any(field in row for row in approved)]

    def values(row, defaults):
        result = []
        for field in required:
            value = row.get(field, defaults.get(field))
            if not isinstance(value, str) or not value.strip() or "*" in value:
                return None
            result.append(value)
        return tuple(result)

    allowed = {values(row, {}) for row in approved}
    if None in allowed:
        raise ValueError
    missing, outside = [], []
    for number, row in enumerate(findings, 1):
        key = values(row, report)
        if key is None:
            missing.append(number)
        elif key not in allowed:
            outside.append(number)
    return {"result": "REVIEW" if outside or missing else "MATCH", "count": len(findings),
            "missingRows": missing, "outsideRows": outside}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--scope", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = check(read_object(args.input), read_object(args.scope))
    except (ValueError, OSError, RecursionError):
        parser.error("请核对本地报告和范围清单的格式与必填字段")
    print(json.dumps(result))
    return int(result["result"] != "MATCH")


if __name__ == "__main__":
    raise SystemExit(main())
