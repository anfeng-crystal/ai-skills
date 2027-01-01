#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按工程编译，按本轮文件清单检查源码与弃用，可对比改前诊断。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Dict, Optional

SCRIPT_DIR = Path(__file__).resolve().parent

# 全局 verbose 标志，通过 --verbose 开启
VERBOSE = False


def _verbose(msg: str):
    """在 --verbose 模式下输出诊断信息到 stderr。"""
    if VERBOSE:
        print(f"  [verbose] {msg}", file=sys.stderr)


def _status(msg: str = "", *, json_mode: bool = False, flush: bool = False):
    """JSON 模式下把人类可读状态写到 stderr，保持 stdout 仅含 JSON。"""
    print(msg, file=sys.stderr if json_mode else sys.stdout, flush=flush)


def _print_json_failure(stage: str, exit_code: int, message: str):
    """在子检查未生成报告时输出一个可独立解析的失败 JSON。"""
    report = {
        "summary": {
            "total_files": 0,
            "total_issues": 0,
            "errors": 1,
            "warnings": 0,
            "infos": 0,
            "passed": False,
        },
        "issues": [],
        "post_check": {
            "stage": stage,
            "exit_code": exit_code,
            "message": message,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


# ══════════════════════════════════════════════
#  Gradle 项目检测
# ══════════════════════════════════════════════

def find_gradle_root(target: str) -> Optional[Path]:
    """从目标路径向上查找 Gradle 项目根目录。

    判定条件：目录中同时存在 build.gradle(.kts) 和 settings.gradle(.kts)。
    """
    p = Path(target).resolve()
    if p.is_file():
        p = p.parent
    while p != p.parent:
        has_build = (p / "build.gradle").exists() or (p / "build.gradle.kts").exists()
        has_settings = (p / "settings.gradle").exists() or (p / "settings.gradle.kts").exists()
        if has_build and has_settings:
            return p
        p = p.parent
    return None


def parse_modules(gradle_root: Path) -> Dict[str, Path]:
    """解析 settings.gradle 获取 模块名 → 目录 映射。

    支持标准格式：
        include 'moduleName'
        include ':moduleName'
        include(
            ':moduleName',
        )
        project(':moduleName').projectDir = file('relative/path')
    """
    modules: Dict[str, Path] = {}
    for name in ("settings.gradle", "settings.gradle.kts"):
        settings = gradle_root / name
        if settings.exists():
            break
    else:
        return modules

    text = settings.read_text(encoding="utf-8")

    def normalize_module_name(name: str) -> str:
        return name.strip().lstrip(":")

    # 收集所有 include 声明，兼容单行和 include(...) 多行格式
    include_chunks = [m.group(1) for m in re.finditer(r"include\s*\((.*?)\)", text, re.DOTALL)]
    include_chunks.extend(m.group(1) for m in re.finditer(r"include\s+([^\n]+)", text))
    includes = [
        normalize_module_name(name)
        for chunk in include_chunks
        for name in re.findall(r"['\"]([^'\"]+)['\"]", chunk)
    ]

    # 收集 projectDir 映射
    project_dirs: Dict[str, str] = {
        normalize_module_name(name): path
        for name, path in re.findall(
            r"""project\(\s*['"](:?[^'"]+)['"]\s*\)\.projectDir\s*=\s*(?:new\s+File|file)\(\s*['"]([^'"]+)['"]\s*\)""",
            text,
        )
    }

    for mod_name in dict.fromkeys([*includes, *project_dirs]):
        if mod_name in project_dirs:
            modules[mod_name] = (gradle_root / project_dirs[mod_name]).resolve()
        else:
            modules[mod_name] = (gradle_root / mod_name.replace(":", "/")).resolve()

    return modules


def find_module(gradle_root: Path, target: str,
                modules: Dict[str, Path]) -> Optional[str]:
    """确定目标文件/目录属于哪个 Gradle 子模块。"""
    target_path = Path(target).resolve()
    # 优先匹配最长路径（最具体的模块）
    best_match: Optional[str] = None
    best_len = 0
    for name, mod_dir in modules.items():
        try:
            target_path.relative_to(mod_dir)
            if len(str(mod_dir)) > best_len:
                best_len = len(str(mod_dir))
                best_match = name
        except ValueError:
            continue
    return best_match


# ══════════════════════════════════════════════
#  Gradle 启动环境
# ══════════════════════════════════════════════

def _read_properties(filepath: Path) -> Dict[str, str]:
    """读取 .properties 文件为 key→value 字典（支持 systemProp. 前缀）。"""
    props: Dict[str, str] = {}
    if not filepath.exists():
        return props
    for line in filepath.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        props[k.strip()] = v.strip()
    return props


def _parse_jdk_major(version_str: str) -> Optional[int]:
    """将 JDK 版本字符串解析为主版本号。

    支持格式: "1.8" → 8, "17" → 17, "11.0.2" → 11, "21" → 21
    """
    if not version_str:
        return None
    version_str = version_str.strip()
    if version_str.startswith("1."):
        try:
            return int(version_str.split(".")[1])
        except (IndexError, ValueError):
            return None
    try:
        return int(version_str.split(".")[0])
    except ValueError:
        return None


def _get_java_home_version(java_home: str) -> Optional[int]:
    """读取 JAVA_HOME 指向的 JDK 主版本号。

    优先读取 $JAVA_HOME/release 文件中的 JAVA_VERSION，
    回退到执行 java -version 解析输出。
    """
    # 方式 1: release 文件（无需启动进程，最快）
    release_file = Path(java_home) / "release"
    if release_file.exists():
        try:
            text = release_file.read_text(encoding="utf-8")
            m = re.search(r'JAVA_VERSION="([^"]+)"', text)
            if m:
                return _parse_jdk_major(m.group(1))
        except Exception as e:
            _verbose(f"读取 release 文件失败: {e}")

    # 方式 2: java -version
    java_bin = os.path.join(java_home, "bin", "java.exe" if sys.platform == "win32" else "java")
    if os.path.isfile(java_bin):
        try:
            r = subprocess.run(
                [java_bin, "-version"],
                capture_output=True, text=True, timeout=10,
            )
            # java -version 输出到 stderr
            output = r.stderr or r.stdout or ""
            m = re.search(r'version "([^"]+)"', output)
            if m:
                return _parse_jdk_major(m.group(1))
        except Exception as e:
            _verbose(f"执行 java -version 失败: {e}")

    return None


def gradle_launcher(gradle_root: Path):
    """只确认启动环境。Gradle 自行解析守护进程、编译工具链和目标版本。"""
    home = os.environ.get("JAVA_HOME", "").strip()
    if not home:
        home = _read_properties(gradle_root / "gradle.properties").get("org.gradle.java.home", "")
    if home:
        if not Path(home).is_dir() or _get_java_home_version(home) is None:
            return None
        return home
    # wrapper 也支持从 PATH 启动。保留 mise 等版本管理器的选择，不从 shim 目录反推 JDK。
    java = shutil.which("java")
    if java and not (sys.platform == "darwin" and java == "/usr/bin/java"):
        return ""
    return None


# ══════════════════════════════════════════════
#  Gradle 编译
# ══════════════════════════════════════════════

DEPRECATION = re.compile(
    r"^(.+?\.java):\d+:(?:\d+:)?[^\n\[]*\[(?:deprecation|removal)\][^\n]*"
    r"(?:\n[^\n]*\n[ \t]*\^[ \t]*(?=\n|$))?", re.MULTILINE
)


def split_diagnostics(output, root, targets):
    """保留其他诊断和失败信息。只合并 javac 弃用警告及可确认的源码、指针行。"""
    deprecated = []
    outside = 0

    def collect(match):
        nonlocal outside
        path = (root / match[1].strip()).resolve()
        if path in targets:
            deprecated.append(match[0].partition("\n")[0].strip())
        else:
            outside += 1
        return ""

    remaining = DEPRECATION.sub(collect, output)
    return remaining, deprecated, outside


def run_gradle(gradle_root: Path, module: Optional[str], java_home: str,
               json_mode: bool = False, require_task: bool = False,
               targets=(), evidence=None) -> int:
    """执行 Gradle 编译，返回退出码。"""
    # 定位 gradlew
    wrapper_name = "gradlew.bat" if sys.platform == "win32" else "gradlew"
    gradlew = gradle_root / wrapper_name
    if not gradlew.exists():
        print("⚠️  gradlew 不存在，尝试使用系统 gradle", file=sys.stderr)
        cmd_prefix = ["gradle"]
    elif sys.platform != "win32" and not os.access(gradlew, os.X_OK):
        print("⚠️  gradlew 不可执行，使用 sh 调用且不修改文件权限", file=sys.stderr)
        cmd_prefix = ["sh", str(gradlew)]
    else:
        cmd_prefix = [str(gradlew)]

    task = f":{module}:compileJava" if module else (":compileJava" if targets else "compileJava")
    cmd = cmd_prefix + [task, "--console=plain"]

    if targets:
        require_task = True
        cmd = cmd_prefix + [task.removesuffix("compileJava") + "cosmicCheckJava", "--console=plain",
                            "--init-script", str(SCRIPT_DIR / "check-deprecation.gradle"),
                            "-Dcosmic.check.task=" + task]

    env = os.environ.copy()
    if java_home:
        env["JAVA_HOME"] = java_home

    _verbose(f"Gradle 根目录: {gradle_root}，JAVA_HOME={java_home}，命令: {cmd}")
    try:
        if require_task:
            # 编译成功也可能跳过目标源集。弃用检查还须确认本次确实编译了指定文件。
            name = ":" + task.lstrip(":")
            pattern = re.compile(r"^> Task " + re.escape(name) +
                                 r"(?: (UP-TO-DATE|FROM-CACHE|SKIPPED|NO-SOURCE))?$", re.MULTILINE)
            with TemporaryDirectory(prefix="cosmic-java-") as work:
                if targets:
                    (Path(work) / "sources").write_text("\n".join(map(str, targets)), encoding="utf-8")
                    cmd.append("-Dcosmic.check.dir=" + work)
                result = subprocess.run(cmd, cwd=str(gradle_root), env=env, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, errors="replace")
            result_code = result.returncode
            output = result.stdout
            match = pattern.search(output)
            if targets:
                diagnostic = name.removesuffix("compileJava") + "cosmicCheckJava"
                marker = f"COSMIC_DEPRECATION {diagnostic} {len(targets)}"
                remaining, _, outside = split_diagnostics(output, gradle_root, targets)
                # 主任务可能用高版 javac 编译低目标。以附加任务的实际目标 API 诊断为准。
                _, deprecated, unlocated = split_diagnostics(output.partition(marker)[2], gradle_root, targets)
                if not VERBOSE and not result_code:
                    output = "\n".join(line for line in remaining.splitlines() if line.strip())
                if outside:
                    _status(f"范围外弃用或待移除警告 {outside} 条，--verbose 可查明细。", json_mode=json_mode)
            _status(output.rstrip(), json_mode=json_mode, flush=True)
            if result_code == 0 and targets:
                lines = output.splitlines()
                if (not match or match[1] in {"SKIPPED", "NO-SOURCE"} or marker not in lines
                        or f"> Task {diagnostic}" not in lines):
                    _require_gradle_failure("deprecation", "未确认目标源码执行了弃用检查。", json_mode)
                if unlocated:
                    _require_gradle_failure("deprecation", "附加任务出现无法归属指定文件的诊断，请核对明细。", json_mode)
                if evidence is not None:
                    compiler = next((line for line in lines if line.startswith("Gradle JVM=")), None)
                    if not compiler:
                        _require_gradle_failure("baseline", "未确认编译版本，无法比对基线。", json_mode)
                    evidence.update(root=gradle_root, compiler=compiler, warnings=deprecated)
                elif deprecated:
                    _require_gradle_failure("deprecation", "目标源码存在弃用或待移除 API：\n" + "\n".join(deprecated), json_mode)
                else:
                    _status("目标源码弃用检查通过。", json_mode=json_mode)
            if result_code == 0 and (not match or match[1] in {"SKIPPED", "NO-SOURCE"}):
                _require_gradle_failure("gradle_task", "未见目标编译任务执行或可复用的编译结果。", json_mode)
        else:
            result_code = subprocess.run(cmd, cwd=str(gradle_root), env=env,
                                         stdout=sys.stderr if json_mode else None).returncode
    except OSError:
        _require_gradle_failure("gradle_launch", "无法启动 Gradle，请检查工程启动器及执行环境。", json_mode)

    if result_code:
        _status(f"Gradle 编译失败 (exit code {result_code})", json_mode=json_mode)
    return result_code


# ══════════════════════════════════════════════
#  Post-Lint
# ══════════════════════════════════════════════

def collect_lint(args):
    return subprocess.run([sys.executable, str(SCRIPT_DIR / "cosmic-post-lint.py"), *args],
                          capture_output=True, text=True)


def run_post_lint(args: list, jdk_hint: Optional[str] = None,
                  json_mode: bool = False, result=None) -> int:
    """在确认编译结果后输出静态报告，避免将部分结果误报为通过。"""
    if result is None:
        _status("使用 post-lint 静态检查", json_mode=json_mode, flush=True)
        result = collect_lint(args)
    if result.stderr:
        print(result.stderr, file=sys.stderr, end="")
    if json_mode:
        try:
            json.loads(result.stdout)
        except (json.JSONDecodeError, TypeError):
            if result.stdout:
                print(result.stdout, file=sys.stderr, end="")
            _print_json_failure(
                "post-lint",
                result.returncode or 1,
                "post-lint 未生成有效 JSON",
            )
            return result.returncode or 1
    print(result.stdout, end="")

    # 在结果之后输出 JAVA_HOME 设置提示
    if jdk_hint:
        _status(json_mode=json_mode)
        _status(jdk_hint, json_mode=json_mode)

    return result.returncode


# ══════════════════════════════════════════════
#  主入口
# ══════════════════════════════════════════════

def _require_gradle_failure(stage, message, json_mode):
    if json_mode:
        _print_json_failure(stage, 2, message)
    else:
        print(message, file=sys.stderr)
    sys.exit(2)


def main():
    global VERBOSE

    if any(flag in sys.argv[1:] for flag in ("-h", "--help")):
        print("--check-deprecation  只对列出的本轮 Java 文件检查弃用。文件名放在选项前，同模块一次传入。", flush=True)
        print("--save-baseline FILE  改前记录同一清单的严格源码和编译诊断，不覆盖已有文件。")
        print("--baseline FILE  改后只按新增或变动的诊断判定，保留存量明细。", flush=True)
        print("--require-gradle  核对 Gradle 编译任务结果，禁止回退静态检查。", flush=True)
        sys.exit(subprocess.call([sys.executable, str(SCRIPT_DIR / "cosmic-post-lint.py"), "--help"]))
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--require-gradle", action="store_true")
    parser.add_argument("--check-deprecation", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--save-baseline", metavar="FILE")
    group.add_argument("--baseline", metavar="FILE")
    try:
        options, remaining_args = parser.parse_known_args()
    except SystemExit:
        _require_gradle_failure("scope", "参数缺失或冲突，--help 查看选项。", "--json" in sys.argv[1:])
    VERBOSE = options.verbose
    json_mode = "--json" in remaining_args
    delta = options.save_baseline is not None or options.baseline is not None
    check_deprecation = options.check_deprecation or delta
    require_gradle = options.require_gradle or check_deprecation
    if not remaining_args:
        _require_gradle_failure("scope", "请列出本轮文件，--help 查看选项。", json_mode)
    target = remaining_args[0]
    targets = []
    if check_deprecation:
        for arg in remaining_args:
            if arg.startswith("-"):
                break
            path = Path(arg).resolve()
            if not path.is_file() or path.suffix != ".java" or any(c in str(path) for c in "\r\n"):
                _require_gradle_failure("scope", "仅传本轮修改的 Java 文件，不能用包目录或其他文件代替。", json_mode)
            targets.append(path)
        if not targets:
            _require_gradle_failure("scope", "请在选项前列出本轮修改的 Java 文件。", json_mode)
        flags = remaining_args[len(targets):]
        targets = list(dict.fromkeys(targets))
        if delta:
            if (not (options.save_baseline or options.baseline)
                    or any(flag not in {"--strict", "--json", "--compact"} for flag in flags)):
                _require_gradle_failure("baseline", "差异检查须指定基线文件，仅支持严格检查和完整诊断。", json_mode)
            if options.save_baseline and Path(options.save_baseline).exists():
                _require_gradle_failure("baseline", "基线文件已存在，请保留改前记录。", json_mode)
            if options.baseline and not Path(options.baseline).is_file():
                _require_gradle_failure("baseline", "未找到改前基线文件。", json_mode)
            remaining_args = [*map(str, targets), "--strict", "--json"]
        elif not (VERBOSE or json_mode or "--fix-hint" in remaining_args):
            remaining_args.append("--compact")
    elif "--strict" in remaining_args and find_gradle_root(target):
        if any(Path(arg).is_dir() for arg in remaining_args if not arg.startswith("-")):
            _require_gradle_failure("scope", "Gradle 严格检查只接受本轮文件。", json_mode)

    if require_gradle and Path(target).suffix in {".ts", ".js"}:
        _require_gradle_failure("gradle_project", "此目标是脚本，未执行 Java 编译。", json_mode)

    # 1. 检测 Gradle 项目
    if Path(target).suffix in {".ts", ".js"}:
        sys.exit(run_post_lint(remaining_args, json_mode=json_mode))
    gradle_root = find_gradle_root(target)
    _verbose(f"Gradle 项目检测: {gradle_root or '未找到'}")

    if not gradle_root:
        if require_gradle:
            _require_gradle_failure("gradle_project", "未定位 Gradle 工程，未执行编译。", json_mode)
        # 非 Gradle → 直接 post-lint
        sys.exit(run_post_lint(remaining_args, json_mode=json_mode))

    java_home = gradle_launcher(gradle_root)
    if java_home is not None:
        modules = parse_modules(gradle_root)
        module = find_module(gradle_root, target, modules)
        if any(find_gradle_root(str(p)) != gradle_root or find_module(gradle_root, str(p), modules) != module
               for p in targets):
            _require_gradle_failure("scope", "跨模块改动请按模块分别运行。", json_mode)
        # 严格检查的目标为现有手写源码，编译期间只读同一份文件。普通构建仍先编译后扫描。
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(collect_lint, remaining_args) if check_deprecation else None
            evidence = {} if delta else None
            gradle_code = run_gradle(
                gradle_root, module, java_home, json_mode=json_mode, require_task=require_gradle,
                targets=targets, evidence=evidence,
            )
            if gradle_code != 0:
                if json_mode:
                    _print_json_failure("gradle", gradle_code, "Gradle 编译失败")
                sys.exit(gradle_code)
            if delta:
                from lint.java_delta import report_delta
                try:
                    sys.exit(report_delta(pending.result(), targets, evidence, options.save_baseline,
                                          options.baseline, json_mode))
                except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                    _require_gradle_failure("baseline", f"基线检查失败：{error}", json_mode)
            sys.exit(run_post_lint(remaining_args, json_mode=json_mode, result=pending.result() if pending else None))

    if require_gradle:
        _require_gradle_failure("gradle_jdk", "未确认可用的 Gradle 启动 JDK，未执行编译。", json_mode)

    sys.exit(run_post_lint(remaining_args, jdk_hint="未确认 Gradle 启动 JDK，仅执行静态检查。",
                           json_mode=json_mode))


if __name__ == "__main__":
    main()
