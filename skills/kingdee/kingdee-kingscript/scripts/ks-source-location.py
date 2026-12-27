"""Locate a deployed KingScript frame in its TypeScript source without displaying code."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree


MAX_PACKAGE = 1024 * 1024
MAX_RECEIPT = 8 * 1024 * 1024
BASE64 = {digit: value for value, digit in enumerate(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")}
DIGEST_FIELDS = {"source_sha256": "context", "compiled_sha256": "compile", "map_sha256": "srcmap"}


def bounded_text(path, limit):
    if not path.is_file():
        raise ValueError("需提供本地普通文件")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("输入为空或超出读取上限")
    return data.decode("utf-8-sig")


def package_fields(path):
    if path.suffix.lower() != ".ks":
        raise ValueError("需提供厂商单脚本 .ks 部署包")
    xml = bounded_text(path, MAX_PACKAGE)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I):
        raise ValueError("部署包不能含文档类型或实体声明")
    root = ElementTree.fromstring(xml)
    scripts = root.find("Scripts")
    if (root.tag != "DeployScript" or scripts is None or len(scripts) != 1
            or scripts[0].tag != "KScript"):
        raise ValueError("部署包须包含一个原生 KScript")
    entry = scripts[0]
    fields = {"number": "number", "id": "id", "class_name": "classname", **DIGEST_FIELDS}
    for tag in fields.values():
        entries = entry.findall(tag)
        if len(entries) != 1 or len(entries[0]) or not (entries[0].text or "").strip():
            raise ValueError("部署包缺少唯一脚本标识、源码、编译结果或源映射")
    identity = {key: entry.findtext(fields[key]) for key in ("number", "id", "class_name")}
    digests = {key: sha256(entry.findtext(tag).encode()).hexdigest() for key, tag in DIGEST_FIELDS.items()}
    return identity, digests, entry.findtext("srcmap"), entry.findtext("context")


def verify_receipt(path, identity, digests, env=None, revision=None):
    matched = set()
    versions = set()
    for line in bounded_text(path, MAX_RECEIPT).splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if not isinstance(event, dict):
            continue
        step = event.get("step")
        if step != "script-show" and not (
                step == "script-import-readback" and event.get("passed") is True):
            continue
        script = event.get("script")
        if not isinstance(script, dict) or any(script.get(key) != value for key, value in identity.items()):
            continue
        if env is not None and event.get("env") != env:
            raise ValueError("发布回执与指定环境不符")
        if revision is not None and script.get("modified") != revision:
            raise ValueError("发布回执与指定版本不符")
        if any(x is not None and not isinstance(x, str) for x in (event.get("env"), script.get("modified"))):
            raise ValueError("发布环境或版本格式无效")
        matched.add((event.get("env"), script.get("modified")))
        published = tuple(script.get(key) for key in DIGEST_FIELDS)
        if any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value) for value in published):
            raise ValueError("已发布回执缺少完整文件摘要")
        versions.add(published)
    if versions != {tuple(digests.values())}:
        raise ValueError("本地部署包与唯一的目标发布回执不匹配")
    return next(iter(matched)) if len(matched) == 1 else (None, None)


def decode_segment(segment):
    deltas = []
    value = shift = 0
    for char in segment:
        digit = BASE64.get(char)
        if digit is None or shift > 35:
            raise ValueError("源映射含有无效 VLQ")
        value |= (digit & 31) << shift
        if digit & 32:
            shift += 5
        else:
            deltas.append(-(value >> 1) if value & 1 else value >> 1)
            value = shift = 0
    if shift or len(deltas) not in (1, 4, 5):
        raise ValueError("源映射段结构无效")
    return deltas


def locate(mappings, source, lines, column):
    mapped_lines = mappings.split(";")
    if any(not 1 <= line <= len(mapped_lines) for line in lines):
        raise ValueError("生成行超出源映射范围")
    source_line_count = len(source.splitlines())
    state = [0] * 5
    result = {}
    for number, encoded in enumerate(mapped_lines[:max(lines)], 1):
        state[0] = 0
        positions = []
        for segment in encoded.split(",") if encoded else ():
            deltas = decode_segment(segment)
            if deltas[0] < 0:
                raise ValueError("生成列顺序无效")
            for index, delta in enumerate(deltas):
                state[index] += delta
            if len(deltas) == 1:
                row = {"generatedColumn": state[0] + 1, "sourceLine": None, "sourceColumn": None}
            else:
                if state[1] != 0 or not 0 <= state[2] < source_line_count or state[3] < 0:
                    raise ValueError("源映射指向包外源码或无效位置")
                row = {"generatedColumn": state[0] + 1, "sourceLine": state[2] + 1, "sourceColumn": state[3] + 1}
            if number in lines:
                positions.append(row)
        if number not in lines:
            continue
        if column is not None:
            preceding = [row for row in positions if row["generatedColumn"] <= column]
            positions = preceding[-1:]
        positions = [row for row in positions if row["sourceLine"] is not None]
        if not positions:
            raise ValueError(f"生成行 {number} 的指定位置没有源码映射")
        result[number] = positions
    return [{"generatedLine": line, "positions": result[line]} for line in lines]


def main():
    parser = argparse.ArgumentParser(description="核验 KingScript 发布摘要并定位生成行在 TS 源码中的位置")
    parser.add_argument("package", type=Path, help="与实际部署版本对应的厂商 .ks")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source", type=Path, help="只对照本地 .ks 与送编译的 TS，不代表发布")
    parser.add_argument("--compile-log", type=Path, help="本次单脚本的原生编译日志，仅配合 --source")
    mode.add_argument("--published", type=Path, help="script show 或成功部署的 JSONL 回读")
    parser.add_argument("--env", choices=("dev", "prod"))
    parser.add_argument("--revision", help="指定发布回执 modified")
    parser.add_argument("--brief", action="store_true", help="只列发布版本和确定的源码行")
    parser.add_argument("--line", type=int, nargs="+", help="一个或多个从 1 开始的生成行")
    parser.add_argument("--column", type=int, help="一个从 1 开始的生成列，仅适用于单行")
    args = parser.parse_args()
    if args.source and (args.line or args.column is not None):
        parser.error("定位生成行请使用 --published")
    if args.source and (args.brief or args.env or args.revision is not None):
        parser.error("版本定位参数只适用于 --published")
    if args.revision is not None and not args.revision.strip():
        parser.error("发布版本不能为空")
    if args.published and (not args.line or args.compile_log):
        parser.error("发布定位需 --line，不能同时指定编译日志")
    if args.column is not None and (len(args.line) != 1 or args.column < 1):
        parser.error("--column 须为正整数，只可定位一行")
    try:
        if args.source and args.compile_log:
            log = bounded_text(args.compile_log, MAX_RECEIPT)
            if "BABEL_TRANSFORM_ERROR" in log:
                raise ValueError("原生转译报错 BABEL_TRANSFORM_ERROR，不能沿用旧包")
            if re.search(r"^(AssertionError:|Exception in thread )", log, flags=re.M):
                raise ValueError("构建日志存在未处理异常，先核实退出码和新产物")
            if "ScriptException:" in log:
                raise ValueError("原生编译日志含 ScriptException，先核实本次构建")
        identity, digests, mappings, source = package_fields(args.package)
        if args.source:
            if source != bounded_text(args.source, MAX_PACKAGE).replace("\r\n", "\n").replace("\r", "\n"):
                raise ValueError("部署包源码与送编译的 TS 不一致")
            result = {"sourceMatched": True, "digests": digests}
            if args.compile_log:
                names = set(re.findall(r"^Verified (.+[.]ks)\r?$", log, flags=re.M))
                if names and names != {identity["number"] + ".ks"}:
                    raise ValueError("原生编译日志与目标脚本不一致")
                result["verifiedMarkerMatched"] = bool(names)
            print(json.dumps(result))
            return 0
        env, revision = verify_receipt(args.published, identity, digests, args.env, args.revision)
        locations = locate(mappings, source, args.line, args.column)
    except (UnicodeError, json.JSONDecodeError, ElementTree.ParseError):
        print("部署包或回读文件格式无效", file=sys.stderr)
        return 1
    except OSError:
        print("无法读取部署包或回读文件", file=sys.stderr)
        return 1
    except ValueError as error:
        if args.brief:
            print(json.dumps(dict(status="unknown", evidence=str(args.published), reason=str(error)), ensure_ascii=False))
            return 1
        print(error, file=sys.stderr)
        return 1
    if args.brief:
        rows = []
        for location in locations:
            lines = {point["sourceLine"] for point in location["positions"]}
            rows.append(dict(generated=location["generatedLine"], source=next(iter(lines)) if len(lines) == 1 else None))
        print(json.dumps(dict(script=identity["number"], env=env, revision=revision,
                              evidence=str(args.published), locations=rows), ensure_ascii=False))
        return int(any(row["source"] is None for row in rows))
    print(json.dumps({"publishedMatched": True, "digests": digests, "locations": locations}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
