"""Local input validation only. These tests never issue or stand in for an authentication request."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from kingdee_openapi import AuthError, read_config


class AuthConfigTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "private.json"
        self.config = dict(base_url="https://example.invalid/ierp/", client_id="app",
                           client_secret="private-marker", username="proxy", accountId="00123")

    def write_config(self, value):
        self.path.write_text(value, encoding="utf-8")
        self.path.chmod(0o600)

    def test_preserves_context_and_string_account(self):
        for base in ("http://example.invalid/ierp/", "https://example.invalid/ierp"):
            self.write_config(json.dumps(dict(self.config, base_url=base)))
            config, site = read_config(self.path)
            self.assertEqual("/ierp", site.path.rstrip("/"))
            self.assertEqual("00123", config["accountId"])

    def test_rejects_ambiguous_addresses(self):
        for base in ("file:///demo", "https://user@example.invalid", "https://example.invalid?key=1",
                     "https://example.invalid/#path", "https://example.invalid/ierp/kapi/",
                     "https://example.invalid/../other", "https://example.invalid/\nctx",
                     "https://example.invalid:65537", "https://example.invalid/%2Fother"):
            self.write_config(json.dumps(dict(self.config, base_url=base)))
            with self.subTest(base=base), self.assertRaisesRegex(AuthError, "^invalid_base_url$"):
                read_config(self.path)

    def test_private_fields_are_required_and_unambiguous(self):
        for field in self.config:
            for value in (None, " ", False, 123):
                self.write_config(json.dumps(dict(self.config, **{field: value})))
                with self.subTest(field=field), self.assertRaises(AuthError):
                    read_config(self.path)
        self.write_config(json.dumps(self.config)[:-1] + ', "client_id": "other"}')
        with self.assertRaisesRegex(AuthError, "^invalid_config$"):
            read_config(self.path)

    @unittest.skipUnless(os.name == "posix", "POSIX file modes")
    def test_rejects_group_readable_file(self):
        self.write_config(json.dumps(self.config))
        self.path.chmod(0o640)
        with self.assertRaisesRegex(AuthError, "^config_not_private$"):
            read_config(self.path)

    def test_cli_rejects_bad_input_without_echoing_config(self):
        self.write_config(json.dumps(dict(self.config, username="")))
        command = [sys.executable, "-B", str(SCRIPTS / "kingdee_openapi.py"), "auth-check",
                   "--config", str(self.path)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(1, result.returncode)
        self.assertEqual("", result.stderr)
        self.assertEqual({"status": "fail", "token_kind": "access_token", "reason": "invalid_username"},
                         json.loads(result.stdout))
        self.assertNotIn("private-marker", result.stdout)

    def test_invalid_arguments_are_not_echoed(self):
        command = [sys.executable, "-B", str(SCRIPTS / "kingdee_openapi.py"), "auth-check",
                   "--config", str(self.path), "--client-secret", "private-marker"]
        result = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertEqual({"status": "fail", "reason": "invalid_arguments"}, json.loads(result.stderr))


if __name__ == "__main__":
    unittest.main()
