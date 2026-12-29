#!/usr/bin/env python3
"""Check local Markdown links, command entry points and literal CLI option declarations."""

import argparse
import ast
import json
import os
import re
import shlex
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote


DEFAULT_ROOT = Path(__file__).resolve().parents[3]
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
SHELL = {"", "bash", "sh", "shell", "zsh", "console", "powershell", "pwsh", "cmd", "bat"}
LINK = re.compile(r'\]\(\s*(?:<([^>]+)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+["\'][^)]*["\'])?\s*\)')
CODE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
RUNNER = re.compile(r"^(?:python(?:3(?:\.\d+)?)?|py|node|bash|sh|<python>)$")
SCRIPT = re.compile(r"\.(?:py|[cm]?js|sh|ps1)$", re.I)
OPTION = re.compile(r"-[A-Za-z]|--[A-Za-z][\w-]*")
LOCAL_RESOURCE = re.compile(r"(?:scripts|references|assets|templates)/[\w./-]+\.(?:md|[cm]?js|py|sh|html|template|svg|png|json|yaml)$")
COMMAND_END = {"--", "|", "&&", "||", ";", ">", ">>", "<", "2>", "2>&1"}
SHELL_PARTS = re.compile(r'''"(?:\\.|[^"\\])*"|'[^']*'|\\.|(?P<join>&&|\|\||[;|])|(?P<comment>(?<!\S)\#.*$)''')
DIAGNOSTICS = {"unknown_option", "unknown_command", "missing_script", "missing_value", "unsupported_assignment"}


def shell_segments(command):
    start = 0
    for match in SHELL_PARTS.finditer(command):
        if match.lastgroup == "comment":
            break
        if match.lastgroup == "join":
            yield command[start:match.start()].strip()
            start = match.end()
    yield command[start:].strip()


def examples(lines):
    """Yield links only in prose, and commands in shell fences or inline code."""
    fence, language = "", ""
    pending, first = "", 0
    for number, line in enumerate(lines, 1):
        marker = FENCE.match(line)
        if marker and not fence:
            fence, info = marker.groups()
            language = info.split()[0].lower() if info.strip() else ""
            yield "fence", number, ""
            continue
        if marker and marker[1].startswith(fence) and not marker[2].strip():
            fence, pending = "", ""
            continue
        if not fence:
            for match in LINK.finditer(CODE.sub("", line)):
                yield "link", number, match[1] or match[2]
            for match in CODE.finditer(line):
                # Each code span has its own cwd, including chained commands.
                yield "fence", number, ""
                for segment in shell_segments(match[1]):
                    yield "inline", number, segment
        elif language in SHELL:
            if not pending:
                first = number
            command = pending + line.strip()
            if command.endswith(("\\", "`")):
                pending = command[:-1] + " "
                continue
            pending = ""
            for segment in shell_segments(command):
                yield "command", first, segment


def script_path(token, doc, skill, source, cwd=None):
    """Only read files addressed by a local entry point. Data paths are arguments."""
    token = token.replace("\\", "/")
    prefix, _, rest = token.partition("/")
    roots = {"<active-root>": source.parent, "<skills-root>": source, "$AI_SKILLS_HOME": source,
             "<skill-root>": skill, "<SKILL_ROOT>": skill, f"<{skill.name}-root>": skill,
             "$SKILL_ROOT": skill, "${SKILL_ROOT}": skill}
    if skill.name == "kingdee-metadata-analyzer":
        roots["$METADATA_SKILL_ROOT"] = skill
    roots["$" + skill.name.upper().replace("-", "_") + "_SKILL_ROOT"] = skill
    if prefix in roots:
        return None if re.search(r"[<>${}*?]", rest) else roots[prefix] / rest
    if re.search(r"[<>${}*?~]", token) or Path(token).is_absolute() or re.match(r"^\w:", token):
        return None
    if cwd is not None:
        return cwd / token
    if "/" in token:
        return skill / token
    beside = doc.parent / token
    return beside if beside.is_file() else skill / token


@dataclass
class Contract:
    flags: dict
    commands: dict = None


