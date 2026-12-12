#!/usr/bin/env python3
"""Compare the recorded audit fields of two local Cosmic page exports."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree as ET


DESIGNS = {"DesignEntityMeta": ("entity", "EntityMetadata"), "DesignFormMeta": ("form", "FormMetadata")}


class NativeXml(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError("不接受 DTD")


def tag(node):
    return node.tag.rsplit("}", 1)[-1]


def child(node, name):
    matches = [item for item in node if tag(item) == name]
    if len(matches) > 1:
        raise ValueError(f"{name} 重复，无法唯一取证")
    return matches[0] if matches else None


def scalar(node, name):
    item = child(node, name)
    if item is None:
        return None
    if len(item):
        raise ValueError(f"{name} 不是标量")
    return (item.text or "").strip() or None


def audit_fields(node):
    raw = scalar(node, "ModifyDate")
    # A timestamp with unconfirmed units cannot safely establish chronology.
    ms = int(raw) if raw and re.fullmatch(r"[0-9]{13}", raw) else None
    utc = None
    if ms is not None:
        instant = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)
        utc = instant.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return {
        "version": scalar(node, "Version"),
        "modifierRecorded": bool(scalar(node, "ModifierId")),
        "timeStatus": "ms" if ms is not None else "unknown-format" if raw else "missing",
        "modifyDateMs": ms,
        "modifyDateUtc": utc,
    }


def read_dym(path):
    if path.suffix.lower() != ".dym" or not path.is_file():
        raise ValueError("请提供本地 .dym 文件")
    raw = path.read_bytes()
    root = ET.fromstring(raw, parser=ET.XMLParser(target=NativeXml()))
    designs = child(root, "DesignMetas")
    if tag(root) != "DeployMetadata" or designs is None:
        raise ValueError("缺少普通页面导出的 DeployMetadata/DesignMetas")
    source = {"file": path.name, "sha256": hashlib.sha256(raw).hexdigest(),
              "packageVersion": scalar(root, "Version"), "otherDesignCount": 0}
    units = {}
    for header in designs:
        if tag(header) not in DESIGNS:
            source["otherDesignCount"] += 1
            continue
        kind, payload_name = DESIGNS[tag(header)]
        number = scalar(header, "Number")
        key = (kind, number)
        if not number or key in units:
            raise ValueError("设计单元的类型和 Number 缺失或重复")
        data = child(header, "DataXml")
        if data is None or len(data) != 1 or tag(data[0]) != payload_name:
            raise ValueError(f"DataXml 需有唯一的 {payload_name}")
        fields = {"header": header}
        if any(tag(item) in {"ModifyDate", "ModifierId", "Version"} for item in data[0]):
            fields["payload"] = data[0]
        units[key] = fields
    if not units:
        raise ValueError("未找到实体或表单设计")
    return source, units


def compare_layer(left, right, matched):
    before = audit_fields(left) if left is not None else None
    after = audit_fields(right) if right is not None else None
    delta = modifier_changed = None
    if matched and before and after:
        if before["modifyDateMs"] is not None and after["modifyDateMs"] is not None:
            delta = after["modifyDateMs"] - before["modifyDateMs"]
        if before["modifierRecorded"] and after["modifierRecorded"]:
            modifier_changed = scalar(left, "ModifierId") != scalar(right, "ModifierId")
    return {"before": before, "after": after, "deltaMs": delta, "modifierChanged": modifier_changed}


def compare(before, after):
    first, old = read_dym(before)
    second, new = read_dym(after)
    units = []
    for kind, number in sorted(old.keys() | new.keys()):
        left = old.get((kind, number), {})
        right = new.get((kind, number), {})
        if left and right:
            a, b = scalar(left["header"], "Id"), scalar(right["header"], "Id")
            status = "identity-unknown" if not a or not b else "matched" if a == b else "identity-changed"
        else:
            status = "removed" if left else "added"
        audit = {layer: compare_layer(left.get(layer), right.get(layer), status == "matched")
                 for layer in sorted(left.keys() | right.keys())}
        units.append({"kind": kind, "number": number, "status": status, "audit": audit})
    return {"evidence": "local-export-only", "before": first, "after": second, "units": units}


def main():
    parser = argparse.ArgumentParser(description="离线对比两个普通页面 .dym 文件的设计审计属性")
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        result = compare(args.before, args.after)
    except (OSError, LookupError, ET.ParseError, UnicodeError):
        parser.error("DYM 文件不可读、编码不支持或 XML 损坏")
    except ValueError as exc:
        parser.error(f"DYM 格式不支持或证据有歧义，{exc}")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
