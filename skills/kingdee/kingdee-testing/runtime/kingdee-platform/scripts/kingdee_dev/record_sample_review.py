"""Review sample identities, numbering and values before any form session is opened."""

from numbering import org_match
from numbering_state import read_rules, target_info
from records_data import checked_number, model_for, positive_id

CODE_RULE_OP = "kd.bos.business.plugin.CodeRuleOp"


def check_sample_selection(rows, numbering):
    """Reject fabricated identities before reading a store or opening a form."""
    for index, sample in enumerate(rows, 1):
        entries = sample.get("entries", {})
        fields = sample.get("fields", {})
        if not isinstance(entries, dict) or not isinstance(fields, dict):
            raise ValueError(f"样本第 {index} 项字段和分录须为对象")
        for key, lines in entries.items():
            if not isinstance(lines, list) or any(not isinstance(line, dict) for line in lines):
                raise ValueError(f"样本第 {index} 项分录 {key} 须为对象数组")
            if any("id" in line for line in lines):
                raise ValueError(f"样本第 {index} 项预设了分录主键，新增须由平台生成")
        if "id" in sample:
            raise ValueError(f"样本第 {index} 项预设了主键，新增须由平台生成主键")
        if numbering == "automatic":
            if "number" in sample or "billno" in sample:
                raise ValueError(f"样本第 {index} 项填写了编号，自动编码须省略 number")
            if not sample.get("fields"):
                raise ValueError(f"样本第 {index} 项缺少可用于独立回读的单头业务字段")
        else:
            try:
                checked_number(sample.get("number"))
            except ValueError:
                raise ValueError(f"样本第 {index} 项手工编号须为业务已确认的非空编码") from None


def configured_numbering(target, rules, operations, numbering, org_id, editable):
    """Confirm simple rules; conditional selection needs native evidence."""
    active = [rule for rule in rules if rule["enabled"] == "1" and rule["status"] == "C"]
    possible = [rule for rule in active if org_match(rule, org_id) != "other"]
    if not target.get("storage_verified"):
        raise ValueError("目标设计、运行和存储表映射不一致")
    code_switch = str(target.get("code_number")).lower()
    if numbering == "manual":
        if code_switch in {"1", "true"} or possible:
            raise ValueError("该目标仍有自动编码开关或可能生效的规则，不能按手工编号审查")
        return {"numbering": numbering, "intendedIssueAt": "operator"}

    if code_switch not in {"1", "true"} or target.get("eligible") is not True:
        raise ValueError("目标的设计期编码开关或运行期标准编码对象未生效")
    if len(possible) != 1:
        raise ValueError("当前对象与组织未确认唯一启用规则，请先配置或校正标准编码")
    rule = possible[0]
    if (str(rule["object"]).lower() not in {target["form"].lower(), target["entity_id"].lower()}
            or org_match(rule, org_id) not in {"global", "direct"}
            or rule.get("conditional") is not False or rule.get("conditions") is not False
            or not rule.get("parts")):
        raise ValueError("规则归属、条件、组织范围或分段未确认，请核对实际原生选择")
    if rule.get("editable") != ("1" if editable else "0"):
        raise ValueError("编码是否允许手改与样本预期不一致")
    bindings = []
    for operation in ("save", "submit"):
        if any(p.get("className") == CODE_RULE_OP and p.get("enabled") is True
               for p in operations.get(operation, {}).get("plugins", [])):
            bindings.append(operation)
    if "save" not in bindings:
        raise ValueError("保存操作缺少启用的标准取号挂载，先核对实际生成时点和原生模板")
    return {"numbering": numbering, "intendedIssueAt": "save", "runtimeBindings": bindings, "editable": editable,
            "ruleId": rule["id"], "ruleNumber": rule["number"], "previewConfigured": rule.get("preview") == "1"}


def run_sample_review(args, load_batch, batch_plans, emit):
    if args.numbering == "manual" and args.editable:
        raise ValueError("--editable 仅适用于自动规则手改策略")
    rows, digest = load_batch(args.input, with_digest=True)
    check_sample_selection(rows, args.numbering)
    org = positive_id(args.org_id) if args.org_id is not None else None
    target = target_info(args.app, args.form)
    model = model_for(args.form, args.app)
    if model.auto != (args.numbering == "automatic"):
        raise ValueError("实体设计与样本选用的编号方式不一致")
    policy = configured_numbering(target, read_rules(target), model.operations, args.numbering, org, args.editable)
    plans = batch_plans(model, "new", rows)
    emit("record-sample-review", app=model.app, form=model.form, passed=True,
         input_sha256=digest, count=len(plans), **policy,
         fields=sorted({key for row in rows for key in row.get("fields", {})}),
         entries=sorted({key for row in rows for key in row.get("entries", {})}),
         runtimeSaveReadbackRequired=True, runtimePermissionsVerified=False)
    return 0
