#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["tree-sitter==0.26.0", "tree-sitter-typescript==0.23.2"]
# ///
"""Read method declarations from one target SDK file, without running project code."""
import argparse
import json
from pathlib import Path
import sys


def declaring_type(node):
    """Keep the declaration name intact, even when looking up a KingScript export alias."""
    names = [node.child_by_field_name("name").text.decode()]
    parent = node.parent
    while parent:
        if parent.type in ("internal_module", "module"):
            names.append(parent.child_by_field_name("name").text.decode())
        parent = parent.parent
    return ".".join(reversed(names))


def matches_owner(declared, owner):
    if not owner:
        return True
    full = declared.removeprefix("$.")
    short = full.split(".")[-1]
    if owner in (declared, full, short):
        return True
    # The generated $ namespace splits instance, static and constructor declarations.
    return declared.startswith("$.") and any(
        owner.removeprefix("$.") + suffix in (full, short) for suffix in ("$", "_S", "_C")
    )


def lookup(path, method, owner):
    from tree_sitter import Language, Parser, Query, QueryCursor
    import tree_sitter_typescript

    language = Language(tree_sitter_typescript.language_typescript())
    data = path.read_text(encoding="utf-8-sig").encode()
    root = Parser(language).parse(data).root_node
    if root.has_error:
        raise ValueError(f"{path.name} 存在无法解析的 TypeScript 声明，请检查源文件")
    query = Query(language, "[(method_signature) (abstract_method_signature) (construct_signature)] @member")
    nodes = QueryCursor(query).captures(root).get("member", [])
    matches = []
    for node in nodes:
        name = node.child_by_field_name("name")
        if (name.text.decode() if name else "new") != method:
            continue
        container = node.parent.parent
        if container.type not in ("interface_declaration", "class_declaration", "abstract_class_declaration"):
            continue
        declared = declaring_type(container)
        if matches_owner(declared, owner):
            matches.append((node.start_byte, declared, node.text.decode()))
    # Byte offsets preserve overload order and avoid unreliable Point rows on large SDKs.
    rows = []
    line, previous = 1, 0
    for offset, declared, signature in sorted(matches):
        line += data.count(b"\n", previous, offset)
        previous = offset
        rows.append({"file": path.name, "line": line, "declaring_type": declared,
                     "method_name": method, "signature": signature})
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("declaration", type=Path, help="target SDK .d.ts (often the module index.d.ts)")
    cli.add_argument("method", help="exact method name, or new for a construct signature")
    cli.add_argument("--owner", help="declaring interface/class or KingScript export, qualified if needed")
    args = cli.parse_args()
    if not args.declaration.name.endswith(".d.ts") or not args.method.strip() or (args.owner is not None and not args.owner.strip()):
        cli.error("请指定 .d.ts 声明文件和非空名称")
    try:
        rows = lookup(args.declaration, args.method, args.owner)
    except ImportError:
        cli.error("缺少解析器，请用 uv run --script 启动本脚本，按内嵌版本安装依赖")
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
