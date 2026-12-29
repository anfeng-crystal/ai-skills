"""Preview and execute standard code rules without allocating a bill number."""
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import re

import environment
import database
from numbering_native import RuleList, single
from numbering_state import read_rules, read_serials, require_empty_target, system_database, target_info, verify_deleted
from records_session import native_session


def add_numbering_command(commands):
    menu = commands.add_parser("numbering", help="标准编码规则与专属测试流水")
    modes = menu.add_subparsers(dest="mode", required=True)
    for mode, help_text in (("inspect", "核对 CodeNumber、组织、规则与流水"),
                            ("create", "新增常量和定长流水规则，平台保存后自动启用"),
                            ("enable", "启用指定规则"), ("disable", "禁用指定规则"),
                            ("clear", "删除指定的一条专属断号或最大号"), ("delete", "删除专属测试规则")):
        p = modes.add_parser(mode, help=help_text)
        p.add_argument("--app", required=True, help="业务应用编码")
        if mode == "inspect":
            which = p.add_mutually_exclusive_group(required=True)
            which.add_argument("--form", help="业务对象编码")
            which.add_argument("--names", nargs="+", help="同应用内逐项核对的完整中文对象名")
        else:
            p.add_argument("--form", required=True, help="业务对象编码")
        p.add_argument("--timeout", type=int, default=90)
        p.set_defaults(handler=run, verify_timeout=0, receipt=None, apply=False)
        if mode != "create":
            p.add_argument("--rule-id", required=mode != "inspect", help="规则内码")
        if mode == "inspect":
            p.add_argument("--org-id", help="按适用组织内码比对，含下级而范围未明时单列")
            p.add_argument("--native", action="store_true", help="实查原生选择器，指定规则内码时查最大号和断号页")
            continue
        p.add_argument("--apply", action="store_true", help="提交一次原生操作，省略时只查数据库并预览")
        if mode == "create":
            p.add_argument("--name", required=True)
            p.add_argument("--prefix", required=True)
            p.add_argument("--separator", default="-", help="默认短横线，空串为无分隔符")
            p.add_argument("--digits", type=int, default=6)
            p.add_argument("--initial", type=int, default=1)
            p.add_argument("--step", type=int, default=1)
            p.add_argument("--editable", action="store_true", help="允许手工改号，默认关闭")
            p.add_argument("--renumber-on-edit", action="store_true", help="修改时重新编码，默认保号")
        else:
            p.add_argument("--rule-number", required=True, help="与内码同时核对的规则编码")
        if mode in ("create", "clear", "delete"):
            p.add_argument("--receipt", type=Path, required=mode != "create",
                           help="隔离测试规则的创建回执，新增时指定未占用的 .json 文件，清理时传回原文件")
        if mode == "clear":
            row = p.add_mutually_exclusive_group(required=True)
            row.add_argument("--max-id", help="最大号行内码")
            row.add_argument("--gap-id", help="断号行内码")


def emit(phase, **data):
    print(json.dumps({"step": "numbering-" + phase, "env": environment.selected, **data}, ensure_ascii=False), flush=True)


def rule_spec(args, target):
    for text in (args.name, args.prefix):
        if not text or text.strip() != text or not text.isprintable() or len(text.encode("utf-16-le")) > 100:
            raise ValueError("规则名称和常量须为 1 至 50 字且首尾无空白")
    if "!" in args.prefix or args.separator not in ["", *"-@#$%^&*[]_"]:
        raise ValueError("常量不可含 !，分隔符须来自平台下拉选项")
    if (not 1 <= args.digits <= 25 or len(str(args.initial)) > args.digits or
            any(not 0 < n < 2147483646 for n in (args.initial, args.step))):
        raise ValueError("流水位数须为 1 至 25，起始值不能超位，起始值和步长须为平台允许的正整数")
    example = args.prefix + args.separator + str(args.initial).zfill(args.digits)
    if len(example.encode("utf-16-le")) // 2 > min(50, int(target.get("number_limit") or 50)):
        raise ValueError("编码示例超过单据编号或平台示例框长度")
    return {"name": args.name, "prefix": args.prefix, "separator": args.separator, "digits": args.digits,
            "initial": args.initial, "step": args.step, "editable": args.editable,
            "renumber": args.renumber_on_edit}, example


