"""Real search coordinators and pyimagedl. Only provider HTTP is replaced."""
from contextlib import redirect_stderr, redirect_stdout
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(os.environ.get("MULTI_SEARCH_TEST_ROOT", Path(__file__).resolve().parents[2]))
sys.path[:0] = [str(ROOT / "scripts/cli"), str(ROOT / "scripts")]
import main as cli
union = importlib.import_module("union_search.union_search")


class SourceSelection(unittest.TestCase):
    def test_duplicate_search_sources_count_once_with_partial_failure(self):
        response = {"items": [{"name": "Example", "url": "https://example.invalid"}]}
        args = cli.parse_args(["search", "Example", "--platforms", "github", "reddit", "github",
                               "--fail-on-platform-error", "--group", "all"])
        with patch.object(union, "load_env_file"), \
             patch.object(union, "_run_platform_json_command", return_value=response) as requests, \
             patch.object(subprocess, "run", side_effect=OSError("source unavailable")) as reddit:
            result = cli.dispatch(args)
        self.assertEqual((requests.call_count, reddit.call_count), (1, 1))
        self.assertEqual(result["meta"]["selected_platforms"], ["github", "reddit"])
        summary = result["data"]["summary"]
        self.assertEqual((summary["total_platforms"], summary["successful"], summary["failed"]), (2, 1, 1))
        self.assertEqual(result["runtime_exit_code"], 2)
        self.assertFalse(result["success"])
        self.assertEqual(result["data"]["final_items"][0]["_source_platform"], "github")


class ImageRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.root), "USERPROFILE": str(self.root), "XDG_STATE_HOME": str(self.root),
            "LOCALAPPDATA": str(self.root), "APPDATA": str(self.root),
        }))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("no live providers")))
        from imagedl import imagedl
        from PIL import Image
        self.imagedl = imagedl
        self.Image = Image
        image = io.BytesIO()
        Image.new("RGB", (16, 16), "green").save(image, format="PNG")
        self.content = image.getvalue()
        self.urls = []
        self.enterContext(patch.object(imagedl.BaseImageClient, "get", side_effect=self.respond))
        # Run the real child script against HTTP fixtures in this process, in a disposable copy.
        source = ROOT / "scripts/union_image_search/multi_platform_image_search.py"
        script = self.root / source.name
        shutil.copyfile(source, script)
        spec = importlib.util.spec_from_file_location("local_image_script", script)
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)

    def respond(self, url, **kwargs):
        from requests import Response
        self.urls.append(url)
        response = Response()
        response.status_code = 200
        if url.startswith("http://image.baidu.com/search/"):
            response._content = json.dumps({"data": [{"thumbURL": f"https://image.invalid/{i}"}
                                                     for i in (1, 2)]}).encode()
        elif url == "https://image.invalid/1":
            response._content = self.content
        else:
            raise AssertionError(f"unexpected request {url}")
        return response

    def invoke(self, query, *extra):
        def local_script(cmd, **kwargs):
            with patch.object(sys, "argv", cmd[1:]), redirect_stdout(io.StringIO()) as out, \
                 redirect_stderr(io.StringIO()) as err:
                code = self.script.main()
            return subprocess.CompletedProcess(cmd, code, out.getvalue(), err.getvalue())

        command = ["image", query, "--platforms", "baidu", *extra, "--limit", "1", "--delay", "0",
                   "--env-file", str(self.root / "empty.env"), "--output-dir", str(self.root / "images")]
        with patch.object(subprocess, "run", side_effect=local_script) as launch:
            result = cli.dispatch(cli.parse_args(command))
        launch.assert_called_once()
        return result

    def test_declared_client_downloads_one_image_and_reports_actual_path(self):
        result = self.invoke("风景", "baidu")
        self.assertTrue(result["success"], result["data"])
        self.assertEqual(len(self.urls), 2)
        self.assertEqual(result["meta"]["selected_image_platforms"], ["baidu"])
        data = result["data"]
        self.assertEqual(data["summary"]["total_images"], 1)
        self.assertEqual(data["summary"]["total_platforms"], 1)
        self.assertTrue(Path(data["saved_to"]).is_file())
        self.assertTrue(Path(data["saved_to"]).is_relative_to(self.root / "images"))
        platform = data["platforms"][0]
        metadata = json.loads(Path(platform["metadata_file"]).read_text(encoding="utf-8"))
        self.assertEqual(metadata["total_images"], 1)
        path = Path(metadata["images"][0]["file_path"])
        self.assertTrue(path.is_relative_to(self.root / "images"))
        self.assertEqual(metadata["images"][0]["urls"], ["https://image.invalid/1"])
        self.assertEqual(path.read_bytes(), self.content)
        with self.Image.open(path) as image:
            self.assertEqual(image.size, (16, 16))
        json.dumps(result)

    def test_registered_image_sources_match_client(self):
        registered = self.imagedl.ImageClientBuilder.REGISTERED_MODULES
        for source, client in self.script.SUPPORTED_PLATFORMS.items():
            if source != "volcengine":
                self.assertIn(client, registered)

    def test_single_source_api_still_receives_the_limit_and_threads_once(self):
        calls = []
        content = self.content

        class LegacyClient:
            def __init__(self, image_source, init_image_client_cfg, search_limits, num_threadings):
                self.directory = Path(init_image_client_cfg["work_dir"])
                calls.append((image_source, search_limits, num_threadings))

            def search(self, query, search_limits_overrides, num_threadings_overrides):
                calls.append((query, search_limits_overrides, num_threadings_overrides))
                return [{"identifier": "a"}, {"identifier": "b"}]

            def download(self, image_infos, num_threadings_overrides):
                calls.append((len(image_infos), num_threadings_overrides))
                self.directory.mkdir(parents=True)
                (self.directory / "result.png").write_bytes(content)

        with patch.object(self.imagedl, "ImageClient", LegacyClient):
            result = self.invoke("legacy", "--threads", "2")
        self.assertTrue(result["success"], result["data"])
        self.assertEqual(calls, [("BaiduImageClient", 1, 2), ("legacy", 1, 2), (1, 2)])

    def test_volcengine_does_not_report_success_when_no_file_was_written(self):
        from union_image_search import volcengine_adapter as adapter
        with patch.object(adapter, "load_api_key", return_value=None), \
             patch.object(adapter.VolcengineImageAdapter, "search", return_value=[{"file_path": "absent"}]), \
             patch.object(adapter.VolcengineImageAdapter, "download") as download, redirect_stdout(io.StringIO()):
            result = adapter.search_volcengine_images("offline", 1, str(self.root))
        download.assert_called_once()
        self.assertFalse(result["success"])
        self.assertEqual(result["downloaded"], 0)

    def test_json_in_query_is_not_a_result_and_no_files_is_a_failure(self):
        self.content = b"not an image"
        for query in ("海报 [2026]", '海报 {"summary":{"failed":0}}'):
            with self.subTest(query=query):
                result = self.invoke(query)
                self.assertFalse(result["success"])
                self.assertEqual(result["data"]["summary"]["keyword"], query)
                self.assertEqual(result["data"]["summary"]["failed"], 1)
                self.assertEqual(result["data"]["summary"]["total_images"], 0)
                self.assertEqual(result["errors"][0]["code"], "partial_failure")
        self.assertEqual(len(self.urls), 4)


if __name__ == "__main__":
    unittest.main()
