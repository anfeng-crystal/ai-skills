import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


ENTRY = Path(__file__).resolve().parents[1] / "kingdee-readonly-query.py"
spec = importlib.util.spec_from_file_location("readonly_query", ENTRY)
query = importlib.util.module_from_spec(spec)
spec.loader.exec_module(query)


class ReadonlyQueryTests(unittest.TestCase):
    def test_dev_config_does_not_use_prod_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "ok-cosmic.dev.json"
            config.write_text("{}", encoding="utf-8")
            (root / "config").mkdir()
            prod = root / "config" / "kingdee-readonly-mappings.prod.json"
            prod.write_text(json.dumps({"entities": {"sample": {"businessDb": "other"}}}), encoding="utf-8")
            with patch.dict(os.environ, {"KINGDEE_PROJECT_ROOT": str(root)}), \
                 patch.object(query, "metadata_db_config", return_value={"dbname": "meta"}), \
                 patch.object(query, "validate_entities", return_value=[]), \
                 patch.object(query, "print_context") as evidence:
                self.assertEqual(query.main(["--config", str(config), "--entity", "sample", "--metadata-only"]), 0)
                self.assertIsNone(evidence.call_args.args[2])
                with self.assertRaisesRegex(query.UsageError, "different environments"):
                    query.main(["--config", str(config), "--mapping", str(prod)])

    def test_driver_errors_do_not_expose_connection_details(self):
        class DriverError(Exception):
            pgcode = "08001"

        driver = Mock(Error=DriverError)
        driver.connect.side_effect = DriverError("private connection details")
        base = dict(host="test.invalid", port=5432, user="test", password="unused", connect_timeout=1)
        with patch.object(query, "psycopg2_module", return_value=driver), self.assertRaises(query.UsageError) as err:
            with query.connect_readonly(base, "sample", 10):
                self.fail("connection should not open")
        self.assertIn("08001", str(err.exception))
        self.assertNotIn("private connection details", str(err.exception))