def local_subparser_calls(tree, group, calls):
    # Names passed to an unrelated function in another scope do not forward a parser.
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}

    def scope(node):
        while not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            node = parents[node]
        return node

    block = scope(group)
    return block, [call for call in calls if scope(call) is block]


def shared_argument_owners(block, declarations):
    """Expand direct add_argument calls only for literal collections of known local parsers."""
    result = {}
    parsers = set()
    for stmt in block.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    parsers.discard(target.id)
            if stmt.value in declarations:
                parsers.add(declarations[stmt.value])
        if (not isinstance(stmt, ast.For) or not isinstance(stmt.target, ast.Name)
                or not isinstance(stmt.iter, (ast.List, ast.Tuple)) or not stmt.iter.elts
                or not all(isinstance(name, ast.Name) and name.id in parsers for name in stmt.iter.elts)):
            continue
        # A reassignment, branch or nested loop can change the receiver or the applicable commands.
        if all(isinstance(line, ast.Expr) and isinstance(line.value, ast.Call)
               and isinstance(line.value.func, ast.Attribute) and line.value.func.attr == "add_argument"
               and isinstance(line.value.func.value, ast.Name) and line.value.func.value.id == stmt.target.id
               for line in stmt.body):
            owners = tuple(name.id for name in stmt.iter.elts)
            for line in stmt.body:
                result[line.value] = owners
    return result


def argparse_contract(tree):
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    def named(call, name):
        return getattr(call.func, "attr", getattr(call.func, "id", None)) == name

    groups = [call for call in calls if named(call, "add_subparsers")]
    if len(groups) == 1:
        block, calls = local_subparser_calls(tree, groups[0], calls)
    constructors = [call for call in calls if named(call, "ArgumentParser")]
    if not constructors or any(named(call, "parse_known_args") for call in calls):
        return None
    if any(kw.arg in {"parents", "prefix_chars"} for call in constructors for kw in call.keywords):
        return None
    assignments = {stmt.value: stmt.targets[0].id for stmt in ast.walk(tree) if isinstance(stmt, ast.Assign)
                   and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)}
    shared = {}
    if groups:
        if len(groups) != 1 or groups[0] not in assignments:
            return None
        declarations = {call: assignments[call] for call in calls if named(call, "add_parser") and call in assignments}
        shared = shared_argument_owners(block, declarations)
    # Options contributed by a group/helper are verifiable as a flat set for
    # an ordinary parser. For subcommands, don't assign such flags to a sibling.
    by_owner = {}
    for call in (c for c in calls if named(c, "add_argument")):
        if not isinstance(call.func, ast.Attribute):
            return None
        owner = getattr(call.func.value, "id", None)
        flags = {}
        keywords = {kw.arg: kw.value for kw in call.keywords}
        action = keywords.get("action")
        if isinstance(action, ast.Attribute):
            action_name = action.attr
        elif isinstance(action, ast.Name):
            action_name = action.id
        else:
            action_name = getattr(action, "value", None)
        # Unknown or variable arity must not be mistaken for a zero-value switch.
        if action_name in {"store_true", "store_false", "store_const", "append_const", "count", "help",
                           "version", "BooleanOptionalAction"}:
            consumes_value = False
        elif "nargs" not in keywords and (action is None or action_name in {"store", "append", "extend"}):
            consumes_value = True
        else:
            consumes_value = None
        for arg in call.args:
            if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
                return None
            if arg.value.startswith("-"):
                flags[arg.value] = consumes_value
                if action_name == "BooleanOptionalAction" and arg.value.startswith("--"):
                    flags["--no-" + arg.value[2:]] = False
        for receiver in shared.get(call, (owner,)):
            by_owner.setdefault(receiver, {}).update(flags)

    def help_flags(call):
        return {} if any(kw.arg == "add_help" and getattr(kw.value, "value", None) is False
                         for kw in call.keywords) else {"--help": False, "-h": False}

    if not groups:
        if len(constructors) != 1 or not by_owner:
            return None
        flags = help_flags(constructors[0])
        for options in by_owner.values():
            flags.update(options)
        return Contract(flags)

    group = assignments[groups[0]]
    passed = {arg.id for call in calls for arg in call.args if isinstance(arg, ast.Name)}
    if group in passed:  # Another function can register further subcommands.
        return None
    indirect = passed | {getattr(call.func.value, "id", None) for call in calls
                         if isinstance(call.func, ast.Attribute) and call.func.attr in {"add_mutually_exclusive_group", "add_argument_group"}}
    root = getattr(getattr(groups[0].func, "value", None), "id", None)
    constructor = next((call for call in constructors if assignments.get(call) == root), None)
    if constructor is None or root in indirect:
        return None
    commands = {}
    for call in (c for c in calls if named(c, "add_parser")):
        if (getattr(getattr(call.func, "value", None), "id", None) != group
                or not call.args or not isinstance(call.args[0], ast.Constant)):
            return None
        name, owner = call.args[0].value, assignments.get(call)
        options = {**help_flags(call), **by_owner.get(owner, {})}
        parents = next((kw.value for kw in call.keywords if kw.arg == "parents"), None)
        if parents:
            if not isinstance(parents, (ast.Tuple, ast.List)):
                return None
            for parent in parents.elts:
                if not isinstance(parent, ast.Name) or parent.id not in by_owner or parent.id in indirect:
                    return None
                options.update(by_owner[parent.id])
        commands[name] = None if owner is not None and owner in indirect else options
        aliases = next((kw.value for kw in call.keywords if kw.arg == "aliases"), None)
        if aliases:
            if not isinstance(aliases, (ast.Tuple, ast.List)) or not all(isinstance(a, ast.Constant) for a in aliases.elts):
                return None
            for alias in aliases.elts:
                commands[alias.value] = commands[name]
    return Contract({**help_flags(constructor), **by_owner.get(root, {})}, commands) if commands else None