def org_match(rule, org_id):
    if not rule["orgs"]:
        return "global"
    if not org_id:
        return "scoped"
    if any(o["id"] == org_id for o in rule["orgs"]):
        return "direct"
    if any(o["include_sub"] != "0" for o in rule["orgs"]):
        return "needs_hierarchy_check"
    return "other"


def public(row):
    return {k: v for k, v in row.items() if k not in {"creator", "modifier", "revision"}}


def inspect(args, target, rules):
    if args.org_id and not re.fullmatch(r"[1-9][0-9]{0,18}", args.org_id):
        raise ValueError("组织内码须为正整数")
    if args.rule_id:
        rules = [single((r for r in rules if r["id"] == args.rule_id), "指定对象下的编码规则")]
    result = [dict(public(r), org_match=org_match(r, args.org_id)) for r in rules]
    if args.rule_id:
        result[0]["serials"] = [public(r) for r in read_serials(args.rule_id)]
    emit("inspect", target=target, rules=result, count=len(result), org_id=args.org_id)
    if args.native:
        with native_session(args.timeout) as client:
            page = RuleList(client)
            if args.rule_id:
                page.select_rule(rules[0])
                serials = []
                for kind in ("gap", "max"):
                    _, rows = page.serial_grid(kind)
                    serials.extend({"kind": kind, "id": k, "displayed": v[1]} for k, v in rows.items())
                if {(x["kind"], x["id"]) for x in serials} != {(x["kind"], x["id"]) for x in result[0]["serials"]}:
                    raise ValueError("原生流水列表和数据库行范围不一致")
                emit("native-serials", rule_id=args.rule_id, serials=serials)
            else:
                page.new_editor(target["form"])
                emit("selector", form=target["form"], selectable=True)
    return 0


def check_created(rule, form, spec):
    expected = {"object": form, "name": spec["name"], "status": "C", "enabled": "1",
                "separator": spec["separator"], "renumber": str(int(spec["renumber"])),
                "editable": str(int(spec["editable"])), "preview": "1", "zero_fill": "1",
                "extend_length": "0", "orgs": [], "preset": "0"}
    parts = [{"seq": 0, "kind": "1", "value": spec["prefix"], "separated": "0"},
             {"seq": 1, "kind": "16", "initial": spec["initial"], "step": spec["step"],
              "digits": spec["digits"], "separator": spec["separator"],
              "separated": str(int(bool(spec["separator"])))}]
    if (any(rule.get(k) != v for k, v in expected.items()) or len(rule["parts"]) != 2 or
            any(actual.get(k) != v for actual, want in zip(rule["parts"], parts) for k, v in want.items())):
        raise ValueError("新增规则的配置、分段或状态与预期不符，请按已回读内码核查，勿重复新增")


def registration(target, rule):
    _, origin, account = database.platform_settings()
    # Exclude operational state. Disabling a rule must leave its identity intact.
    binding = [origin, account, target["app_id"], target["entity_id"], target["route"], target["table"],
               rule["creator"], rule["created"], rule["parts"]]
    digest = sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()
    return {"app": target["app"], "form": target["form"], "id": rule["id"],
            "number": rule["number"], "name": rule["name"], "binding": digest}


def save_once(action, target, *, rule_id=None):
    try:
        action()
    except (ValueError, OSError) as error:
        # A lost response may follow a commit. Only the caller's object is re-read.
        rows = read_rules(target)
        emit("unconfirmed", rules=[public(r) for r in rows],
             serials=[public(s) for s in read_serials(rule_id)] if rule_id else [])
        raise ValueError(f"{error}。已停止写入，请核对回读，勿重放") from None


