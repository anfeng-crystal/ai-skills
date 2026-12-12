"""Approved writes and verification through the CLI, with transport isolated."""
from __future__ import annotations

import copy
import json
from http.client import IncompleteRead
from unittest import mock

from kcs_test_support import MockResponse, OfflineKcsCase, kcs_ops


class ExecutionTests(OfflineKcsCase):
    def setUp(self):
        super().setUp()
        draft = self.draft(self.base_url)
        _, restart, verify, _ = draft["actions"]
        restart.pop("rollback_action")
        restart["irreversible_reason"] = "A restart replaces the process"
        verify["expect"]["json_relations"].append(
            {"left": "data.0.lstime", "op": ">", "right": 100}
        )
        draft["actions"] = [restart, verify]
        self.draft_path.write_text(json.dumps(draft), encoding="utf-8")
        self.digest = self.finalize()
        self.common = ["--task-root", str(self.task_root), "--plan", str(self.plan_path)]
        self.write = ["apply-approved", *self.common, "--expected-sha256", self.digest,
                      "--approval-id"]

    def test_blank_approval_never_sends_a_request(self):
        code, _, _ = self.run_cli([*self.write, "  \t  "])
        self.assertEqual(2, code)
        self.assertFalse(self.opener.requests)

    def test_result_must_be_valid_before_sending_anything(self):
        original = self.plan_path.read_bytes()
        for path in ("../outside.json", self.task_root, self.draft_path / "audit",
                     self.plan_path):
            with self.subTest(path=path):
                self.opener.requests.clear()
                code, _, err = self.run_cli([*self.write, "ref", "--result", str(path)])
                self.assertEqual(2, code, err)
                self.assertEqual(original, self.plan_path.read_bytes())
                self.assertFalse(self.opener.requests)

    def test_result_alias_cannot_destroy_an_approved_plan(self):
        alias = self.task_root / "other.json"
        alias.hardlink_to(self.plan_path)
        code, _, _ = self.run_cli([*self.write, "ref", "--result", str(alias)])
        self.assertEqual(2, code)
        self.assertFalse(self.opener.requests)

    def test_post_response_io_error_still_reports_completed_write(self):
        with mock.patch.object(kcs_ops.os, "replace", side_effect=OSError("disk full")):
            code, stdout, err = self.run_cli([*self.write, "ref", "--result", "audit.json"])
        self.assertEqual(2, code)
        self.assertEqual("", stdout)
        report = json.loads(err)
        self.assertEqual("failed", report["status"])
        self.assertEqual(self.digest, report["plan_sha256"])
        self.assertEqual(["restart"], [item["action_id"] for item in report["completed"]])
        self.assertIn("result_error", report)
        self.assertEqual(1, self.opener.post_count)

    def test_interrupted_read_preserves_previous_actions_and_stops(self):
        draft = json.loads(self.draft_path.read_text(encoding="utf-8"))
        for name in ("second", "third"):
            draft["actions"].append(dict(copy.deepcopy(draft["actions"][0]), id=name))
        self.draft_path.write_text(json.dumps(draft), encoding="utf-8")
        digest = self.finalize()
        interrupted = MockResponse(b"")
        interrupted.read = mock.Mock(side_effect=IncompleteRead(b"private fragment"))
        self.opener.responses = [MockResponse({"errcode": 0}), interrupted]
        code, stdout, err = self.run_cli(["apply-approved", *self.common,
            "--expected-sha256", digest, "--approval-id", "ref", "--result", "audit.json"])
        self.assertEqual(2, code)
        self.assertEqual("", stdout)
        self.assertNotIn("private fragment", err)
        report = json.loads(err)
        self.assertEqual(report, json.loads((self.task_root / "audit.json").read_text()))
        self.assertEqual(["restart"], [item["action_id"] for item in report["completed"]])
        self.assertEqual("second", report["failed_action"])
        self.assertEqual(2, self.opener.post_count)

    def test_running_replicas_and_restart_freshness(self):
        healthy = dict(status=2, run_count=2, desired_count=2, lstime=101)
        for changes, errcode, valid in [
            ({}, 0, True), ({"lstime": 100}, 0, False), ({"desired_count": 0}, 0, False),
            ({"run_count": 1}, 0, False), ({"desired_count": True}, 0, False),
            ({"run_count": True, "desired_count": 1}, 0, False), ({}, False, False),
            ({"lstime": float("inf")}, 0, False),
        ]:
            with self.subTest(changes=changes, errcode=errcode):
                row = {**healthy, **changes}
                self.opener.responses = [MockResponse({"errcode": errcode, "data": [row]})]
                code, _, _ = self.run_cli(["verify", *self.common])
                self.assertEqual(0 if valid else 2, code)
        self.assertEqual(0, self.opener.post_count)

    def test_declared_json_cannot_succeed_on_http_status_alone_if_malformed(self):
        draft = self.draft(self.base_url)
        action = draft["actions"][0]
        action["expect"] = {"http_status": [200]}
        action["response_policy"] = "summary"
        draft["actions"] = [action]
        self.draft_path.write_text(json.dumps(draft), encoding="utf-8")
        self.finalize()
        for raw, kind, expected in [(b'{"broken":', "application/json", 2),
                                    (b'{"n":1e999}', "application/json", 2),
                                    (b'OK', "text/plain", 0), (b'', "application/json", 0)]:
            with self.subTest(raw=raw):
                self.opener.responses = [MockResponse(raw, content_type=kind)]
                code, _, err = self.run_cli(["inspect", *self.common])
                self.assertEqual(expected, code, err)
