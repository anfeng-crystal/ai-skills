"""Preflight, run and reconcile a bounded list of native record actions."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
from time import monotonic, sleep

import environment
from records_data import (EDITABLE_REFERENCES, check_value, checked_number, model_for, persisted, positive_id,
                          reference_entity, verify_reference)
from records_session import native_session

MODES = ("new", "update", "submit", "unsubmit", "audit", "unaudit", "delete")


def add_records_command(commands):
    parser = commands.add_parser("record", help="资料、单据的原生增改、状态操作及主键回读")
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("describe", "show", "review-samples", *MODES):
        command = modes.add_parser(mode)
        command.add_argument("form", help="业务对象编码")
        command.add_argument("--app", required=True, help="运行期业务应用编码")
        command.set_defaults(timeout=90, verify_timeout=5, handler=run_record)
        if mode == "show":
            match = command.add_mutually_exclusive_group(required=True)
            match.add_argument("--number")
            match.add_argument("--id")
            command.add_argument("--field", action="append", default=[], help="单头字段或 分录.字段，可重复")
            command.add_argument("--expect", choices=("present", "absent"), default="present")
        elif mode == "review-samples":
            command.add_argument("--input", type=Path, required=True, help="待验的新建样本 JSON 文件")
            command.add_argument("--numbering", required=True, choices=("automatic", "manual"),
                                 help="按已确认的业务规范选择自动或手工编号")
            command.add_argument("--org-id", help="本次实际组织内码")
            command.add_argument("--editable", action="store_true", help="预期自动规则允许手改，样本仍省略编号")
        elif mode in MODES:
            command.add_argument("--input", type=Path, required=True, help="一项或多项操作的 JSON 文件")
            command.add_argument("--apply", action="store_true", help="整批预检通过后逐条执行，缺省只预检")
            command.add_argument("--reuse-only", action="store_true", help="仅复用当前工程已验证的 CLI 会话")
            command.add_argument("--timeout", type=int, default=90)
            command.add_argument("--verify-timeout", type=int, default=5)
            if mode == "delete":
                command.add_argument("--detail", action="store_true", help="按主键打开原生详情并核对后删除，不检索列表")


def emit(step, **data):
    print(json.dumps(dict(step=step, env=environment.selected, **data), ensure_ascii=False, default=str), flush=True)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"输入存在重复键 {key}")
        result[key] = value
    return result


def load_batch(path, *, with_digest=False):
    def invalid_constant(_):
        raise ValueError("不接受非有限数值")

    limit = 8 * 1024 * 1024
    if not path.is_file():
        raise ValueError("请提供不超过 8 MB 的 JSON 文件")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("请提供不超过 8 MB 的 JSON 文件")
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys,
                       parse_float=Decimal, parse_constant=invalid_constant)
    rows = value if isinstance(value, list) else [value]
    if not 1 <= len(rows) <= 100 or not all(isinstance(r, dict) for r in rows):
        raise ValueError("批次须为单个对象或 1 至 100 个对象的数组")
    return (rows, sha256(raw).hexdigest()) if with_digest else rows


def check_keys(row, allowed):
    if not isinstance(row, dict) or set(row) - allowed:
        raise ValueError(f"只支持这些参数 {', '.join(sorted(allowed))}")


def check_fields(table, fields, *, edit=False):
    if not isinstance(fields, dict):
        raise ValueError("字段须为 JSON 对象")
    for key, value in fields.items():
        prop = table.prop(key, edit=edit)
        check_value(prop, value)
        if edit and prop["_Type_"] in EDITABLE_REFERENCES:
            verify_reference(prop, value)


def matches(record, values):
    return all(record.get(k) == persisted(v) for k, v in values.items())


def check_entries(model, mode, entries):
    if not isinstance(entries, dict):
        raise ValueError("entries 须为按分录标识组织的对象")
    selected = {}
    for key, changes in entries.items():
        if key not in model.entries or not isinstance(changes, list) or not 1 <= len(changes) <= 500:
            raise ValueError(f"分录 {key} 应为标准分录，且包含 1 至 500 个变更")
        table = model.entries[key]
        selected[key] = set()
        seen = set()
        for change in changes:
            check_keys(change, {"id", "fields", "expect", "delete"})
            if "id" in change:
                pk = positive_id(change["id"])
                if mode != "update" or pk in seen:
                    raise ValueError(f"{key} 含重复内码或新增时指定了已有分录")
                seen.add(pk)
            elif "delete" in change or "expect" in change:
                raise ValueError("分录删除或核对旧值须给出原分录内码")
            if "delete" in change:
                if change["delete"] is not True or "fields" in change:
                    raise ValueError("删除分录须指定 delete=true 且不能同时改值")
            elif not change.get("fields"):
                raise ValueError(f"{key} 缺少分录写入字段")
            for part in ("expect", "fields"):
                values = change.get(part, {})
                check_fields(table, values, edit=part == "fields")
                selected[key].update(values)
            operation = "deleteentry" if change.get("delete") else "newentry" if "id" not in change else None
            if operation:
                model.route("form", operation)
                if model.operations[operation].get("parameter", {}).get("entryId") != key:
                    raise ValueError(f"运行期 {operation} 与分录 {key} 不匹配")
    return selected


def expected_entries(before, changes):
    """Compute each expected surviving row from its persisted ID, never its display index."""
    expected = {}
    for key, items in changes.items():
        rows = before.get("entries", {}).get(key, []) if before else []
        by_id = {row["id"]: dict(row["fields"]) for row in rows}
        if len(rows) != len(by_id) or len({r["seq"] for r in rows}) != len(rows):
            raise ValueError(f"{key} 现有分录内码或行号不唯一")
        added = []
        for item in items:
            pk = item.get("id")
            values = {k: persisted(v) for k, v in item.get("fields", {}).items()}
            if pk is None:
                added.append((None, values))
                continue
            if pk not in by_id or not matches(by_id[pk], item.get("expect", {})):
                raise ValueError(f"{key} 的分录 {pk} 不属于该单或旧值不符")
            if item.get("delete"):
                del by_id[pk]
            else:
                by_id[pk].update(values)
        expected[key] = list(by_id.items()) + added
        if len(expected[key]) > 500:
            raise ValueError("保存后的分录超出可核对行数")
    return expected


@dataclass
class Plan:
    model: object
    mode: str
    row: dict
    filters: dict
    keys: set
    entry_keys: dict
    before: object
    target_status: str
    target_entries: dict

    def read(self):
        return self.model.read(self.filters, self.keys, self.entry_keys)

    def guard(self):
        if self.read() != self.before:
            raise ValueError("预检后目标记录或分录已经变化，本次动作已停止")

    def valid(self, actual):
        if self.mode == "delete":
            return actual is None
        if not actual or not actual["number"] or actual["status"] != self.target_status:
            return False
        try:
            positive_id(actual.get("id"))
            checked_number(actual["number"])
            for key in self.target_entries:
                for row in actual["entries"][key]:
                    positive_id(row.get("id"))
        except ValueError:
            return False
        if self.before and actual["id"] != self.before["id"]:
            return False
        if "number" in self.row and actual["number"] != self.row["number"]:
            return False
        expected = dict(self.before["fields"]) if self.before else {}
        expected.update(self.row.get("fields", {}))
        if not matches(actual["fields"], expected):
            return False
        for key, target in self.target_entries.items():
            rows = actual["entries"][key]
            ids = {r["id"] for r in rows}
            if len(ids) != len(rows) or len(rows) != len(target) or len({r["seq"] for r in rows}) != len(rows):
                return False
            old_ids = {r["id"] for r in self.before["entries"][key]} if self.before else set()
            for row, (pk, fields) in zip(rows, target):
                if not row["id"] or (row["id"] != pk if pk else row["id"] in old_ids):
                    return False
                if not matches(row["fields"], fields):
                    return False
        return True

    def verify(self):
        actual = self.read()
        if not self.valid(actual):
            return actual, False
        if actual is None:
            by_number = self.model.read({self.model.number: self.row["number"]}, [])
            return actual, by_number is None and not self.model.has_entries(self.before["id"])
        # Check both persistent identities independently, including server-assigned numbers.
        by_number = self.model.read({self.model.number: actual["number"]}, [])
        by_id = self.model.read({"id": actual["id"]}, self.keys, self.entry_keys)
        return actual, bool(by_number and by_number["id"] == actual["id"] and by_id == actual)


def plan_record(model, mode, row):
    new, saving = mode == "new", mode in ("new", "update")
    allowed = {"number", "status"}
    if not new:
        allowed |= {"id", "expect"}
    if saving:
        allowed |= {"fields", "entries"}
    check_keys(row, allowed)
    fields, old = row.get("fields", {}), row.get("expect", {})
    check_fields(model.head, fields, edit=True)
    check_fields(model.head, old)
    keys = set(fields) | set(old)
    if keys & {model.status, model.number}:
        raise ValueError("编码和状态请放在顶层，禁止用字段赋值改号或改状态")
    if saving:
        if not fields and not row.get("entries"):
            raise ValueError("保存至少需要一项字段或分录变更")
        model.route("form", "save")
        model.route("list" if new else "form", "new" if new else "modify")
    else:
        model.route("list", mode)
    entry_keys = check_entries(model, mode, row.get("entries", {}))
    if "number" in row:
        check_value(model.head.prop(model.number), checked_number(row["number"]))
    if new:
        if model.auto and "number" in row:
            raise ValueError("已启用原生编号，请省略 number，保存后回读正式编号")
        if "number" not in row and (not model.auto or not fields):
            raise ValueError("未开启原生编码规则或缺少可唯一定位的单头字段，请提供编码")
        filters = {model.number: row["number"]} if "number" in row else fields
        if model.read(filters, keys):
            raise ValueError("编码或自动编号定位字段已有匹配，请按原记录回读，未重复新增")
        before = None
        target = row.get("status", model.default_status)
    else:
        filters = {"id": positive_id(row.get("id"))}
        checked_number(row.get("number"))
        before = model.read(filters, keys, entry_keys)
        if (not before or before["number"] != row["number"] or before["status"] != row.get("status")
                or not matches(before["fields"], old)):
            raise ValueError("原内码、编码、状态或预期字段与当前记录不符")
        if mode in ("update", "delete") and before["status"] not in {"A", "D", "Z"}:
            raise ValueError("修改、删除仅允许暂存或退回的记录，请先核对原生状态")
        target = before["status"]
        if mode not in ("update", "delete"):
            param = model.operations[mode].get("parameter", {})
            target = param.get("value")
            if param.get("statusProp") != model.status or target == before["status"]:
                raise ValueError("状态操作与目标状态不匹配或已生效，请按原内码核对")
    if not isinstance(target, str) or not target.strip():
        raise ValueError("未确定保存或状态操作后的目标状态")
    return Plan(model, mode, row, filters, keys, entry_keys, before, target,
                expected_entries(before, row.get("entries", {})))


def readback(plan, timeout):
    deadline = monotonic() + timeout
    while True:
        actual, ok = plan.verify()
        if ok or monotonic() >= deadline:
            return actual, ok
        sleep(min(0.4, max(0, deadline - monotonic())))


def batch_plans(model, mode, rows):
    plans = []
    seen = set()
    for i, row in enumerate(rows, 1):
        try:
            plan = plan_record(model, mode, row)
            identifiers = [("id", row["id"])] if "id" in row else []
            if "number" in row:
                identifiers.append(("number", row["number"]))
            else:
                identifiers.append(("fields", tuple(sorted((k, persisted(v)) for k, v in plan.filters.items()))))
            if any(key in seen for key in identifiers):
                raise ValueError("同一批次含重复主键、编码或自动编号定位字段")
            seen.update(identifiers)
            plans.append(plan)
        except ValueError as error:
            raise ValueError(f"批次第 {i} 项预检失败，整批未执行。{error}") from None
    return plans


def report_record(model, args):
    keys, entries = set(), {}
    for field in args.field:
        if "." in field:
            entry, key = field.split(".", 1)
            if entry not in model.entries:
                raise ValueError(f"未找到可独立回读的标准分录 {entry}")
            model.entries[entry].prop(key)
            entries.setdefault(entry, set()).add(key)
        else:
            model.head.prop(field)
            keys.add(field)
    filters = {"id": positive_id(args.id)} if args.id is not None else {model.number: checked_number(args.number)}
    actual = model.read(filters, keys, entries)
    passed = (actual is not None) == (args.expect == "present")
    emit("record-show", app=model.app, form=model.form, passed=passed, record=actual)
    return 0 if passed else 1


def describe_fields(table):
    return {k: {"type": p["_Type_"], "required": bool(p.get("MustInput")),
                **({"reference": reference_entity(p)} if p["_Type_"] in EDITABLE_REFERENCES else {}),
                **({"editable": False} if p["_Type_"] == "MainOrgProp" else {})}
            for k, p in table.fields.items() if not p.get("Sys")}


def run_record(args):
    if args.mode == "review-samples":
        from record_sample_review import run_sample_review
        return run_sample_review(args, load_batch, batch_plans, emit)
    model = model_for(args.form, args.app)
    if args.mode == "describe":
        emit("record-describe", app=model.app, form=model.form, table=model.head.name, number=model.number,
             status=model.status, initial=model.default_status, code_number=model.auto,
             fields=describe_fields(model.head), entries={k: describe_fields(v) for k, v in model.entries.items()},
             operations=[k for k, active in model.routes["operations"].items()
                         if active and k in {*MODES, "modify", "save", "newentry", "deleteentry"}])
        return 0
    if args.mode == "show":
        return report_record(model, args)
    plans = batch_plans(model, args.mode, load_batch(args.input))
    detail = args.mode == "delete" and getattr(args, "detail", False)
    if detail:
        model.route("form", "delete")
    emit("record-preflight", **({"via": "detail"} if detail else {}), app=model.app, form=model.form, operation=args.mode, count=len(plans),
         apply=args.apply, targets=[{"id": p.row.get("id"), "number": p.row.get("number"),
                                    "from": p.before["status"] if p.before else None,
                                    "to": None if p.mode == "delete" else p.target_status,
                                    "fields": list(p.row.get("fields", {})),
                                    "entries": {k: len(v) for k, v in p.row.get("entries", {}).items()}}
                                   for p in plans])
    if not args.apply:
        return 0

    from records_forms import RecordForms

    with native_session(args.timeout, reuse_only=args.reuse_only) as session:
        forms = RecordForms(session, model)
        for index, plan in enumerate(plans, 1):
            failure = None
            initial = None
            try:
                plan.guard()
                if detail:
                    forms.delete_detail(plan)
                else:
                    initial = forms.execute(plan)
            except ValueError as error:
                failure = str(error)
            try:
                record, matched = readback(plan, args.verify_timeout if not failure else 0)
            except ValueError as error:
                emit("record-readback", index=index, passed=False, state="unknown", error=str(error),
                     remaining=len(plans) - index, action_error=failure)
                return 1
            passed = not failure and matched
            emit("record-readback", index=index, form=model.form, operation=plan.mode, passed=passed,
                 matched=matched, record=record, error=failure, remaining=len(plans) - index,
                 **({"initialNumber": initial} if plan.mode == "new" and initial else {}))
            if not passed:
                return 1
    return 0