def create(args, target, rules):
    if not target["eligible"]:
        raise ValueError("请先核对单据或基础资料的 CodeNumber、模板标志与运行选择器，未新增规则")
    if rules:
        raise ValueError("该对象已有规则，含禁用或组织级配置，请先 inspect 逐项核对，未新增全局规则")
    spec, example = rule_spec(args, target)
    if args.receipt:
        require_empty_target(target)
        if args.receipt.suffix.lower() != ".json" or os.path.lexists(args.receipt) or not args.receipt.parent.is_dir():
            raise ValueError("请为专属规则指定可新建的 .json 回执路径")
    emit("plan", mode=args.mode, target=target, rule=spec, example=example, expected_enabled=True,
         expected_rows=1, apply=args.apply)
    if not args.apply:
        return 0
    with native_session(args.timeout) as client:
        number, save = RuleList(client).prepare(target["form"], spec, example)
        if target_info(args.app, args.form) != target or read_rules(target, name=args.name):
            raise ValueError("保存前对象或规则已变化，未提交")
        if args.receipt:
            require_empty_target(target)
        path = args.receipt
        with (open(path, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600))
              if path else nullcontext()) as receipt:
            emit("save", form=args.form, rule_number=number)
            if receipt:
                json.dump({"state": "pending", "env": environment.selected, "app": args.app,
                           "form": args.form, "number": number, "name": args.name}, receipt, ensure_ascii=False)
                receipt.flush()
                os.fsync(receipt.fileno())
            failure = None
            try:
                save()
            except (ValueError, OSError) as error:
                failure = str(error)
            after = read_rules(target)
            emit("readback", rules=[public(r) for r in after], response_received=failure is None)
            rule = single((r for r in after if r["number"] == number and r["creator"] == str(client.user_id)),
                          "原生新增规则")
            if len(after) != 1:
                raise ValueError("保存后检测到并发新增，请按原内码核对")
            check_created(rule, args.form, spec)
            if receipt:
                receipt.seek(0)
                json.dump(registration(target, rule), receipt, ensure_ascii=False)
                receipt.truncate()
                receipt.flush()
                os.fsync(receipt.fileno())
    return 0


def cleanup_target(args, target, rules, rule, serials):
    if (len(rules) != 1 or rule["enabled"] != "0" or rule["orgs"] or rule["referenced"] or
            rule["segmented"] or rule["conditional"] or rule["conditions"] or
            [p["kind"] for p in rule["parts"]] != ["1", "16"] or
            any(p["grouped"] != "0" for p in rule["parts"])):
        raise ValueError("只清理已禁用、独占、无分组且无额外引用的测试规则")
    path = args.receipt
    if (path.is_symlink() or not path.is_file() or path.stat().st_size > 16384 or
            json.loads(path.read_text(encoding="utf-8")) != registration(target, rule)):
        raise ValueError("专属规则创建回执与当前站点、对象或规则不一致")
    require_empty_target(target)
    if args.mode == "delete":
        if serials:
            raise ValueError("规则仍有流水，请先按内码逐条清理断号和最大号")
        return None
    kind, row_id = ("gap", args.gap_id) if args.gap_id else ("max", args.max_id)
    serial = single((s for s in serials if s["kind"] == kind and s["id"] == row_id and s["rule_id"] == rule["id"]),
                    "专属流水")
    if kind == "max" and len(serials) != 1:
        raise ValueError("仍有断号或多个最大号，未清理最大号")
    if serial["segment"] or serial["basis"] not in ("", "_split_") or serial["creator"] != rule["creator"]:
        raise ValueError("不允许清理有分段、其他依据或他人创建的流水")
    return serial


def change(args, target, rules):
    rule = single((r for r in rules if r["id"] == args.rule_id and r["number"] == args.rule_number
                   and r["object"] == args.form), "指定业务对象下的规则内码与编码")
    if rule["status"] != "C" or rule["preset"] != "0" or rule["enabled"] not in {"0", "1"}:
        raise ValueError("仅支持标准已审核且非预置的编码规则")
    cleanup = args.mode in {"clear", "delete"}
    serials = read_serials(rule["id"])
    serial = cleanup_target(args, target, rules, rule, serials) if cleanup else None
    enable = args.mode == "enable"
    noop = not cleanup and (rule["enabled"] == "1") == enable
    if enable and not noop and (not target["eligible"] or any(r["enabled"] == "1" for r in rules)):
        raise ValueError("业务对象不可选或已有有效规则，未启用")
    emit("plan", mode=args.mode, target=target, rule=public(rule), serial=public(serial) if serial else None,
         expected_rows=0 if noop else 1, apply=args.apply)
    if noop or not args.apply:
        return 0

    def recheck():
        if (target_info(args.app, args.form) != target or read_rules(target) != rules or
                read_serials(rule["id"]) != serials):
            raise ValueError("业务对象、规则或流水已变化，未继续操作")
        if cleanup:
            require_empty_target(target)

    with native_session(args.timeout) as client:
        if cleanup and str(client.user_id) != rule["creator"]:
            raise ValueError("当前会话不是测试规则创建人，未提交清理")
        page = RuleList(client)
        page.select_rule(rule)
        if cleanup:
            save_once(lambda: page.delete(recheck, serial), target, rule_id=rule["id"])
        else:
            recheck()
            save_once(lambda: page.set_enabled(enable), target, rule_id=rule["id"])
    after = read_rules(target)
    remaining = read_serials(rule["id"])
    emit("readback", rules=[public(r) for r in after], serials=[public(s) for s in remaining])
    if args.mode == "delete":
        ok = not after and verify_deleted(rule["id"])
    elif args.mode == "clear":
        ok = after == rules and remaining == [s for s in serials if s != serial]
    else:
        ok = any(r["id"] == rule["id"] and r["number"] == rule["number"] and
                 r["enabled"] == str(int(enable)) and r["parts"] == rule["parts"] for r in after)
    if not ok:
        raise ValueError("编码规则操作回读未匹配，未重放")
    return 0


