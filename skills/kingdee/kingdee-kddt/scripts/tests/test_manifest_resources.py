"""Regression checks for manifest paths and resource preparation without applying."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kddt_common import KddtError
from kddt_environment import parse_update_json
from kddt_resources import _prepare


class ManifestResources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.stage = self.root / "stage"
        self.job = {"manifest_type": "update.json", "items": []}

    @staticmethod
    def archive(entries):
        result = io.BytesIO()
        with zipfile.ZipFile(result, "w") as archive:
            for name, content in entries.items():
                archive.writestr(name, content)
        return result.getvalue()

    def urls(self, web, libs, base="https://example.invalid/res/dev"):
        payload = {"webapp": {"path": web, "files": {"site.zip": "a" * 32}},
                   "appstore": {"path": libs, "biz": {"demo.jar": "b" * 32}}}
        return [item["url"] for item in parse_update_json(base, json.dumps(payload).encode())]

    def test_root_paths_resolve_at_origin(self):
        self.assertEqual(self.urls("/res/dev/webapp", "/shared"), [
            "https://example.invalid/res/dev/webapp/site.zip", "https://example.invalid/shared/biz/demo.jar"])

    def test_relative_and_local_paths_stay_below_the_configured_directory(self):
        self.assertEqual(self.urls("static", ""), [
            "https://example.invalid/res/dev/static/site.zip", "https://example.invalid/res/dev/biz/demo.jar"])
        self.assertEqual(self.urls("/static", "appstore", "file:///cache/dev"), [
            "file:///cache/dev/static/site.zip", "file:///cache/dev/appstore/biz/demo.jar"])

    def test_manifest_cannot_select_a_foreign_or_parent_path(self):
        for path in ("//other.invalid/data", "https://other.invalid/path", "../parent", "dir/%2e%2e/x",
                     "data%2f..%2foutside", "/bad?x", "/bad#x", "x\\y", "%252e%252e"):
            with self.subTest(path=path), self.assertRaises(KddtError):
                self.urls(path, "app")

    def stage_file(self, name, content, group="biz"):
        path = self.stage / "downloads" / group / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        self.job["items"].append({"name": name, "type": group, "target": "lib/" + group,
            "staged_path": str(path), "status": "downloaded", "md5": hashlib.md5(content).hexdigest(),
            "sha256": hashlib.sha256(content).hexdigest()})

    def planned(self):
        with tempfile.TemporaryDirectory(dir=self.root) as d:
            writes, _ = _prepare(self.job, self.home, self.stage, Path(d))
            self.assertEqual(list(self.home.iterdir()), [])
            return {target.relative_to(self.home).as_posix(): source.read_bytes()
                    for source, target in writes if source}

    def test_verified_individual_files_are_preserved_including_a_jar(self):
        files = {"demo.xml": b"<libs/>", "demo.lib": b"<dependency/>", "data.json": b'{"ok":true}',
                 "demo.jar": self.archive({"META-INF/MANIFEST.MF": b"Manifest-Version: 1.0", "demo.class": b"abc"})}
        for name, data in files.items():
            self.stage_file(name, data)
        self.assertEqual(self.planned(), {"mservice-cosmic/lib/biz/" + k: v for k, v in files.items()})

    def test_unexpected_or_invalid_files_are_not_installed(self):
        for name, content in [("bad.jar", b"not a jar"), ("bad.xml", b"oops"), ("bad.lib", b"oops"),
                              ("bad.json", b"<other/>"), ("bad.exe", b"unknown")]:
            self.job["items"].clear()
            self.stage_file(name, content)
            with self.subTest(name=name), self.assertRaises(KddtError):
                self.planned()

    def test_foreign_or_unverified_direct_file_is_not_preserved(self):
        for patch in ({"name": "../other.xml"}, {"name": "other.xml"}, {"md5": ""}, {"type": "cus"}):
            self.job["items"].clear()
            self.stage_file("header.xml", b"<libs/>")
            self.job["items"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(KddtError):
                self.planned()

    def test_strip_only_a_common_module_wrapper_in_library_archives(self):
        self.stage_file("alpha.zip", self.archive({"alpha/": b"", "alpha/p.jar": b"one", "alpha/info.cfg": b"meta"}))
        self.stage_file("beta.zip", self.archive({"docs/guide.txt": b"docs", "j.jar": b"two"}))
        self.assertEqual(self.planned(), {"mservice-cosmic/lib/biz/p.jar": b"one",
            "mservice-cosmic/lib/biz/info.cfg": b"meta", "mservice-cosmic/lib/biz/j.jar": b"two",
            "mservice-cosmic/lib/biz/docs/guide.txt": b"docs"})

    def test_normalization_rejects_collision_with_a_standalone_jar(self):
        self.stage_file("alpha.zip", self.archive({"alpha/p.jar": b"one"}))
        self.stage_file("p.jar", self.archive({"p.class": b"other"}))
        with self.assertRaises(KddtError):
            self.planned()

    def test_bad_archive_is_not_reclassified_as_a_single_file(self):
        self.stage_file("alpha.zip", b"<xml/>")
        with self.assertRaises((KddtError, zipfile.BadZipFile)):
            self.planned()

    def test_dated_backups_remain_inert_and_cannot_override_active_jar(self):
        backup = self.archive({"alpha/p.jar": b"old"})
        self.stage_file("alpha.zipback0101", backup)
        self.stage_file("info.back0101", b"<metadata/>")
        self.stage_file("alpha.zip", self.archive({"alpha/p.jar": b"active"}))
        self.assertEqual(self.planned(), {"mservice-cosmic/lib/biz/p.jar": b"active",
            "mservice-cosmic/lib/biz/alpha.zipback0101": backup,
            "mservice-cosmic/lib/biz/info.back0101": b"<metadata/>"})

    def test_unknown_backup_and_unresolved_nested_jar_are_rejected(self):
        for name in ("alpha.zipback", "alpha.zipback010101", "alpha.zip"):
            self.job["items"].clear()
            self.stage_file(name, self.archive({"foreign/p.jar": b"unknown"}))
            with self.subTest(name=name), self.assertRaises(KddtError):
                self.planned()