@lru_cache(maxsize=None)
def declared_options(script):
    """A partial/forwarding parser is left to its own contract tests."""
    if script.suffix not in {".py", ".mjs", ".js", ".cjs"}:
        return None
    source = script.read_text(encoding="utf-8")
    if script.suffix == ".py":
        return argparse_contract(ast.parse(source, filename=str(script)))

    # Only take flag literals from the parser's dispatch. Usage strings and
    # arguments forwarded to other executables are not declarations.
    body = re.search(r"^function parseArgs\(argv\) \{(.*?)^\}", source, re.M | re.S)
    if not body or not re.search(r"(?:unknown|unexpected) argument", body[1], re.I):
        return None
    dispatch = re.sub(r"/\*[\s\S]*?\*/|//[^\n]*", "", body[1])
    labels = list(re.finditer(r"""(?:case\s+|token\s*===\s*)["'](-[\w-]+)["']""", dispatch))
    flags = {}
    for index, label in enumerate(labels):
        end = labels[index + 1].start() if index + 1 < len(labels) else len(dispatch)
        branch = dispatch[label.end():end]
        flags[label[1]] = bool(re.search(r"argv\[\+\+index\]|(?:requireValue|optionValue)\(argv,\s*\+\+index", branch))
    return Contract(flags) if flags else None


def command_parts(line):
    line = re.sub(r"^\$\s+", "", line.strip())
    if not line or line.startswith("#"):
        return None
    # Preserve PowerShell's path separators before POSIX quote removal.
    line = re.sub(r"""(?<!\S)(?:\.{1,2}\\|scripts\\)[^\s"']+""", lambda m: m[0].replace("\\", "/"), line)
    head = line.split(None, 1)[0].strip('"\'')
    if not RUNNER.fullmatch(head) and not head.startswith(("scripts/", "./", "<skill-root>/", "<active-root>/")):
        return None
    words = shlex.split(line, comments=True)
    if words and RUNNER.fullmatch(words[0]):
        runner, *words = words
        if runner == "node" and words and words[0] in {"--test", "--check", "-c"}:
            # Node, not the target module, parses these options. Check all explicit test paths.
            paths = []
            for token in words[1:]:
                if token in COMMAND_END or token.startswith("-") or not SCRIPT.search(token):
                    break
                paths.append(token)
                if words[0] != "--test":
                    break
            return (paths, None) if paths else None
        if runner == "py" and words and re.fullmatch(r"-3(?:\.\d+)?", words[0]):
            words = words[1:]
        if runner.startswith("python") or runner in {"py", "<python>"}:
            while words and re.fullmatch(r"-[BEIsSuO]+", words[0]):
                words = words[1:]
    if not words or not SCRIPT.search(words[0]):
        return None
    return [words[0]], words[1:]