def rule_candidates(names):
    """Named rules can outlive a removed entity. Their application is not established."""
    if not names:
        return {}
    labels = {name: (name, name + "编码规则") for name in names}
    matches = {name: [] for name in names}
    with database.cursor(system_database()) as query:
        query.execute("""
            SELECT r.fid AS id, btrim(l.fname) AS name, r.fbizobjectid AS object,
                   r.fenable AS enabled, r.fstatus AS status
            FROM public.t_cr_coderule r
            JOIN public.t_cr_coderule_l l ON l.fid=r.fid AND l.flocaleid='zh_CN'
            WHERE btrim(l.fname)=ANY(%s)
            ORDER BY r.fid LIMIT 51
        """, ([label for pair in labels.values() for label in pair],))
        rows = query.fetchall()
    if len(rows) > 50:
        raise ValueError("同名规则超过 50 条，请逐项核对")
    for row in rows:
        for name, pair in labels.items():
            if row["name"] in pair:
                matches[name].append(dict(row))
    return matches


def inspect_names(args):
    """Resolve exact entity captions in one application, without opening the selector."""
    if args.native or args.rule_id:
        raise ValueError("--names 仅用于只读核对，实查选择器或指定规则请用 --form")
    if args.org_id and not re.fullmatch(r"[1-9][0-9]{0,18}", args.org_id):
        raise ValueError("组织内码须为正整数")
    names = [name.strip() for name in args.names]
    if not all(names) or len(set(names)) != len(names):
        raise ValueError("对象名称不能为空或重复")
    with database.cursor() as query:
        query.execute("""
            SELECT btrim(l.fname) AS name, e.fnumber AS code
            FROM public.t_meta_entitydesign e
            JOIN public.t_meta_entitydesign_l l ON l.fid=e.fid AND l.flocaleid='zh_CN'
            JOIN public.t_meta_bizapp a ON a.fid=e.fbizappid
            WHERE a.fnumber=%s AND btrim(l.fname)=ANY(%s)
            ORDER BY e.fnumber
        """, (args.app, names))
        hits = {name: [] for name in names}
        for row in query.fetchall():
            hits[row["name"]].append(row["code"])
    missing = [name for name in names if not hits[name]]
    try:
        hints = rule_candidates(missing)
    except ValueError as exc:
        emit("lookup-warning", unresolved=missing, reason=str(exc))
        hints = {}
    incomplete = False
    for name, codes in hits.items():
        if len(codes) != 1:
            emit("lookup", app=args.app, name=name, candidates=codes, unverifiedRules=hints.get(name, []),
                 status="ambiguous" if codes else "missing")
            incomplete = True
            continue
        try:
            target = target_info(args.app, codes[0])
            rules = read_rules(target)
        except ValueError as exc:
            emit("lookup", app=args.app, name=name, form=codes[0], status="unavailable", reason=str(exc))
            incomplete = True
            continue
        fields = ("id", "enabled", "status", "preview", "renumber", "editable",
                  "conditional", "segmented", "conditions", "separator", "parts")
        summary = [{**{key: row[key] for key in fields}, "org_match": org_match(row, args.org_id)}
                   for row in rules]
        emit("lookup", app=args.app, name=name, form=codes[0], status="read",
             code_number=target["code_number"], selector_code=target["selector_code"],
             eligible=target["eligible"], org_id=args.org_id, rules=summary)
    return int(incomplete)


def run(args):
    if args.mode == "inspect" and getattr(args, "names", None) is not None:
        return inspect_names(args)
    target = target_info(args.app, args.form)
    rules = read_rules(target, name=args.name if args.mode == "create" else None)
    if args.mode == "inspect":
        return inspect(args, target, rules)
    if args.mode == "create":
        return create(args, target, rules)
    return change(args, target, rules)
