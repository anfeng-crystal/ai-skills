"""Exercise cold provisioning and the real Defuddle CLI using local articles."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/cli"), str(ROOT / "scripts")]
import main as cli
from url_to_markdown.engines import UrlToMarkdown as MultiEngine, defuddle_runtime

ENGINES = ROOT / "scripts/url_to_markdown/engines"
HTML = """<html><head><title>Local article</title></head><body>
<nav>Unrelated menu</nav><article><h1>Local article</h1>
<p>Recovery preserved <strong>real Markdown</strong> in this local article.</p></article></body></html>"""


class DefuddleRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        resources = ExitStack()
        cls.addClassCleanup(resources.close)
        cls.root = Path(resources.enter_context(tempfile.TemporaryDirectory()))
        # An isolated Skill copy with declarations but no dist/ or node_modules.
        cls.engines = cls.root / "skill copy" / "engines"
        for filename in ("defuddle-node/package.json", "defuddle-node/package-lock.json", "defuddle_runtime.py",
                         "defuddle_engine.py", "defuddle/defuddle_cli.py"):
            target = cls.engines / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ENGINES / filename, target)
        resources.enter_context(patch.object(defuddle_runtime, "DEFUDDLE_ROOT", cls.engines / "defuddle-node"))
        resources.enter_context(patch.dict(os.environ, {"XDG_CACHE_HOME": str(cls.root / "warm cache")}))
        # This first provision also populates npm's ordinary package cache.
        cls.prepared_cli = defuddle_runtime.require_defuddle_cli()
        resources.enter_context(patch.dict(os.environ, {"npm_config_offline": "true"}))
        cls.article = cls.root / "local article.html"
        cls.article.write_text(HTML, encoding="utf-8")

    def invoke(self, *args):
        with patch.object(sys, "argv", ["union_search_cli.py", *args]), \
             redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            status = cli.main()
        return status, json.loads(out.getvalue())

    def test_first_invocation_repairs_then_reuses_offline(self):
        with patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root / "empty cache")}), \
             patch.object(subprocess, "run", wraps=subprocess.run) as run:
            status, result = self.invoke("defuddle", str(self.article), "--json")
            self.assertEqual(status, 0, result["errors"])
            self.assertEqual(result["data"]["title"], "Local article")
            self.assertIn("**real Markdown**", result["data"]["content"])
            self.assertNotIn("Unrelated menu", result["data"]["content"])
            status, result = self.invoke("doctor", "--platforms", "defuddle", "--strict")
            self.assertEqual(status, 0, result["errors"])
            self.assertEqual(result["data"]["checks"][0]["status"], "pass")
            installs = [c for c in run.call_args_list if c.args[0][1] == "ci"]
            self.assertEqual(len(installs), 1)

    def test_incomplete_runtime_is_repaired_in_the_same_call(self):
        with patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root / "damaged cache")}):
            entry = defuddle_runtime.require_defuddle_cli()
            jsdom = entry.parents[2] / "jsdom/lib/api.js"
            for missing in (entry, jsdom):
                with self.subTest(missing=missing.name):
                    missing.unlink()
                    status, result = self.invoke("defuddle", str(self.article), "--debug", "--json")
                    self.assertEqual(status, 0, result["errors"])
                    self.assertTrue(missing.is_file())
                    self.assertIn("**real Markdown**", result["data"]["content"])

    def test_concurrent_cold_standalone_calls_finish_offline(self):
        env = {**os.environ, "XDG_CACHE_HOME": str(self.root / "concurrent cache")}
        args = [sys.executable, "-B", str(self.engines / "defuddle/defuddle_cli.py"), str(self.article), "--json"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            runs = [pool.submit(subprocess.run, args, env=env, cwd=self.root,
                                capture_output=True, text=True, timeout=90) for _ in range(2)]
            for run in runs:
                result = run.result()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("**real Markdown**", json.loads(result.stdout)["content"])

    def test_mismatched_cached_package_is_replaced_with_locked_version(self):
        with patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root / "wrong version cache")}):
            entry = defuddle_runtime.require_defuddle_cli()
            package = entry.parents[1] / "package.json"
            metadata = json.loads(package.read_text(encoding="utf-8"))
            locked_version = metadata["version"]
            metadata["version"] = "0.0.0"
            package.write_text(json.dumps(metadata), encoding="utf-8")
            status, result = self.invoke("defuddle", str(self.article), "--json")
            self.assertEqual(status, 0, result["errors"])
            self.assertIn("**real Markdown**", result["data"]["content"])
            self.assertEqual(json.loads(package.read_text(encoding="utf-8"))["version"], locked_version)

    def test_existing_local_package_runs_without_npm(self):
        installed_root = self.prepared_cli.parents[3]
        node = shutil.which("node")
        with patch.object(defuddle_runtime, "DEFUDDLE_ROOT", installed_root), \
             patch.object(shutil, "which", side_effect=lambda name: node if name == "node" else None):
            self.assertEqual(defuddle_runtime.require_defuddle_cli(), self.prepared_cli)

    def test_target_error_does_not_reinstall_or_replay(self):
        missing = str(self.root / "no such article.html")
        with patch.object(subprocess, "run", wraps=subprocess.run) as run:
            status, result = self.invoke("defuddle", missing, "--json")
        self.assertEqual(status, 2)
        self.assertEqual(result["errors"][0]["code"], "defuddle_error")
        commands = [c.args[0] for c in run.call_args_list]
        self.assertEqual(sum(missing in cmd for cmd in commands), 1)
        self.assertFalse(any(cmd[1] == "ci" for cmd in commands))

    def test_other_engine_needs_no_defuddle_setup(self):
        with patch.object(defuddle_runtime, "require_defuddle_cli", side_effect=AssertionError("unexpected setup")), \
             patch.dict(os.environ, {}, clear=True):
            client = MultiEngine(prefer_engine="jina", enable_fallback=False)
            with patch.object(client.jina, "fetch", return_value={"content": "Jina fixture"}):
                result = client.fetch("https://offline.invalid")
        self.assertEqual(result["_engine_used"], "jina")

    def test_public_url_client_returns_markdown_and_metadata_after_one_request(self):
        requests = []

        class Article(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(HTML.encode())

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Article) as server:
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                from url_to_markdown import UrlToMarkdown
                client = UrlToMarkdown(prefer_engine="defuddle", enable_fallback=False)
                result = client.fetch(f"http://127.0.0.1:{server.server_port}/article", timeout=10)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(requests, ["/article"])
        self.assertEqual((result["_engine_used"], result["title"]), ("defuddle", "Local article"))
        self.assertIn("**real Markdown**", result["markdown"])