def argument_errors(args, flags, script):
    for index, arg in enumerate(args):
        if arg in COMMAND_END:
            break
        flag, equals, _ = arg.partition("=")
        if not OPTION.fullmatch(flag):
            continue
        if flag not in flags:
            yield "unknown_option", flag
        elif equals and (script.suffix != ".py" or flags[flag] is False):
            yield "unsupported_assignment", flag
        elif flags[flag]:
            following = args[index + 1] if index + 1 < len(args) else None
            if not equals and (
                following is None or (not following and script.suffix != ".py")
                or following in COMMAND_END or OPTION.fullmatch(following.split("=", 1)[0])
            ):
                yield "missing_value", flag


def check_arguments(args, contract, script, counts):
    if contract.commands is None:
        counts["option_checks"] += 1
        return list(argument_errors(args, contract.flags, script))
    counts["subcommand_checks"] += 1
    index = 0
    while index < len(args) and args[index].startswith("-") and args[index] != "--":
        flag, equals, _ = args[index].partition("=")
        index += 2 if contract.flags.get(flag) and not equals else 1
    problems = list(argument_errors(args[:index], contract.flags, script))
    if index >= len(args) or args[index] in COMMAND_END:
        return problems
    command = args[index]
    if command not in contract.commands:
        if re.fullmatch(r"[a-zA-Z][\w-]*", command):
            problems.append(("unknown_command", command))
        return problems
    child = contract.commands[command]
    if child is not None:
        counts["option_checks"] += 1
        problems.extend(argument_errors(args[index + 1:], child, script))
    return problems


