import importlib.util
import io
from contextlib import redirect_stderr
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("monitor_cli", SCRIPTS / "monitor-logs.py")
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


class MonitorCliTests(unittest.TestCase):
    def test_environment_and_window_are_checked_before_login(self):
        query = ["query", "--scope", "test", "--approval-ref", "case",
                 "--start", "2026-01-01T09:00:00+08:00", "--end", "2026-01-01T11:00:00+08:00"]
        for flags in (["--env", "prod"], ["--config", "monitor-prod.json"],
                      ["--session", "monitor-prod-session.json"]):
            with self.subTest(flags=flags), patch.object(sys, "argv", ["monitor", *query, *flags]), \
                 patch.object(monitor, "configuration") as read_config, redirect_stderr(io.StringIO()):
                self.assertEqual(monitor.main(), 1)
                read_config.assert_not_called()

    def test_event_identifiers_are_redacted_by_key(self):
        event = monitor.normalized_event({"tenantId": "tenant-A", "accountId": 123, "userName": "example",
                                          "ip": "127.0.0.1", "eventName": "Timeout"}, {})
        for key in ("tenantId", "accountId", "userName", "ip"):
            self.assertEqual(event[key], "[REDACTED]")
