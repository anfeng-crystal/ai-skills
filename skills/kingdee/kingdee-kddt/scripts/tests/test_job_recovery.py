"""The full updater runs against synthetic files, with transport faults injected at the boundary."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kddt_environment as env
from kddt_common import KddtError, load_job, save_job
from kddt_devtools import build_parser


class JobRecovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.source = self.root / "feed"
        self.source.mkdir()
        self.archive = self.source / "cus" / "demo.zip"
        self.archive.parent.mkdir()
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr("demo.jar", b"new")
        self.digest = hashlib.md5(self.archive.read_bytes()).hexdigest()
        self.manifest = self.source / "update.json"
        self.manifest.write_text(json.dumps({"appstore": {"cus": {"demo.zip": self.digest}}}))
        self.job = env.create_job(self.args("start", "--res-url", self.source.as_uri()))
        self.file = Path(self.job["job_file"])
        self.live = self.home / "mservice-cosmic/lib/cus/demo.jar"

    def args(self, action, *extra, home=None):
        return build_parser().parse_args(["update-env", action, "--cosmic-home", str(home or self.home), *extra])

    def call(self, action, *extra, home=None):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            env.cmd_update_env(self.args(action, "--job-file", str(self.file), *extra, home=home))
        return json.loads(out.getvalue())

    def test_same_second_creates_two_independent_jobs(self):
        before = self.file.read_bytes()
        with patch.object(env, "now_id", return_value=self.job["job_id"]):
            other = env.create_job(self.args("start", "--res-url", self.root.as_uri()))
        self.assertNotEqual(other["job_id"], self.job["job_id"])
        self.assertEqual(self.file.read_bytes(), before)

    def test_cancel_during_last_transfer_survives_checkpoint_then_resume_reuses_cache(self):
        transfer = env.download_with_resume

        def cancel_while_downloading(*args, **kwargs):
            self.call("cancel")
            transfer(*args, **kwargs)

        with patch.object(env, "download_with_resume", side_effect=cancel_while_downloading):
            env.worker_run(self.file)
        self.assertEqual(self.call("status")["status"], "canceled")
        self.archive.unlink()
        self.call("resume", "--foreground")
        ready = self.call("status")
        self.assertEqual(ready["status"], "completed")
        self.assertEqual(ready["items"][0]["md5"], self.digest)
        self.assertFalse(self.live.exists())

    def test_cancel_before_start_issues_no_requests(self):
        self.call("cancel")
        with patch.object(env, "http_get", wraps=env.http_get) as get:
            env.worker_run(self.file)
            get.assert_not_called()
        self.assertEqual(self.call("status")["status"], "canceled")

    def test_parent_does_not_overwrite_fast_background_completion(self):
        def immediate_worker(command, **kwargs):
            env.worker_run(Path(command[-1]))
        with patch.object(env.subprocess, "Popen", side_effect=immediate_worker):
            env.spawn_worker(self.job)
        self.assertEqual(load_job(self.file)["status"], "completed")
        self.assertTrue(Path(load_job(self.file)["worker_log"]).is_file())

    def test_interrupted_download_resumes_without_stale_error(self):
        with patch.object(env, "download_with_resume", side_effect=TimeoutError("interrupted")):
            with self.assertRaises((TimeoutError, KddtError)):
                env.worker_run(self.file)
        self.assertEqual(self.call("status")["status"], "failed")
        self.call("resume", "--foreground")
        ready = self.call("status")
        self.assertEqual(ready["status"], "completed")
        self.assertNotIn("error", ready)
        self.assertFalse(self.live.exists())

    def test_cross_home_actions_cannot_read_or_mutate_other_job(self):
        for action in ("status", "cancel", "resume", "apply", "rollback"):
            with self.subTest(action=action):
                before = self.file.read_bytes()
                with self.assertRaises(KddtError):
                    self.call(action, "--foreground", home=self.root / "other")
                self.assertEqual(self.file.read_bytes(), before)

    def test_inconsistent_embedded_job_path_is_rejected_before_writing(self):
        self.job["job_file"] = str(self.root / "other.json")
        self.file.write_text(json.dumps(self.job))
        with self.assertRaises(KddtError):
            self.call("cancel")
        self.assertFalse((self.root / "other.json").exists())

    def test_applied_job_does_not_replay_or_lose_original_backup(self):
        self.live.parent.mkdir(parents=True)
        self.live.write_bytes(b"original")
        env.worker_run(self.file)
        backup = self.call("apply")["backup_dir"]
        self.live.write_bytes(b"later")
        for action in ("apply", "resume", "cancel"):
            with self.subTest(action=action):
                with self.assertRaises(KddtError):
                    self.call(action, "--foreground")
                self.assertEqual(self.live.read_bytes(), b"later")
                self.assertEqual(load_job(self.file)["backup_dir"], backup)
        self.call("rollback")
        self.assertEqual(self.live.read_bytes(), b"original")

    def test_interrupted_apply_needs_reconciliation_before_reuse(self):
        env.worker_run(self.file)
        job = load_job(self.file)
        job.update(phase="applying", backup_dir="pending-recovery")
        save_job(job)
        for action in ("apply", "resume"):
            with self.subTest(action=action), self.assertRaises(KddtError):
                self.call(action, "--foreground")
        self.assertFalse(self.live.exists())

    def test_empty_or_malformed_manifest_must_not_fall_back(self):
        for body in (b"{}", b"broken"):
            with self.subTest(body=body), patch.object(env, "http_get", return_value=body) as get:
                with self.assertRaises((KddtError, ValueError)):
                    env.prepare_manifest(self.job)
                self.assertEqual(get.call_count, 1)

    def test_missing_manifest_requires_real_legacy_marker(self):
        missing = urllib.error.HTTPError("https://demo.invalid", 404, "missing", {}, None)
        with patch.object(env, "http_get", side_effect=[missing, b""]):
            with self.assertRaises(KddtError):
                env.prepare_manifest(self.job)
        with patch.object(env, "http_get", side_effect=[missing, b"version-1"]):
            env.prepare_manifest(self.job)
        self.assertEqual(self.job["manifest_type"], "update.md5")
        self.assertEqual(len(self.job["items"]), 2)

    def test_network_error_does_not_downgrade_integrity(self):
        with patch.object(env, "http_get", side_effect=TimeoutError("timeout")) as get:
            with self.assertRaises((TimeoutError, KddtError)):
                env.prepare_manifest(self.job)
            self.assertEqual(get.call_count, 1)

    def test_new_legacy_job_never_reuses_old_unverified_archive(self):
        self.manifest.unlink()
        (self.source / "update.md5").write_text("v1")
        package = self.source / "apppackage-cosmic.zip"
        other = self.source / "static-file-service.zip"
        for p in (package, other):
            p.write_bytes(self.archive.read_bytes())
        env.worker_run(self.file)
        (self.source / "update.md5").write_text("v2")
        with zipfile.ZipFile(package, "w") as z:
            z.writestr("extra.jar", b"newer")
        second = env.create_job(self.args("start", "--res-url", self.source.as_uri()))
        env.worker_run(Path(second["job_file"]))
        staged = Path(load_job(Path(second["job_file"]))["items"][0]["staged_path"])
        self.assertEqual(staged.read_bytes(), package.read_bytes())

    def test_bad_manifest_names_rejected_before_any_package_request(self):
        for name in ("../bad.zip", "/bad.zip", "d:bad.zip", "dir\\bad.zip"):
            with self.subTest(name=name), self.assertRaises(KddtError):
                env.parse_update_json(self.source.as_uri(), json.dumps({"webapp": {"files": {name: self.digest}}}).encode())

    def test_status_omits_source_secrets_but_private_manifest_can_resume(self):
        value = "https://example.invalid/path?sig=fixture-only"
        self.job.update(res_url=value, items=[{"url": value}], manifest_warning=value, error=value)
        save_job(self.job)
        self.assertNotIn("fixture-only", json.dumps(self.call("status")))
        self.assertEqual(load_job(self.file)["res_url"], value)

    def test_reentrant_resume_is_rejected_before_second_download(self):
        original = env.download_with_resume
        def during(*args, **kwargs):
            with patch.object(env, "download_with_resume", side_effect=original):
                with self.assertRaises(KddtError):
                    self.call("resume", "--foreground")
            original(*args, **kwargs)
        with patch.object(env, "download_with_resume", side_effect=during):
            env.worker_run(self.file)
        self.assertEqual(self.call("status")["status"], "completed")

    def test_ambiguous_target_requires_job_selector_for_writes_only(self):
        other = env.create_job(self.args("start", "--res-url", self.source.as_uri()))
        with contextlib.redirect_stdout(io.StringIO()):
            env.cmd_update_env(self.args("status"))
            with self.assertRaises(KddtError):
                env.cmd_update_env(self.args("cancel"))
            with self.assertRaises(KddtError):
                self.call("cancel", "--job-id", other["job_id"])
        self.assertNotIn("cancel_requested", load_job(self.file))
        self.assertNotIn("cancel_requested", load_job(Path(other["job_file"])))

    def test_wrong_digest_does_not_destroy_existing_cache_or_publish_bad_bytes(self):
        dest = self.root / "cached"
        dest.write_bytes(b"previous version")
        with self.assertRaises(KddtError):
            env.download_with_resume(self.archive.as_uri(), dest, "f" * 32)
        self.assertEqual(dest.read_bytes(), b"previous version")
        self.assertEqual((self.root / "cached.mismatch").read_bytes(), self.archive.read_bytes())

    def test_truncated_legacy_response_remains_partial_then_range_continues(self):
        dest = self.root / "legacy.zip"
        def response(data, status, headers):
            body = io.BytesIO(data)
            body.getcode = lambda: status
            body.headers = headers
            return body
        with patch.object(env.urllib.request, "urlopen", return_value=response(b"abc", 200, {"Content-Length": "6"})):
            with self.assertRaises(KddtError):
                env.download_with_resume("https://example.invalid/pack", dest)
        self.assertFalse(dest.exists())
        self.assertEqual((self.root / "legacy.zip.part").read_bytes(), b"abc")
        reply = response(b"def", 206, {"Content-Length": "3", "Content-Range": "bytes 3-5/6"})
        with patch.object(env.urllib.request, "urlopen", return_value=reply) as get:
            env.download_with_resume("https://example.invalid/pack", dest)
        self.assertEqual(get.call_args.args[0].get_header("Range"), "bytes=3-")
        self.assertEqual(dest.read_bytes(), b"abcdef")

    def test_range_with_wrong_offset_never_appends(self):
        part = self.root / "data.part"
        part.write_bytes(b"abc")
        reply = io.BytesIO(b"cdef")
        reply.getcode = lambda: 206
        reply.headers = {"Content-Range": "bytes 2-5/6"}
        with patch.object(env.urllib.request, "urlopen", return_value=reply):
            with self.assertRaises(KddtError):
                env.download_with_resume("https://example.invalid/pack", self.root / "data")
        self.assertEqual(part.read_bytes(), b"abc")

    def test_interrupted_manifest_write_preserves_previous_state(self):
        before = self.file.read_bytes()
        self.job["broken"] = object()
        with self.assertRaises(TypeError):
            save_job(self.job)
        self.assertEqual(before, self.file.read_bytes())
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_repeating_rollback_cannot_overwrite_newer_changes(self):
        self.live.parent.mkdir(parents=True)
        self.live.write_bytes(b"original")
        env.worker_run(self.file)
        backup = Path(self.call("apply")["backup_dir"])
        self.call("rollback")
        self.live.write_bytes(b"next change")
        with self.assertRaises(KddtError):
            self.call("rollback")
        self.assertEqual(self.live.read_bytes(), b"next change")
        self.assertEqual(len(list(backup.glob("replaced-*"))), 1)