def check_document(doc, skill, source, counts, errors, standalone_scripts=False):
    # Embedded guides use paths relative to their component, inside the installed Skill.
    installed = skill.resolve()
    parts = doc.relative_to(skill).parts
    if len(parts) >= 3 and parts[0] == "runtime":
        component = skill / parts[0] / parts[1]
        if (component / "guide.md").is_file() and component.resolve().is_relative_to(installed):
            skill = component

    def issue(line, code, target):
        errors.append({"file": doc.relative_to(source).as_posix(), "line": line, "code": code, "target": target})

    def check_script_location(line, target, path):
        if not standalone_scripts or not SCRIPT.search(target):
            return
        resolved = path.resolve()
        # Explicit checkout commands are not single-skill entry points. A sibling skill still is external.
        if (target.replace("\\", "/").startswith("<active-root>/")
                and resolved.is_relative_to(source.parent) and not resolved.is_relative_to(source)):
            return
        if not resolved.is_relative_to(installed):
            issue(line, "external_script", target)

    lines = doc.read_text(encoding="utf-8").splitlines()
    cwd, dynamic_cwd = None, False
    for kind, line, value in examples(lines):
        if kind == "fence":
            cwd, dynamic_cwd = None, False
            continue
        change_dir = re.fullmatch(r"(?:cd|Set-Location)(?:\s+-LiteralPath)?\s+(.+)", value, re.I) if kind != "link" else None
        if change_dir:
            target = change_dir[1].strip().strip("\"'")
            cwd = script_path(target, doc, skill, source, cwd or skill)
            dynamic_cwd = cwd is None
            continue
        repo_context = kind == "inline" and bool(re.search(
            r"从源仓库运行|repository containing|<active-root>.*(?:包含|contains)", lines[line - 1]))
        if kind == "link":
            target = unquote(re.split(r"[#?]", value, maxsplit=1)[0])
            if not target or re.match(r"^(?:[\w+.-]+:|/)", target):
                continue
            if re.search(r"[<>${}*]", target):
                counts["templates"] += 1
                continue
            counts["links"] += 1
            if not (doc.parent / target).exists():
                issue(line, "missing_link", target)
            else:
                check_script_location(line, target, doc.parent / target)
            continue
        if kind == "inline" and LOCAL_RESOURCE.fullmatch(value):
            counts["resource_paths"] += 1
            base = source.parent if repo_context else skill
            if not (base / value).is_file() and not (doc.parent / value).is_file():
                issue(line, "missing_resource", value)
            elif not repo_context:
                check_script_location(line, value, base / value if (base / value).is_file() else doc.parent / value)
            continue
        if standalone_scripts and kind == "inline" and re.fullmatch(r"(?:\.\.[/\\])+[\w./\\-]+", value):
            check_script_location(line, value, skill / value.replace("\\", "/"))
            continue
        try:
            parts = command_parts(value)
        except ValueError:
            issue(line, "invalid_quoting", "command")
            continue
        if not parts:
            continue
        tokens, args = parts
        comment = next((m[0] for m in SHELL_PARTS.finditer(value) if m.lastgroup == "comment"), "")
        expected = None
        if re.match(r"#\s*expect:", comment):
            label = comment.split(":", 1)[1].split()
            if len(label) == 2 and label[0] in DIAGNOSTICS:
                expected = tuple(label)
            else:
                issue(line, "invalid_expectation", "expect a diagnostic code and its target")
        base = source.parent if repo_context else cwd
        scripts = []
        for token in tokens:
            script = script_path(token, doc, skill, source, base)
            if script is None or (dynamic_cwd and not token.startswith(("<", "$"))):
                counts["templates"] += 1
            else:
                if not repo_context or script.resolve().is_relative_to(source):
                    check_script_location(line, token, script)
                scripts.append((token, script))
        if not scripts:
            if expected:
                issue(line, "unverifiable_expectation", expected[1])
            continue
        counts["commands"] += 1
        problems = [("missing_script", token) for token, script in scripts if not script.is_file()]
        token, script = scripts[0]
        if args is None:
            counts["path_only"] += 1
        elif not problems and script.resolve().is_relative_to(source.parent.resolve()):
            try:
                contract = declared_options(script.resolve())
            except (OSError, UnicodeError, SyntaxError):
                issue(line, "unreadable_source", token)
                continue
            if contract is None:
                counts["path_only"] += 1
            else:
                problems.extend(check_arguments(args, contract, script, counts))
        if expected:
            if expected in problems:
                problems.remove(expected)
                counts["expected_failures"] += 1
            else:
                issue(line, "expected_failure_missing", expected[1])
        for code, target in problems:
            issue(line, code, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(os.getenv("AI_SKILLS_HOME") or DEFAULT_ROOT))
    parser.add_argument("--skill", action="append", help="Check only this skill name (repeatable)")
    parser.add_argument("--standalone-scripts", action="store_true",
                        help="Flag literal script links and commands that resolve outside the selected skill")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    source = args.source_root.resolve()
    counts, errors = Counter(), []
    found = set()
    for entry in sorted(source.glob("*/*/SKILL.md")):
        skill = entry.parent
        if skill.parent.name == "incoming" or any(part.startswith(".") for part in entry.relative_to(source).parts):
            continue
        if args.skill and skill.name not in args.skill:
            continue
        found.add(skill.name)
        counts["skills"] += 1
        for directory, dirs, files in os.walk(skill, onerror=lambda error: errors.append(
                {"file": os.path.relpath(error.filename, source), "line": 1, "code": "unreadable_directory", "target": ""})):
            dirs[:] = sorted(name for name in dirs if not name.startswith(".") and name not in {"node_modules", "__pycache__"})
            for name in sorted(files):
                if not name.lower().endswith(".md"):
                    continue
                doc = Path(directory, name)
                counts["markdown"] += 1
                try:
                    check_document(doc, skill, source, counts, errors, args.standalone_scripts)
                except (OSError, UnicodeError, SyntaxError) as exc:
                    errors.append({"file": doc.relative_to(source).as_posix(), "line": 1,
                                   "code": "unreadable_source", "target": type(exc).__name__})
    for missing in sorted(set(args.skill or []) - found):
        errors.append({"file": ".", "line": 1, "code": "unknown_skill", "target": missing})
    if not found and not errors:
        errors.append({"file": ".", "line": 1, "code": "no_skills_found", "target": ""})
    report = {"ok": not errors, "summary": counts, "errors": errors}
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        for error in errors:
            print("{file}:{line}  {code}  {target}".format(**error))
        print(" ".join(f"{key}={value}" for key, value in counts.items()), f"errors={len(errors)}")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
