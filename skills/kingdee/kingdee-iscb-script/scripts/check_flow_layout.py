#!/usr/bin/env python3
"""Compare two local service-flow snapshots without importing, executing or printing payloads."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import zipfile

import analyze_service_flow as dts


def entries(value):
    return (value[key] for key in sorted(value)) if isinstance(value, dict) else value or []


def separate_layout(scope, geometry, depth=0):
    """Remove presentation fields at known positions only. Keep scripts and business titles."""
    if depth > 32:
        raise dts.InspectionError("子流程超过支持深度")
    for node in entries(scope.get("nodes")):
        coord = node.get("coordinate")
        dimensions = {}
        if isinstance(coord, dict):
            for key in ("x", "y", "width", "height"):
                if key in coord:
                    value = coord.pop(key)
                    if type(value) not in (int, float) or not math.isfinite(value):
                        raise dts.InspectionError("坐标不是有效数值")
                    dimensions[key] = value
            if not coord:
                del node["coordinate"]
        geometry.append(dimensions)
        if node.get("subNode"):
            child = node["subNode"] = dts.unwrap_json(node["subNode"], "subNode")
            separate_layout(child, geometry, depth+1)
    for link in entries(scope.get("links")):
        drawing = {}
        title = link.get("title")
        if isinstance(title, str) or (isinstance(title, dict) and
                all(isinstance(v, str) for v in title.values())):
            drawing["title"] = link.pop("title")
        if isinstance(link.get("path"), str):
            drawing["path"] = link.pop("path")
        geometry.append(drawing)


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def snapshot(path, number):
    records = []
    for src, text, _ in dts.iter_inputs(path, dts.DEFAULT_MAX_INPUT_BYTES, dts.DEFAULT_MAX_ZIP_MEMBERS):
        records.extend(dts.parse_dts_records(text, src))
    matches = [r for r in records if r["value"].get("$entityname") == "isc_service_flow"
               and r["value"].get("number") == number]
    if len(matches) != 1:
        raise dts.InspectionError("快照中须有唯一目标流程")
    diagnostics = []
    flow = dts.inspect_flow(matches[0], diagnostics, [])
    if any(d["severity"] == "error" for d in diagnostics):
        raise dts.InspectionError("存在结构错误，请先核对原始流程")
    value, field = matches[0]["value"], flow["definition_field"]
    root = value[field] = dts.unwrap_json(value[field], field)
    geometry = []
    separate_layout(root, geometry)
    # DTS encodes references as sibling records. Their order can differ on re-export.
    return sorted(canonical(r["value"]) for r in records), geometry, flow["summary"]


def compare(before, after, number):
    left, a, summary = snapshot(before, number)
    right, b, other = snapshot(after, number)
    return {"sameNonLayout": left == right, "layoutChanged": a != b,
            "before": {k: summary[k] for k in ("scope_count", "node_count", "link_count")},
            "after": {k: other[k] for k in ("scope_count", "node_count", "link_count")}}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before", type=Path)
    cli.add_argument("after", type=Path)
    cli.add_argument("--flow", required=True)
    args = cli.parse_args(argv)
    try:
        result = compare(args.before, args.after, args.flow)
    except (OSError, ValueError, OverflowError, RecursionError, zipfile.BadZipFile) as error:
        print("无法核对两个流程快照，请检查输入、唯一编码和结构。", type(error).__name__, file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["sameNonLayout"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
