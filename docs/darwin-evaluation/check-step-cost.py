#!/usr/bin/env python3
"""Summarize a local usage ledger and check whether an action needs repeating."""

import argparse
import csv
import json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path


COUNTS = (
    "requests", "inputTokens", "cachedInputTokens", "outputTokens",
    "reasoningOutputTokens", "totalTokens",
)
METRICS = (*COUNTS, "estimatedStandardCredits")
ACTION_KEY = ("inputId", "versionId", "goalId")
ACTION_FIELDS = (*ACTION_KEY, "status", "receiptId", "evidenceId")


def number(raw, metric):
    if not raw or raw.strip().lower() == "unknown":
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValueError(f"invalid value for {metric}") from None
    if not value.is_finite() or value < 0:
        raise ValueError(f"invalid value for {metric}")
    if metric in COUNTS:
        if value != value.to_integral_value():
            raise ValueError(f"expected an integer for {metric}")
        return int(value)
    return value


def read_ledger(path, required_fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        missing = sorted(set(required_fields) - set(fields))
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
        if len(fields) != len(set(fields)):
            raise ValueError("duplicate column names")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError("row length does not match the header")
        return fields, rows


def measure(row, metrics):
    values = {metric: number(row.get(metric), metric) for metric in metrics}
    if row.get("metered", "").strip().lower() == "false":
        for metric in METRICS:
            values[metric] = None
    input_tokens = values["inputTokens"]
    output_tokens = values["outputTokens"]
    total = values["totalTokens"]
    if input_tokens is not None and output_tokens is not None:
        computed = input_tokens + output_tokens
        if total is not None and total != computed:
            raise ValueError("totalTokens must equal inputTokens + outputTokens")
        values["totalTokens"] = computed
    for subset, total_metric in (
        ("cachedInputTokens", "inputTokens"), ("reasoningOutputTokens", "outputTokens"),
    ):
        part, whole = values[subset], values[total_metric]
        if part is not None and whole is not None and part > whole:
            raise ValueError(f"{subset} exceeds {total_metric}")
    return values


def add_usage(totals, missing, values):
    for metric, value in values.items():
        if value is None:
            missing[metric] += 1
        else:
            totals[metric] += value


def budget_status(fields, totals, missing, budget, forecast):
    metric, raw_limit = budget
    limit = number(raw_limit, metric)
    estimate = number(forecast, metric)
    if limit is None or (forecast is not None and estimate is None):
        raise ValueError("authorized budget and forecast must be numeric")
    available = metric in fields or (
        metric == "totalTokens" and {"inputTokens", "outputTokens"} <= set(fields)
    )
    observed = totals[metric]
    if available and observed >= limit:
        status, exit_code = "reached", 1
    elif available and estimate is not None and observed + estimate > limit:
        status, exit_code = "forecast_exceeds", 1
    elif not available or missing[metric]:
        status, exit_code = "unknown", 3
    else:
        status, exit_code = "within", 0
    return {
        "metric": metric, "limit": limit, "known": observed,
        "forecast": estimate, "status": status,
    }, exit_code


def report(args):
    fields, rows = read_ledger(args.ledger, [args.step_column])
    metrics = list(dict.fromkeys((*METRICS, *args.metric)))
    if args.authorized_budget and args.authorized_budget[0] not in metrics:
        metrics.append(args.authorized_budget[0])
    if set(metrics) & {args.step_column, *ACTION_FIELDS, "metered"}:
        raise ValueError("metrics require usage columns")
    steps = {}
    for row in rows:
        step = row[args.step_column].strip()
        if not step:
            raise ValueError("missing step identifier")
        counts, missing = steps.setdefault(step, (Counter(), Counter()))
        add_usage(counts, missing, measure(row, metrics))

    zeros = dict.fromkeys(metrics, 0)
    totals, unknown = zeros.copy(), zeros.copy()
    summary = []
    for step, (counts, missing) in steps.items():
        for metric in metrics:
            totals[metric] += counts[metric]
            unknown[metric] += missing[metric]
        summary.append({
            "step": step, "increment": {**zeros, **counts}, "cumulative": totals.copy(),
            "unknownRows": {**zeros, **missing}, "cumulativeUnknownRows": unknown.copy(),
        })
    result = {"steps": summary, "knownTotals": totals, "unknownRows": unknown}
    if args.authorized_budget:
        result["budget"], exit_code = budget_status(
            fields, totals, unknown, args.authorized_budget, args.forecast,
        )
        return result, exit_code
    if args.forecast is not None:
        raise ValueError("forecast requires an authorized budget in the same unit")
    return result, 0


def next_action(args):
    _, rows = read_ledger(args.ledger, ACTION_FIELDS)
    key = (args.input_id, args.version_id, args.goal_id)
    if not all(item.strip() for item in key):
        raise ValueError("action identifiers cannot be empty")
    matches = [row for row in rows if tuple(row[name] for name in ACTION_KEY) == key]
    if args.reason:
        return {"decision": "continue", "reason": args.reason}, 0
    if args.evidence_id and all(row["evidenceId"] != args.evidence_id for row in matches):
        return {"decision": "continue", "reason": "new_evidence"}, 0
    if matches:
        latest = matches[-1]
        if latest["status"] == "verified" and latest["receiptId"].strip():
            return {"decision": "reuse", "receiptId": latest["receiptId"]}, 0
        if latest["status"] == "failed":
            return {"decision": "investigate", "reason": "failed_without_new_evidence"}, 1
    return {"decision": "continue", "reason": "no_matching_receipt_or_failure"}, 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    summary = commands.add_parser("report", help="report step increments and cumulative usage")
    summary.add_argument("ledger", type=Path)
    summary.add_argument("--step-column", default="step")
    summary.add_argument("--metric", action="append", default=[], help="additional additive usage column")
    summary.add_argument("--authorized-budget", nargs=2, metavar=("METRIC", "LIMIT"))
    summary.add_argument("--forecast", help="estimated next increment, in the budget's unit")
    action = commands.add_parser("next", help="check a planned action against prior receipts")
    action.add_argument("ledger", type=Path)
    action.add_argument("--input-id", required=True)
    action.add_argument("--version-id", required=True)
    action.add_argument("--goal-id", required=True)
    action.add_argument("--evidence-id")
    action.add_argument("--reason", choices=("freshness", "requested-retest", "recovery"))
    args = parser.parse_args()
    try:
        result, exit_code = report(args) if args.command == "report" else next_action(args)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=True, indent=2, default=str))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
