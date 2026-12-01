"""Register a Java JUnit case on the DEV unit-test form."""
import json
import re

from database import route_database, cursor
from runner import invoke
from templates import resolve_users


def add_junit_case_command(commands):
    parser = commands.add_parser("junit-register", help="在 DEV 注册 Java JUnit 用例并回读配置")
    parser.add_argument("code", help="DEVCLI- 开头的新用例编码")
    parser.add_argument("name")
    parser.add_argument("form", help="用例所属的业务对象标识")
    parser.add_argument("plugin", help="已部署的 Java 测试类全限定名")
    parser.add_argument("--owner-code", required=True, help="DEV 负责人编码")
    parser.add_argument("--parameters", default="", help="平台自定义参数")
    parser.add_argument("--release", action="store_true", help="勾选是否发布")
    parser.add_argument("--timeout", type=int, default=60)
    parser.set_defaults(verify_timeout=0, handler=register_case)
    publish = commands.add_parser("junit-publish", help="发布已保存的 DEV Java JUnit 用例")
    publish.add_argument("code")
    publish.add_argument("--timeout", type=int, default=60)
    publish.set_defaults(verify_timeout=0, handler=publish_case)


def read_case(code):
    with cursor(route_database("sys")) as query:
        query.execute("""
            SELECT t.fid::text AS id, t.fobject, t.ftestplugin, t.fframechose, t.freleasetype, t.fparam,
                   t.fresponsers, l.fname
            FROM public.t_bas_unittestdetail t
            LEFT JOIN public.t_bas_unittestdetail_l l ON l.fid = t.fid AND l.flocaleid = 'zh_CN'
            WHERE t.fnumber = %s LIMIT 2
        """, (code,))
        return [dict(row) for row in query.fetchall()]


def register_case(args):
    if not re.fullmatch(r"DEVCLI-[\w-]{2,40}", args.code, re.ASCII):
        raise ValueError("仅支持本次验收命名空间下的新用例编码")
    if not re.fullmatch(r"[A-Za-z0-9_]+", args.form):
        raise ValueError("业务对象标识无效")
    if not re.fullmatch(r"(?:[A-Za-z_$][\w$]*\.)+[A-Za-z_$][\w$]*", args.plugin, re.ASCII):
        raise ValueError("Java 测试类全限定名无效")
    if read_case(args.code):
        raise ValueError("用例编码已经存在，请核对已有用例")
    owner, = resolve_users([args.owner_code])
    invoke("junit-register", args.timeout, context={"code": args.code, "name": args.name,
           "object": args.form, "plugin": args.plugin, "params": args.parameters, "owner": owner})
    rows = read_case(args.code)
    expected = {"fobject": args.form, "fframechose": "0",
                "freleasetype": "0", "fparam": args.parameters, "fname": args.name}
    actual = rows[0] if len(rows) == 1 else {}
    if "fparam" in actual and not (actual["fparam"] or "").strip():
        actual["fparam"] = ""
    plugins = json.loads(actual.get("ftestplugin") or "{}")
    enabled = [plugin["ClassName"] for plugin in plugins.get("value", []) if plugin.get("Enabled")]
    passed = enabled == [args.plugin] and bool((actual.get("fresponsers") or "").strip()) and all(
        str(actual[key] if actual[key] is not None else "") == value for key, value in expected.items())
    print(json.dumps({"step": "junit-registration-readback", "code": args.code, "passed": passed}, ensure_ascii=False))
    if passed and args.release:
        return publish_case(args)
    return 0 if passed else 1


def publish_case(args):
    rows = read_case(args.code)
    if not re.fullmatch(r"DEVCLI-[\w-]{2,40}", args.code, re.ASCII) or len(rows) != 1 or rows[0]["fframechose"] != "0":
        raise ValueError("没有找到可发布的唯一 DEV Java JUnit 测试用例")
    case = rows[0]
    if case["freleasetype"] != "1":
        invoke("junit-publish", args.timeout, context={"code": args.code, "id": case["id"]})
    after = read_case(args.code)
    passed = len(after) == 1 and after[0]["id"] == case["id"] and after[0]["freleasetype"] == "1"
    print(json.dumps({"step": "junit-publish-readback", "code": args.code, "passed": passed}, ensure_ascii=False))
    return 0 if passed else 1
