"""Validate a local KCS plan and optional separately confirmed digest; no network."""

from __future__ import annotations

import argparse
from collections import Counter
from hmac import compare_digest
import json
from pathlib import Path
import re

from kcs_errors import KcsOpsError
from kcs_plan import plan_digest, reject_persisted_secrets, validate_plan

LIMIT = 512 * 1024


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("non-JSON value")


def review(plan_file: Path, expected=None):
    with plan_file.open("rb") as file:
        raw = file.read(LIMIT + 1)
    if len(raw) > LIMIT:
        return {"status": "fail", "reason": "plan_too_large"}
    try:
        plan = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_invalid_constant)
        if not isinstance(plan, dict):
            raise ValueError("plan must be an object")
        # Keep upstream normalization and the exact KCS canonical digest.
        validate_plan(plan, finalized="plan_sha256" in plan)
        # A structurally valid plan can still be unsuitable for offline review.
        # Never strip a header or issue a digest for a modified copy.
        if any(action.get("headers_from_env") for action in plan["actions"]):
            return {"status": "fail", "reason": "ambient_credentials_not_supported",
                    "category": "offline_policy", "executed": False}
        reject_persisted_secrets(plan, "plan")
        actual = plan_digest(plan)
    except (KcsOpsError, ValueError, TypeError, RecursionError):
        # Upstream diagnostic strings may include user-supplied names. Do not echo them.
        return {"status": "fail", "reason": "invalid_plan"}
    if expected is not None and not compare_digest(expected, actual):
        return {"status": "fail", "reason": "reviewed_digest_mismatch"}
    return {"status": "pass", "plan_sha256": actual,
            "digest_matches_reference": expected is not None,
            "phase_counts": dict(Counter(action["phase"] for action in plan["actions"])),
            "executed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--expected-sha256")
    args = parser.parse_args()
    if args.expected_sha256 is not None and not re.fullmatch("[0-9a-f]{64}", args.expected_sha256):
        result = {"status": "fail", "reason": "invalid_reference_digest"}
    else:
        try:
            result = review(args.plan, args.expected_sha256)
        except OSError:
            result = {"status": "fail", "reason": "local_input_unavailable"}
    print(json.dumps(result))
    return 0 if result["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
