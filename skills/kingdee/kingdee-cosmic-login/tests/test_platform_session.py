"""Independent session and form-signature regression checks."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platform_session import FormSession, load_session, platform_base, save_session, session_target
import requests


class Response:
    status_code = 200
    headers = {"kd-csrf-token": "csrf"}

    def raise_for_status(self):
        pass

    def json(self):
        return {"accountId": "12", "userId": "99", "formId": "isc_service_flow_tree", "pageId": "p1"}


class PlatformSessionTest(unittest.TestCase):
    def test_optional_dependency_diagnostics_distinguish_missing_files(self):
        import os
        from unittest.mock import patch
        import platform_session as session

        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
            "KINGDEE_OBSERVABILITY_SKILL": temp, "KINGDEE_CAPTCHA_PYTHON": str(Path(temp) / "absent"),
        }), patch.object(session.subprocess, "run", side_effect=AssertionError("unexpected process")):
            with self.assertRaisesRegex(ValueError, "KINGDEE_OBSERVABILITY_SKILL"):
                session.captcha_candidate(b"", Path(temp))
            (Path(temp) / "scripts").mkdir()
            (Path(temp) / "scripts/monitor-captcha-ocr.py").touch()
            with self.assertRaisesRegex(ValueError, "KINGDEE_CAPTCHA_PYTHON"):
                session.captcha_candidate(b"", Path(temp))

    def test_cli_and_dts_use_same_key_only_for_same_deployment_context(self):
        self.assertEqual(session_target("https://example.test/ierp/"), session_target("https://example.test"))
        self.assertEqual(platform_base("https://example.test/alternate"), "https://example.test/alternate")
        self.assertNotEqual(session_target("https://example.test/alternate"), session_target("https://example.test"))

    def test_cache_round_trip_and_private_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cache" / "session.json"
            session = requests.Session()
            session.cookies.set("sid", "secret", domain="example.test", path="/")
            save_session(path, session, "99")
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            cached, user_id = load_session(path)
            with cached:
                self.assertEqual(cached.cookies.get("sid"), "secret")
            self.assertEqual(user_id, "99")

    def test_signature_covers_native_params(self):
        calls = []

        class Client:
            def post(self, url, **kwargs):
                calls.append(kwargs)
                if url.endswith("getConfig.do"):
                    return Response()
                response = Response()
                response.json = lambda: []
                return response

        form = FormSession(Client(), "https://example.test", "12")
        form.open({"formId": "isc_service_flow_tree"})
        form.action("p1", "", "loadData")
        headers = calls[-1]["headers"]
        params = calls[-1]["data"]["params"]
        signature = headers["signature"]
        expected = hashlib.sha256((headers["client-start-time"] + "csrf" + signature[64:] + params[:300]).encode()).hexdigest()
        self.assertEqual(signature[:64], expected)

    def test_wrong_datacenter_is_rejected(self):
        class Client:
            def post(self, *args, **kwargs):
                return Response()
        with self.assertRaises(ValueError):
            FormSession(Client(), "https://example.test", "13").open({"formId": "isc_service_flow_tree"})


if __name__ == "__main__":
    unittest.main()
