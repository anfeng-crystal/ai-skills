#!/usr/bin/env python3
"""Compile a standalone test against already-built code and run its main in a fresh JVM."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def test_libraries(classpath):
    found = set()
    for item in classpath.split(os.pathsep):
        path = Path(item)
        if path.name == "*" and not path.parent.is_dir():
            raise FileNotFoundError(f"Missing classpath directory: {path.parent}")
        jars = path.parent.glob("*.jar") if path.name == "*" else [path]
        for jar in jars:
            if (jar.name.lower().startswith(("mockito-", "byte-buddy-", "objenesis-", "junit-"))
                    and jar.is_file()):
                found.add(str(jar))
    return sorted(found)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classpath", required=True, help="Compiled business classes, SDK and test libraries")
    parser.add_argument("--list-libs", action="store_true", help="List common test JARs on this classpath and exit")
    parser.add_argument("--main", help="Fully qualified test class with a main method")
    parser.add_argument("--before-classpath", help="Previous business classes and dependencies for the same test")
    parser.add_argument("--expect-assertion", help="Exact AssertionError message required on the previous version")
    parser.add_argument("--timeout", type=int, default=60, help="Seconds per test JVM (default: 60)")
    parser.add_argument("--agent", type=Path, help="Trusted project Java agent JAR for the test JVM only")
    parser.add_argument("--isolate-log", action="store_true", help="Replace Cosmic LogFactory in the test JVM only")
    parser.add_argument("sources", nargs="*", type=Path, help="Java test sources, excluding business sources")
    args = parser.parse_args()
    if args.list_libs:
        if args.main or args.sources or args.agent or args.isolate_log or args.before_classpath or args.expect_assertion:
            parser.error("--list-libs accepts only --classpath and does not run tests")
        try:
            print("\n".join(test_libraries(args.classpath)) or "No matching test JARs on this classpath")
        except OSError as exc:
            parser.error(str(exc))
        return 0
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if not args.main or not args.sources:
        parser.error("Running a test requires --main and Java test sources")
    if args.before_classpath is not None or args.expect_assertion is not None:
        if not args.before_classpath or not (args.expect_assertion or "").strip():
            parser.error("Provide both --before-classpath and --expect-assertion")
    jvm = ["java", "-ea"]
    if args.agent:
        if not args.agent.is_file() or args.agent.suffix.lower() != ".jar":
            parser.error(f"Expected a Java agent JAR: {args.agent}")
        jvm.append("-javaagent:" + str(args.agent))
    if args.isolate_log:
        args.sources.append(Path(__file__).resolve().parents[1] / "assets/offline/LogFactory.java")
    for source in args.sources:
        if not source.is_file() or source.suffix != ".java":
            parser.error(f"Expected Java source file: {source}")

    with tempfile.TemporaryDirectory(prefix="cosmic-test-") as tmp:
        result = subprocess.run(["javac", "-proc:none", "-encoding", "UTF-8", "-cp", args.classpath,
                                 "-d", tmp, *map(str, args.sources)])
        if result.returncode:
            return result.returncode
        jvm.extend(["-Dfile.encoding=UTF-8", "-Duser.home=" + tmp, "-Djava.io.tmpdir=" + tmp, "-cp"])
        try:
            if args.before_classpath:
                before = subprocess.run([*jvm, tmp + os.pathsep + args.before_classpath, args.main],
                                        timeout=args.timeout, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
                expected = 'Exception in thread "main" java.lang.AssertionError: ' + args.expect_assertion
                if before.returncode != 1 or expected not in before.stderr.splitlines():
                    sys.stderr.write(before.stderr)
                    print("Previous version did not fail with the expected assertion", file=sys.stderr)
                    return 1
                print("Previous version failed as expected:", args.expect_assertion, flush=True)
            return subprocess.run([*jvm, tmp + os.pathsep + args.classpath, args.main], timeout=args.timeout).returncode
        except subprocess.TimeoutExpired as exc:
            if exc.stderr:
                sys.stderr.buffer.write(exc.stderr)
            print(f"Test JVM timed out after {args.timeout}s: {args.main}", file=sys.stderr)
            return 124


if __name__ == "__main__":
    raise SystemExit(main())
