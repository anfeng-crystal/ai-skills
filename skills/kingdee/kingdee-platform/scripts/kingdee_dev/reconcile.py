"""Read independent source totals and reconcile approved report output files."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from pathlib import Path

import database
import environment
from reconcile_query import fields, prepare


def add_reconcile_command(commands):
    menu = commands.add_parser("reconcile", help="只读独立复算、前后快照或授权报表结果对账")
    modes = menu.add_subparsers(dest="mode", required=True)
    run = modes.add_parser("run")
    run.add_argument("--contract", type=Path, required=True, help="数据源、关联、统计和报表输出映射 JSON")
    run.add_argument("--actual", type=Path, help="已有授权的报表接口原始 JSON 输出或 JSON 数据行")
    run.add_argument("--before", type=Path, help="相同口径、修改前的独立复算回执 JSON")
    run.set_defaults(handler=run_reconcile, timeout=8, verify_timeout=0)


def unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("JSON 含重复键")
    return result


def invalid_constant(_):
    raise ValueError("JSON 不允许非有限数值")


def load_json(path):
    if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("请提供存在且不超过 16 MB 的 JSON 文件")
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal,
                      parse_constant=invalid_constant, object_pairs_hook=unique_object)


def json_value(value):
    if isinstance(value, (Decimal, datetime, date)):
        return str(value) if isinstance(value, Decimal) else value.isoformat()
    raise TypeError(f"不支持此结果字段类型 {type(value).__name__}")


def contract_id(contract):
    frozen = json.dumps(contract, sort_keys=True, ensure_ascii=False, default=json_value)
    return sha256(frozen.encode("utf-8")).hexdigest()


def select_rows(query, prepared):
    for alias, check in prepared.checks:
        query.execute(check.sql, check.params)
        if query.fetchone() is not None:
            raise ValueError(f"关联 {alias} 在指定来源范围内存在重复键，无法可靠复算")
    query.execute(prepared.result.sql, prepared.result.params)
    rows = [dict(row) for row in query.fetchall()]
    if len(rows) > prepared.limit:
        raise ValueError("独立复算超过行数上限，请缩小范围后再对账")
    return rows


def nested(value, path):
    if not isinstance(path, list) or not all(isinstance(item, str) and item for item in path):
        raise ValueError("JSON 路径以字段名数组表示")
    for key in path:
        if not isinstance(value, dict) or key not in value:
            raise ValueError(f"报表结果缺少 JSON 字段 {key}")
        value = value[key]
    return value


def actual_rows(response, config, prepared):
    cfg = fields(config, ("rowsPath", "columns", "require", "totalPath"), ("rowsPath", "columns"))
    conditions = cfg.get("require", [])
    if not isinstance(conditions, list):
        raise ValueError("actual.require 应为输出状态与范围的数组")
    for condition in conditions:
        check = fields(condition, ("path", "equals"), ("path", "equals"))
        received = nested(response, check["path"])
        if type(received) is not type(check["equals"]) or received != check["equals"]:
            raise ValueError("报表结果状态或查询范围与对账契约不符")
    columns = cfg["columns"]
    keys = prepared.dimensions + prepared.measures
    if (not isinstance(columns, dict) or set(columns) != set(keys)
            or not all(isinstance(value, str) and value for value in columns.values())
            or len(set(columns.values())) != len(columns)):
        raise ValueError("报表列须一一映射到独立复算的全部输出列")
    rows = nested(response, cfg["rowsPath"])
    if not isinstance(rows, list) or len(rows) > prepared.limit:
        raise ValueError("报表明细须为完整数组且不超过对账上限")
    if "totalPath" in cfg:
        total = nested(response, cfg["totalPath"])
        if type(total) is not int or total != len(rows):
            raise ValueError("报表提供的合计行数与已取得的完整结果不一致，请补齐分页")
    result = []
    for row in rows:
        if not isinstance(row, dict) or not set(columns.values()) <= row.keys():
            raise ValueError("报表明细缺少映射列")
        result.append({key: row[value] for key, value in columns.items()})
    return result


def measure(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("统计列不接受布尔值")
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("对账统计列须为有限的数值或 NULL") from None
    if not result.is_finite():
        raise ValueError("对账统计列须为有限的数值或 NULL")
    return result


def rows_index(rows, prepared):
    values = {}
    for row in rows:
        if not isinstance(row, dict) or not set(prepared.dimensions + prepared.measures) <= row.keys():
            raise ValueError("对账记录缺少维度或统计列")
        dimensions = [row[key] for key in prepared.dimensions]
        if any(isinstance(value, (list, dict)) for value in dimensions):
            raise ValueError("报表维度应为标量")
        key = json.dumps(dimensions, ensure_ascii=False, default=json_value)
        if key in values:
            raise ValueError("对账结果中含重复的分组键")
        values[key] = ([row[key] for key in prepared.dimensions], {key: measure(row[key]) for key in prepared.measures})
    return values


def differences(expected, actual, prepared):
    left, right = rows_index(expected, prepared), rows_index(actual, prepared)
    diffs = []
    for key in sorted(left.keys() | right.keys()):
        if key not in left or key not in right:
            missing = key not in right
            dims, values = left[key] if missing else right[key]
            diffs.append({"key": dims, "kind": "missing" if missing else "extra",
                          "expected": values if missing else None, "actual": None if missing else values})
            continue
        dims, expected_values = left[key]
        actual_values = right[key][1]
        changes = {field: {"expected": expected_values[field], "actual": actual_values[field]}
                   for field in prepared.measures if expected_values[field] != actual_values[field]}
        if changes:
            diffs.append({"key": dims, "kind": "different", "values": changes})
    return diffs


def run_reconcile(args):
    contract = load_json(args.contract)
    prepared = prepare(contract)
    if contract["env"] != environment.selected:
        raise ValueError("对账契约环境与 CLI 选择不一致")
    digest = contract_id(contract)
    actual = actual_rows(load_json(args.actual), contract.get("actual"), prepared) if args.actual else None
    before = load_json(args.before) if args.before else None
    if args.before and (not isinstance(before, dict) or before.get("contractId") != digest
                        or before.get("env") != environment.selected or not isinstance(before.get("expected"), list)):
        raise ValueError("修改前快照须来自相同环境、范围与复算契约")
    route = contract["route"]
    dbname = database.route_database(route) if route is not None else None
    with database.cursor(dbname) as query:
        query.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        expected = select_rows(query, prepared)
    rows_index(expected, prepared)
    result = {"env": environment.selected, "route": contract["route"], "contractId": digest,
              "expected": expected, "rowCount": len(expected), "actualChecked": actual is not None}
    if actual is not None:
        diff = differences(expected, actual, prepared)
        result.update(matches=not diff, differences=diff)
    if before is not None:
        result["changesSinceBefore"] = differences(before["expected"], expected, prepared)
    print(json.dumps(result, ensure_ascii=False, default=json_value))
    return 1 if actual is not None and diff else 0
