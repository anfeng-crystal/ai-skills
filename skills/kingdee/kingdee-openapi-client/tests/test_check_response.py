"""Redacted enhanced-token examples, tested without a service or project config."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from check_response import InvalidResponse, check_response

MARKER = "synthetic-credential"
ACCESS = {"access_token": MARKER, "token_type": "Bearer", "expires_in": "6500"}
VERIFY = {"active": True, "expires_in": 9000}


def envelope(data, **changes):
    return json.dumps({"status": True, "errorCode": "0", "message": MARKER, "data": data, **changes})


class ResponseTests(unittest.TestCase):
    def check(self, body, endpoint="getToken", http_status=200, token_kind="access_token"):
        return check_response(body, endpoint=endpoint, http_status=http_status, token_kind=token_kind)

    def test_lifetime_is_remaining_milliseconds_not_seconds(self):
        for value in [6500, "6500", "006500"]:
            result = self.check(envelope(dict(ACCESS, expires_in=value), errorCode=0))
            self.assertEqual(result, {"status": "pass", "token_kind": "access_token", "remaining_ms": 6500})

    def test_jwt_and_access_have_independent_lifetimes(self):
        pair = envelope(dict(ACCESS, id_token=MARKER, id_token_expires_in=19))
        self.assertEqual(6500, self.check(pair)["remaining_ms"])
        self.assertEqual(19, self.check(pair, token_kind="id_token")["remaining_ms"])
        for data in [ACCESS, dict(ACCESS, id_token=MARKER), dict(ACCESS, id_token_expires_in=15)]:
            with self.subTest(fields=list(data)), self.assertRaises(InvalidResponse):
                self.check(envelope(data), token_kind="id_token")

    def test_verify_uses_hint_and_active_not_token_return_shape(self):
        result = self.check(envelope(dict(VERIFY, id_token_expires_in=11)), "verifyToken", token_kind="id_token")
        self.assertEqual({"status": "pass", "token_kind": "id_token", "remaining_ms": 9000}, result)
        for active in [False, None, 0, 1, "true", "false"]:
            with self.subTest(active=active), self.assertRaises(InvalidResponse):
                self.check(envelope(dict(VERIFY, active=active)), "verifyToken")

    def test_invalid_times_are_never_replaced_by_a_default(self):
        for value in [None, True, False, -1, 0, 3.0, "0", "1e2", "-20", " 20", "１", {}, []]:
            with self.subTest(value=value), self.assertRaises(InvalidResponse):
                self.check(envelope(dict(ACCESS, expires_in=value)))
        with self.assertRaises(InvalidResponse):
            self.check(envelope({"active": True}), "verifyToken")

    def test_http_platform_and_data_all_must_match(self):
        for status in [204, 205, 302, 401, 403, 500]:
            with self.subTest(status=status), self.assertRaisesRegex(InvalidResponse, "http_error"):
                self.check(envelope(ACCESS), http_status=status)
        for bad in [
            envelope(ACCESS, status=1), envelope(ACCESS, status="true"), envelope(ACCESS, status=False),
            envelope(ACCESS, errorCode=False), envelope(ACCESS, errorCode="603"), envelope(ACCESS, errorCode=0.0),
            envelope(dict(ACCESS, access_token=" ")), envelope(dict(ACCESS, token_type=None)),
            envelope([]), json.dumps({"status": True, "data": ACCESS}), "[]",
        ]:
            with self.subTest(body=bad), self.assertRaises(InvalidResponse):
                self.check(bad)

    def test_untrusted_documents_do_not_reach_output(self):
        for body in [
            '{"status":false,"status":true}', '{"data":{"expires_in":0,"expires_in":1}}',
            '{"status":NaN}', '{"token":"' + MARKER, b'\xff' + MARKER.encode(),
        ]:
            with self.assertRaisesRegex(InvalidResponse, "^invalid_json$"):
                self.check(body)

    def test_cli_exits_and_redaction(self):
        args = [sys.executable, "-B", str(SCRIPTS / "check_response.py"), "getToken", "--http-status", "200"]
        for body, rc in [(envelope(ACCESS), 0), (envelope(ACCESS, status=False), 1), (MARKER, 1)]:
            proc = subprocess.run(args, input=body, capture_output=True, text=True, timeout=10)
            self.assertEqual(rc, proc.returncode)
            self.assertNotIn(MARKER, proc.stdout + proc.stderr)
            self.assertEqual("", proc.stderr)
            self.assertEqual("fail" if rc else "pass", json.loads(proc.stdout)["status"])
        proc = subprocess.run(args[:-2], input=envelope(ACCESS), capture_output=True, text=True, timeout=10)
        self.assertEqual(2, proc.returncode)
        self.assertNotIn(MARKER, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
