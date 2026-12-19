"""Parse the shipped search examples without starting any provider."""
import argparse
from collections import defaultdict
from contextlib import chdir, redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import re
import runpy
import shlex
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/cli"))
from registry import IMAGE_PLATFORMS, load_capabilities, load_groups
from validators import SEARCH_PRESETS, resolve_limit, validate_platforms

DOCS = (
    "SKILL.md", "README.md", "scripts/cli/README.md",
    "references/api_credentials.md", "references/baidu_apikey_fetch.md",
    "references/platform_notes.md", "references/rate_limits.md", "references/troubleshooting.md",
    "scripts/bilibili/README.md", "scripts/bing/BING_README.md", "scripts/exa_search/EXA_SEARCH_README.md",
    "scripts/union_image_search/UNION_IMAGE_SEARCH_README.md", "scripts/url_to_markdown/README.md",
    "scripts/url_to_markdown/engines/defuddle/README.md",
)
# These entry points have been checked to reach argparse before starting a backend.
PARSER_SCRIPTS = {
    "union_search_cli.py", "scripts/cli/main.py", "scripts/union_search/union_search.py",
    "scripts/github/github_search.py", "scripts/reddit/cli.py", "scripts/bilibili/tikhub_search.py",
    "scripts/bing/bing_cn_no_api.py", "scripts/bing/bing_int_no_api.py", "scripts/exa_search/exa_search.py",
    "scripts/weibo/tikhub_weibo_search.py", "scripts/douyin/tikhub_douyin_search.py",
    "scripts/xiaohongshu/tikhub_xhs_search.py", "scripts/youtube/youtube_search.py",
    "scripts/union_image_search/multi_platform_image_search.py", "scripts/url_to_markdown/url_to_markdown.py",
    "scripts/url_to_markdown/engines/defuddle/defuddle_cli.py",
}


def documented_commands():
    for doc in DOCS:
        source = (ROOT / doc).read_text(encoding="utf-8")
        fences = re.findall(r"^[ \t]*```(?:bash|sh|shell)\s*\n(.*?)^[ \t]*```[ \t]*$", source, re.M | re.S)
        for block in fences:
            for line in block.replace("\\\n", " ").splitlines():
                if not line.lstrip().startswith(("python ", "python3 ")):
                    continue
                words = shlex.split(line, comments=True)
                if len(words) < 2 or not words[1].endswith(".py"):
                    continue
                if ">" in words:
                    words = words[:words.index(">")]
                yield doc, words[1], words[2:]


class ParserCaptured(Exception):
    pass


def parser_from_script(script):
    # Stop at the parser boundary. The script constructs its own choices, subparsers and defaults.
    def capture(parser, *args, **kwargs):
        raise ParserCaptured(parser)

    deps = {
        "requests": SimpleNamespace(Response=object), "dotenv": SimpleNamespace(load_dotenv=lambda *args: None),
        "lxml": SimpleNamespace(html=SimpleNamespace(HtmlElement=object)),
        "imagedl": SimpleNamespace(imagedl=None), "yars": SimpleNamespace(YARS=None),
        "utils": SimpleNamespace(display_results=None, export_to_csv=None, export_to_json=None),
    }
    with patch.dict(sys.modules, deps), patch.object(sys, "argv", [str(script)]), \
         patch.object(sys, "path", [str(script.parent), *sys.path]), \
         patch.object(argparse.ArgumentParser, "parse_args", capture):
        try:
            runpy.run_path(str(script), run_name="__main__")
        except ParserCaptured as ready:
            return ready.args[0]
    raise AssertionError(f"No argparse entry reached in {script}")


class SearchExamples(unittest.TestCase):
    def test_documented_python_commands(self):
        examples = defaultdict(list)
        for doc, script, argv in documented_commands():
            path = (ROOT / script).resolve()
            self.assertTrue(path.is_relative_to(ROOT), f"{doc}: {script}")
            self.assertTrue(path.is_file(), f"{doc}: {script}")
            self.assertIn(script, PARSER_SCRIPTS, f"{doc}: unreviewed parser entry {script}")
            examples[path].append((doc, argv))
        self.assertIn(ROOT / "union_search_cli.py", examples)
        platforms = [cap.name for cap in load_capabilities()]
        groups = load_groups()
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), \
             patch.dict(os.environ, {}, clear=True), \
             patch("socket.socket", side_effect=AssertionError("network in parser")), \
             patch("subprocess.run", side_effect=AssertionError("backend in parser")):
            for script, commands in examples.items():
                parser = parser_from_script(script)
                for doc, argv in commands:
                    with self.subTest(doc=doc, script=script.name, argv=argv), \
                         redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                        if "--help" in argv:
                            with self.assertRaises(SystemExit) as status:
                                parser.parse_args(argv)
                            self.assertEqual(status.exception.code, 0)
                            continue
                        args = parser.parse_args(argv)
                        if script.name not in {"union_search_cli.py", "main.py"}:
                            continue
                        if args.command == "search":
                            resolve_limit(args.limit, args.preset)
                            if args.group:
                                self.assertIn(args.group, groups)
                            if args.platforms:
                                validate_platforms(args.platforms, platforms)
                        elif args.command == "platform" or hasattr(args, "platform_command"):
                            resolve_limit(args.limit, None)
                            self.assertIn(getattr(args, "platform_command", None) or args.platform, platforms)
                        elif args.command == "image" and args.platforms:
                            validate_platforms(args.platforms, IMAGE_PLATFORMS)

    def test_readme_preset_table_matches_cli_limits(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| `(\w+)` \| (\d+) 条 \|", readme, re.M)
        self.assertEqual({key: int(count) for key, count in rows}, SEARCH_PRESETS)

    def test_local_markdown_reference_files_exist(self):
        for doc in DOCS:
            page = ROOT / doc
            for link in re.findall(r"\]\(([^\s()#]+\.md)(?:#[^\s()]*)?\)", page.read_text(encoding="utf-8")):
                if "://" not in link:
                    with self.subTest(doc=doc, link=link):
                        self.assertTrue((page.parent / link).is_file())
