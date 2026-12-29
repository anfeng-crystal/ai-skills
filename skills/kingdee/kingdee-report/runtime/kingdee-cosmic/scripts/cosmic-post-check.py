#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cosmic-post-check.py — 苍穹代码生成后统一检查入口

逻辑：
1. 从目标文件/目录向上查找 Gradle 项目根目录（同时存在 build.gradle + settings.gradle）
2. 若找到 → 执行 Gradle 编译 (./gradlew :module:compileJava)，利用真实编译器检查代码正确性
3. 编译成功后继续执行 cosmic-post-lint.py；未找到 Gradle 项目时直接执行静态校验

用法:
    python3 cosmic-post-check.py <file_or_directory> [--fix-hint] [--json] [--strict] [--require-gradle]

示例:
    python3 cosmic-post-check.py /path/to/project/code/module-bos/src/main/java/Foo.java
    python3 cosmic-post-check.py ./src/main/java/ --fix-hint
"""

import json
import os
import re
import subprocess
import sys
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
        project(':moduleName').projectDir = new File('relative/path')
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
            r"project\('(:?[^']+)'\)\.projectDir\s*=\s*new\s+File\('([^']+)'\)",
            text,
        )
    }

    for mod_name in includes:
        if mod_name in project_dirs:
            modules[mod_name] = (gradle_root / project_dirs[mod_name]).resolve()
        else:
            modules[mod_name] = (gradle_root / mod_name).resolve()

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
#  JDK 版本检测（仅读取 JAVA_HOME）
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


def _detect_gradle_major(gradle_root: Path) -> Optional[int]:
    """从 gradle-wrapper.properties 提取 Gradle 主版本号。"""
    wrapper = gradle_root / "gradle" / "wrapper" / "gradle-wrapper.properties"
    if not wrapper.exists():
        return None
    text = wrapper.read_text(encoding="utf-8")
    m = re.search(r"gradle-(\d+)\.", text)
    return int(m.group(1)) if m else None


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


def _get_required_jdk(gradle_root: Path) -> tuple:
    """计算 Gradle 项目所需的 JDK 版本范围。

    项目声明版本优先作为下限；未声明时才按 Gradle 运行时范围兜底。
    Returns: (min_jdk, max_jdk)
    """
    props = _read_properties(gradle_root / "gradle.properties")

    # Gradle 运行时 JDK 范围
    gradle_major = _detect_gradle_major(gradle_root)
    if gradle_major is not None and gradle_major >= 8:
        gradle_min, gradle_max = 17, 23   # Gradle 8.x: JDK 17–23
    elif gradle_major is not None and gradle_major >= 7:
        gradle_min, gradle_max = 11, 19   # Gradle 7.x: JDK 11–19
    else:
        gradle_min, gradle_max = 8, 16    # Gradle 6.x 及更早

    # 项目声明 JDK 版本
    project_jdk_str = (
        props.get("systemProp.jdk.version")
        or props.get("systemProp.jdk_version")
        or props.get("sourceCompatibility")
        or ""
    ).strip()
    project_jdk = _parse_jdk_major(project_jdk_str)

    min_jdk = project_jdk if project_jdk else gradle_min
    return min_jdk, gradle_max


def check_java_home(gradle_root: Path) -> tuple:
    """检查 JAVA_HOME 是否满足项目要求。

    Returns:
        (ok, java_home, current_ver, required_ver)
        - ok: True=可以编译, False=需要回退
        - java_home: JAVA_HOME 路径（可能为 None）
        - current_ver: 当前 JAVA_HOME 的 JDK 主版本（可能为 None）
        - required_ver: 项目所需的 JDK 版本描述（如 "17–23"）
    """
    # 1. 项目 gradle.properties 中 org.gradle.java.home 优先
    props = _read_properties(gradle_root / "gradle.properties")
    explicit = props.get("org.gradle.java.home", "").strip()
    if explicit and os.path.isdir(explicit):
        java_home = explicit
    else:
        java_home = os.environ.get("JAVA_HOME", "").strip() or None

    min_jdk, max_jdk = _get_required_jdk(gradle_root)
    required_desc = f"{min_jdk}–{max_jdk}"
    _verbose(f"项目 JDK 要求: {required_desc}")

    if not java_home or not os.path.isdir(java_home):
        _verbose("JAVA_HOME 未设置或路径不存在")
        return False, None, None, required_desc

    current = _get_java_home_version(java_home)
    _verbose(f"JAVA_HOME={java_home}, 检测版本={current}")
    if current is None:
        _verbose("无法识别 JAVA_HOME 指向的 JDK 版本")
        return False, java_home, None, required_desc

    ok = min_jdk <= current <= max_jdk
    return ok, java_home, current, required_desc


# ══════════════════════════════════════════════
#  Gradle 编译
# ══════════════════════════════════════════════

def run_gradle(gradle_root: Path, module: Optional[str], java_home: str,
               json_mode: bool = False, require_task: bool = False) -> int:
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

    task = f":{module}:compileJava" if module else "compileJava"
    cmd = cmd_prefix + [task, "--console=plain"]

    env = os.environ.copy()
    env["JAVA_HOME"] = java_home

    # 读取项目 JDK 版本用于显示
    props = _read_properties(gradle_root / "gradle.properties")
    project_jdk_str = (
        props.get("systemProp.jdk.version")
        or props.get("systemProp.jdk_version")
        or ""
    ).strip()

    _status("══════════════════════════════════════════════", json_mode=json_mode)
    _status("  🔨 Gradle 编译检查", json_mode=json_mode)
    _status("══════════════════════════════════════════════", json_mode=json_mode)
    _status(f"  📁 项目根目录: {gradle_root}", json_mode=json_mode)
    if module:
        _status(f"  📦 目标模块:   {module}", json_mode=json_mode)
    if project_jdk_str:
        _status(
            f"  📋 项目 JDK:   {project_jdk_str} (gradle.properties)",
            json_mode=json_mode,
        )
    _status(f"  ☕ JAVA_HOME:  {java_home}", json_mode=json_mode)
    _status(f"  🛠️  编译命令:   {' '.join(cmd)}", json_mode=json_mode)
    _status("──────────────────────────────────────────────", json_mode=json_mode)
    _status(json_mode=json_mode, flush=True)

    try:
        if require_task:
            # A successful build may have skipped the requested source set.
            pattern = re.compile(r"^> Task " + re.escape(":" + task.lstrip(":")) +
                                 r"(?: (UP-TO-DATE|FROM-CACHE|SKIPPED|NO-SOURCE))?$")
            observed = None
            with subprocess.Popen(cmd, cwd=str(gradle_root), env=env, stdout=subprocess.PIPE,
                                  text=True, errors="replace") as process:
                for line in process.stdout:
                    print(line, end="", file=sys.stderr if json_mode else sys.stdout)
                    match = pattern.fullmatch(line.strip())
                    if match:
                        observed = match.group(1) or "executed"
                result_code = process.wait()
            if result_code == 0 and observed not in {"executed", "UP-TO-DATE", "FROM-CACHE"}:
                _require_gradle_failure("gradle_task", "未见目标编译任务执行或可复用的编译结果。", json_mode)
        else:
            result_code = subprocess.run(cmd, cwd=str(gradle_root), env=env,
                                         stdout=sys.stderr if json_mode else None).returncode
    except OSError:
        _require_gradle_failure("gradle_launch", "无法启动 Gradle，请检查工程启动器及执行环境。", json_mode)

    _status(json_mode=json_mode)
    _status("══════════════════════════════════════════════", json_mode=json_mode)
    if result_code == 0:
        _status("  ✅ Gradle 编译成功，未发现编译错误。", json_mode=json_mode)
    else:
        _status(
            f"  ❌ Gradle 编译失败 (exit code {result_code})",
            json_mode=json_mode,
        )
        _status("  请根据上述编译错误信息修复代码。", json_mode=json_mode)
    _status("══════════════════════════════════════════════", json_mode=json_mode)

    return result_code


# ══════════════════════════════════════════════
#  Post-Lint
# ══════════════════════════════════════════════

def run_post_lint(args: list, jdk_hint: Optional[str] = None,
                  json_mode: bool = False) -> int:
    """执行 cosmic-post-lint.py 静态校验。"""
    post_lint = SCRIPT_DIR / "cosmic-post-lint.py"
    if not post_lint.exists():
        print(f"❌ 未找到 {post_lint}", file=sys.stderr)
        if json_mode:
            _print_json_failure("post-lint", 1, "未找到 post-lint 脚本")
        return 1

    _status("📝 使用 post-lint 静态 + 知识库校验", json_mode=json_mode)
    _status(json_mode=json_mode, flush=True)

    cmd = [sys.executable, str(post_lint)] + args
    if json_mode:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")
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
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    else:
        result = subprocess.run(cmd)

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
        print("--require-gradle  要求实际运行 Gradle 编译任务，不能回退到仅静态检查。", flush=True)
        sys.exit(subprocess.call([sys.executable, str(SCRIPT_DIR / "cosmic-post-lint.py"), "--help"]))
    require_gradle = "--require-gradle" in sys.argv[1:]
    if require_gradle:
        sys.argv.remove("--require-gradle")
    if len(sys.argv) < 2:
        print("用法: cosmic-post-check.py <file_or_directory> [--fix-hint] [--json] [--strict] [--require-gradle] [--verbose]")
        print()
        print("优先使用 Gradle 编译检查；若非 Gradle 项目或 JAVA_HOME 不兼容则回退到 post-lint 静态校验。")
        sys.exit(1)

    # 解析 --verbose 并从 argv 中移除（不传给 post-lint）
    if "--verbose" in sys.argv:
        VERBOSE = True
        sys.argv.remove("--verbose")

    target = sys.argv[1]
    remaining_args = sys.argv[1:]
    json_mode = "--json" in remaining_args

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

    # 2. 检查 JAVA_HOME
    ok, java_home, current_ver, required_ver = check_java_home(gradle_root)

    # A version estimate is insufficient for an explicit compile request. Use the project's actual launcher.
    if java_home and (ok or (require_gradle and current_ver is not None)):
        modules = parse_modules(gradle_root)
        module = find_module(gradle_root, target, modules)
        gradle_code = run_gradle(
            gradle_root, module, java_home, json_mode=json_mode, require_task=require_gradle
        )
        if gradle_code != 0:
            if json_mode:
                _print_json_failure("gradle", gradle_code, "Gradle 编译失败")
            sys.exit(gradle_code)
        sys.exit(run_post_lint(remaining_args, json_mode=json_mode))

    if require_gradle:
        _require_gradle_failure("gradle_jdk", "未确认可用的 Gradle 启动 JDK，未执行编译。", json_mode)

    # 3. JAVA_HOME 不兼容 → 回退 post-lint，并生成提示信息
    hint_lines = ["══════════════════════════════════════════════"]
    hint_lines.append("  💡 Gradle 编译检查已跳过（JAVA_HOME 版本不兼容）")
    hint_lines.append("──────────────────────────────────────────────")
    if java_home and current_ver:
        hint_lines.append(f"  当前 JAVA_HOME: {java_home}")
        hint_lines.append(f"  当前 JDK 版本:  {current_ver}")
    elif java_home:
        hint_lines.append(f"  当前 JAVA_HOME: {java_home} (无法识别版本)")
    else:
        hint_lines.append("  当前 JAVA_HOME: 未设置")
    hint_lines.append(f"  项目需要 JDK:   {required_ver}")
    hint_lines.append("")
    # 从范围描述中取下限用于示例路径
    min_ver = required_ver.split("–")[0] if "–" in required_ver else required_ver
    hint_lines.append(f"  请设置 JAVA_HOME 环境变量指向 JDK {min_ver} 以启用 Gradle 编译检查:")
    if sys.platform == "win32":
        hint_lines.append(f'    set JAVA_HOME=C:\\Program Files\\Java\\jdk-{min_ver}')
    else:
        hint_lines.append(f"    export JAVA_HOME=/path/to/jdk-{min_ver}")
    hint_lines.append("══════════════════════════════════════════════")

    jdk_hint = "\n".join(hint_lines)
    _status(
        f"⚠️  检测到 Gradle 项目 ({gradle_root.name})，但 JAVA_HOME 不满足要求，回退到静态校验",
        json_mode=json_mode,
    )
    _status(json_mode=json_mode, flush=True)

    sys.exit(run_post_lint(
        remaining_args, jdk_hint=jdk_hint, json_mode=json_mode
    ))


if __name__ == "__main__":
    main()
