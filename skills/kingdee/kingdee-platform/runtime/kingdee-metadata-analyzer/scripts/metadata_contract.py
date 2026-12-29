#!/usr/bin/env python3
"""Build a compact metadata contract from analyzer outputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


def load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def page_type(form_page: str, page_element: str, plugin_type: str) -> str:
    # The collector can emit the same form number for several distinct APs.
    for text in (plugin_type.lower(), page_element.lower(), form_page.lower()):
        if text.startswith(("operation", "操作")):
            return "operation"
        if any(key in text for key in ("mobilelist", "mobile-list", "mobformap", "移动列表")):
            return "mobile-list"
        if any(key in text for key in ("mobilebill", "mobile-bill", "mobbillformap", "移动")):
            return "mobile-bill"
        if "entry" in text or "分录" in text or "卡片入口" in text:
            return "entry"
    return "pc-form" if form_page else "unknown"


def source_label(item: Dict[str, Any]) -> str:
    raw = str(item.get("sourceType") or item.get("source") or "metadata").lower()
    if "source" in raw or raw in {"java", "local", "workspace"}:
        return "source"
    if "jar" in raw or "decompile" in raw:
        return "jar"
    return "metadata"


def plugin_form_id(item: Dict[str, Any]) -> str:
    if item.get("formPage"):
        return str(item["formPage"])
    if item.get("operation"):
        return f"operation:{item['operation']}"
    return "entity"


def build_forms(inventory: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not inventory:
        return []

    grouped = {}
    for item in inventory.get("plugins", []):
        if not isinstance(item, dict):
            continue
        class_name = str(item.get("className") or "").strip()
        if not class_name:
            continue
        form_id = plugin_form_id(item)
        page_element = str(item.get("pageElement") or item.get("operation") or item.get("type") or "form")
        plugin_type = str(item.get("type") or "")
        kind = page_type(form_id if item.get("formPage") or item.get("operation") else "", page_element, plugin_type)
        form = grouped.setdefault((form_id, kind), {"formId": form_id, "pageType": kind, "plugins": []})
        plugin = {
            "className": class_name,
            "pageElement": page_element,
            "formPage": str(item.get("formPage") or item.get("operation") or ""),
            "source": source_label(item),
        }
        if "enabled" in item:
            plugin["enabled"] = item["enabled"]
        form["plugins"].append(plugin)
    return list(grouped.values())


def normalize_fields(raw_fields: Iterable[Any], evidence: str) -> List[Dict[str, Any]]:
    fields: List[Dict[str, Any]] = []
    for raw in raw_fields:
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("fieldKey") or raw.get("key") or "").strip()
        if not key:
            continue
        field_type = raw.get("fieldType") or raw.get("type") or raw.get("tag")
        raw_evidence = raw.get("evidence") or [evidence]
        if not isinstance(raw_evidence, list):
            raw_evidence = [raw_evidence]
        if all(isinstance(value, str) for value in raw_evidence):
            raw_evidence = sorted(set(raw_evidence))
        fields.append(
            {
                "fieldKey": key,
                "name": raw.get("name") or "",
                "fieldType": field_type or "",
                "entryKey": raw.get("entryKey"),
                "physicalColumn": raw.get("physicalColumn"),
                "evidence": raw_evidence,
            }
        )
        for name in ("sourceEntity", "sourceDepth", "inherited_from", "action", "oid"):
            if name in raw:
                fields[-1][name] = raw[name]
    return fields


def source_evidence(data: Dict[str, Any], label: str, warnings: List[Any]) -> Dict[str, Any]:
    """Keep source status verbatim; absence is not proof of completeness."""
    original = data.get("warnings")
    if isinstance(original, list):
        warnings.extend(original)
    elif original is not None:
        warnings.append(original)
    if data.get("fields") and "fieldEvidence" not in data:
        warnings.append(f"{label}:field_evidence_status_unknown")
    field_status = data.get("fieldEvidence")
    if (data.get("complete") is False or data.get("truncated") is True
            or isinstance(field_status, dict) and field_status.get("chainComplete") is False):
        warnings.append(f"{label}:source_incomplete")
    return {name: data[name] for name in
            ("warnings", "fieldEvidence", "complete", "completeness", "truncated") if name in data}


def source_entity(data: Optional[Dict[str, Any]]) -> str:
    if not data:
        return ""
    entity = data.get("entity")
    if isinstance(entity, dict):
        entity = entity.get("fnumber") or entity.get("entityNumber")
    return str(data.get("entityNumber") or entity or "").strip()


def build_contract(args: argparse.Namespace) -> Dict[str, Any]:
    inventory = load_json(Path(args.inventory)) if args.inventory else None
    quick_cache = load_json(Path(args.quick_cache)) if args.quick_cache else None
    inventory_id, cache_id = source_entity(inventory), source_entity(quick_cache)
    if inventory_id and cache_id and inventory_id != cache_id:
        raise ValueError("inventory and quick-cache identify different entities (entityNumber mismatch)")
    warnings: List[Any] = []
    evidence_by_source = {}
    for label, data in (("inventory", inventory), ("quickCache", quick_cache)):
        if data is not None:
            evidence_by_source[label] = source_evidence(data, label, warnings)

    fields: List[Dict[str, Any]] = []
    if quick_cache:
        fields.extend(normalize_fields(quick_cache.get("fields", []), "cache"))
    if inventory and inventory.get("fields"):
        fields.extend(normalize_fields(inventory.get("fields", []), "entitydesign"))
    if not fields:
        warnings.append("fields_not_available")
    if inventory and not inventory.get("plugins"):
        warnings.append("plugins_not_available")

    return {
        "entityNumber": args.entity_number or inventory_id or cache_id or "unknown",
        "environment": args.environment,
        "forms": build_forms(inventory),
        "fields": fields,
        "warnings": warnings,
        "sourceEvidence": evidence_by_source,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build machine-readable Kingdee metadata contract JSON.")
    parser.add_argument("--inventory", help="Path to cosmic-metadata-analyzer inventory.json")
    parser.add_argument("--quick-cache", help="Path to quick-query cache JSON containing fields")
    parser.add_argument("--entity-number", help="Entity number override")
    parser.add_argument("--environment", default="dev", choices=["dev", "prod", "test", "unknown"], help="Source environment")
    parser.add_argument("--output", help="Write contract JSON to this path instead of stdout")
    args = parser.parse_args()

    if not args.inventory and not args.quick_cache:
        parser.error("at least one of --inventory or --quick-cache is required")

    try:
        contract = build_contract(args)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    payload = json.dumps(contract, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
