#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile


# A task line without an outcome does not prove any tests ran.
TASK_OUTCOME = re.compile(r"> Task (:\S+) (NO-SOURCE|SKIPPED|UP-TO-DATE|FROM-CACHE|FAILED)")


def find_gradlew(start: Path) -> Path | None:
    current = start.resolve()
    for candidate_dir in [current, *current.parents]:
        candidate = candidate_dir / ("gradlew.bat" if sys.platform == "win32" else "gradlew")
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def build_command(gradlew: Path, tasks: list[str], tests: list[str], extra_args: list[str]) -> list[str]:
    command = [str(gradlew)]
    command.extend(tasks or ["test"])
    for test in tests:
        command.extend(["--tests", test])
    command.extend(extra_args)
    if sys.platform == "win32":
        # Batch arguments pass through cmd.exe. Do not interpret shell syntax as Gradle options.
        if any(re.search(r'[\r\n"&|<>^%]', arg) for arg in command[1:]):
            raise ValueError("Windows Gradle arguments contain shell metacharacters")
        return ["cmd.exe", "/d", "/v:off", "/c", r".\gradlew.bat", *command[1:]]
    return command


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Precheck and optionally run Gradle tests for a Kingdee Java project."
    )
    parser.add_argument("--project", default=".", help="Project directory or subdirectory.")
    parser.add_argument(
        "--task",
        action="append",
        default=[],
        help="Gradle task to run. Can be repeated. Defaults to test.",
    )
    parser.add_argument(
        "--tests",
        action="append",
        default=[],
        help="Gradle --tests pattern. Can be repeated.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only print the resolved command and precheck result.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON summary.",
    )
    parser.add_argument(
        "gradle_args",
        nargs=argparse.REMAINDER,
        help="Extra Gradle arguments after --, for example -- --info.",
    )
    args = parser.parse_args()

    project = Path(args.project).expanduser().resolve()
    gradlew = find_gradlew(project)
    if gradlew is None:
        result = {
            "ok": False,
            "project": str(project),
            "error": "gradlew not found in project or ancestors",
        }
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["error"], file=sys.stderr)
        return 2

    extra_args = args.gradle_args
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]
    try:
        command = build_command(gradlew, args.task, args.tests, extra_args)
    except ValueError as exc:
        parser.error(str(exc))
    result = {
        "ok": True,
        "project": str(project),
        "gradlew": str(gradlew),
        "workingDirectory": str(gradlew.parent),
        "command": command,
        "dryRun": args.dry_run,
    }

    if args.dry_run:
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(" ".join(command))
        return 0

    if not args.json:
        return subprocess.run(command, cwd=gradlew.parent).returncode

    # Keep stdout parseable even when the wrapper prints its own banner or warnings.
    outcomes = {}
    with TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as log:
        process = subprocess.run(command, cwd=gradlew.parent, stdout=log)
        log.seek(0)
        for line in log:
            sys.stderr.write(line)
            if match := TASK_OUTCOME.fullmatch(line.strip()):
                outcomes[match[1]] = match[2]
    result["taskOutcomes"] = outcomes
    result["returncode"] = process.returncode
    result["ok"] = process.returncode == 0
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return process.returncode


if __name__ == "__main__":
    raise SystemExit(main())
