"""Load the built-in Java lint catalogs into the scanner's finding format."""
import csv
from pathlib import Path


def load_scan_rules(path, family):
    target = "keyword" if family == "keyword" else "full_class_name"
    method_rule = family in {"method", "loop_method"}
    fields = ["rule_code", "rule_name", "rule_level", target]
    if method_rule:
        fields.append("method_name")
    fields.append("solution")

    path = Path(path)
    rules = []
    seen = set()
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != fields:
            raise ValueError(f"{path.name}: unexpected rule columns")
        for row in reader:
            if None in row or any(not row.get(k) for k in fields if k != "solution") or row["solution"] is None:
                raise ValueError(f"{path.name}:{reader.line_num}: incomplete rule")
            if row["rule_code"] in seen:
                raise ValueError(f"{path.name}:{reader.line_num}: duplicate rule code")
            seen.add(row["rule_code"])
            if target == "full_class_name":
                package, _, short_name = row[target].rpartition(".")
                row.update(package_name=package, class_short_name=short_name)
            if method_rule:
                methods = [m.strip() for m in row["method_name"].split(",")]
                if not all(methods):
                    raise ValueError(f"{path.name}:{reader.line_num}: empty method name")
                rules.extend(dict(row, method_name=method) for method in methods)
            else:
                rules.append(row)
    if not rules:
        raise ValueError(f"{path.name}: no rules loaded")
    return rules


def scan_arguments():
    import argparse

    parser = argparse.ArgumentParser(description="Scan Java source with the packaged Cosmic rules.")
    parser.add_argument("project", nargs="?", type=Path, default=Path.cwd(), help="project directory (default: current directory)")
    parser.add_argument("--file", nargs="+", type=Path, help="one or more Java files in that project")
    args = parser.parse_args()
    root = args.project.resolve()
    if not root.is_dir():
        parser.error("project directory does not exist")
    files = []
    for item in args.file or ():
        source = (root / item).resolve()
        if not source.is_relative_to(root) or source.suffix != ".java" or not source.is_file():
            parser.error(f"not a Java file in the selected project: {item}")
        files.append(str(source))
    return root, files
