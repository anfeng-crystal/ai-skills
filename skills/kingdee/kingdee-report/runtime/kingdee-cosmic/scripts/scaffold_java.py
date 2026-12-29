"""Render one new Java class from a caller-provided, authorized local template."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

PACKAGE = re.compile(r"[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)*")
CLASS = re.compile(r"[A-Z_$][A-Za-z0-9_$]*")
PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z_0-9]*)\}")
KEYWORDS = set("abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for goto if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null _".split())


def valid_package(package):
    return len(package) <= 160 and PACKAGE.fullmatch(package) and not KEYWORDS.intersection(package.split("."))


def scaffold(args):
    if not valid_package(args.package) or len(args.class_name) > 128 or not CLASS.fullmatch(args.class_name) or args.class_name == "_":
        raise ValueError("invalid_identifier")
    parent_pkg, _, parent_class = args.parent_full_name.rpartition(".")
    if args.parent_full_name and (not valid_package(parent_pkg) or not CLASS.fullmatch(parent_class)):
        raise ValueError("invalid_parent_class")
    if len(args.desc) > 300 or any(x in args.desc for x in ("\r", "\n", "\\", "*/", "${")):
        raise ValueError("invalid_description")
    with args.template.open("rb") as file:
        template = file.read(64 * 1024 + 1)
    if len(template) > 64 * 1024 or b"\x00" in template:
        raise ValueError("invalid_template")
    template = template.decode("utf-8")
    fields = {
        "PACKAGE_NAME": args.package, "CLASS_NAME": args.class_name,
        "PARENT_FULL_NAME": args.parent_full_name, "PARENT_SIMPLE_NAME": parent_class,
        "DESC": args.desc,
    }
    used = set(PLACEHOLDER.findall(template))
    if used - fields.keys() or not {"PACKAGE_NAME", "CLASS_NAME"} <= used:
        raise ValueError("invalid_template_fields")
    if {"PARENT_FULL_NAME", "PARENT_SIMPLE_NAME"} & used and not args.parent_full_name:
        raise ValueError("explicit_parent_class_required")
    output = PLACEHOLDER.sub(lambda m: fields[m[1]], template)
    if "${" in output:
        raise ValueError("unresolved_template_fields")
    source = args.source_root.resolve(strict=True)
    rel = Path(*args.package.split("."), args.class_name + ".java")
    dest = source / rel
    if not source.is_dir() or dest.resolve() != dest:
        raise ValueError("unsafe_output_path")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.parent.resolve() != dest.parent:
        raise ValueError("unsafe_output_path")
    with dest.open("x", encoding="utf-8", newline="\n") as file:
        file.write(output)
    return {"status": "pass", "file": rel.as_posix(), "compiled": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--class-name", required=True)
    parser.add_argument("--parent-full-name", default="")
    parser.add_argument("--desc", default="")
    args = parser.parse_args()
    try:
        result = scaffold(args)
    except FileExistsError:
        result = {"status": "fail", "reason": "output_exists"}
    except UnicodeError:
        result = {"status": "fail", "reason": "invalid_utf8_template"}
    except (OSError, RuntimeError):
        result = {"status": "fail", "reason": "local_file_unavailable"}
    except ValueError as error:
        result = {"status": "fail", "reason": str(error)}
    print(json.dumps(result))
    return 0 if result["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
