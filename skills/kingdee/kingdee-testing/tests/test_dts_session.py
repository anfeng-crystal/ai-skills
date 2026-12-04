"""Independent session and form-signature regression checks."""
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "kingdee_dev"))
from dts_session import FormSession, SessionExpired, acquire, load_session, save_session
import requests


class Response:
    status_code = 200
    headers = {"kd-csrf-token": "csrf"}

    def raise_for_status(self):
        pass

    def json(self):
        return {"accountId": "12", "userId": "99", "formId": "isc_service_flow_tree", "pageId": "p1"}


class DtsSessionTest(unittest.TestCase):
    def test_reuses_verified_session_without_password(self):
        session = object()
        with patch("dts_session.load_session", return_value=session), patch("dts_session.FormSession.open"):
            result = acquire("https://example.test", "12", "user", lambda: self.fail("unexpected login"))
        self.assertIs(result.session, session)

    def test_cache_round_trip_and_private_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cache" / "session.json"
            session = requests.Session()
            session.cookies.set("sid", "secret", domain="example.test", path="/")
            save_session(path, session)
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertEqual(load_session(path).cookies.get("sid"), "secret")

    def test_only_confirmed_expiry_restarts_login(self):
        with patch("dts_session.load_session", return_value=Mock()), \
             patch("dts_session.FormSession.open", side_effect=ValueError("identity mismatch")), \
             patch("dts_session.login") as authenticate:
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                acquire("https://example.test", "12", "user", lambda: "password")
            authenticate.assert_not_called()
        with patch("dts_session.load_session", return_value=Mock()), \
             patch("dts_session.FormSession.open", side_effect=[SessionExpired(), {}]), \
             patch("dts_session.login", return_value=object()) as authenticate, \
             patch("dts_session.save_session"):
            acquire("https://example.test", "12", "user", lambda: "password")
            authenticate.assert_called_once()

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
