"""Local constraints for KCS plans, transport construction and scalar comparison."""
import ssl
import unittest
from unittest import mock
from urllib.request import HTTPRedirectHandler, ProxyHandler

import kcs_ops
from kcs_errors import KcsOpsError
from kcs_plan import validate_base_url
from kcs_response import json_equal, ordered_value


class KcsContractTests(unittest.TestCase):
    def test_transport_policy_is_local_to_kcs(self):
        with mock.patch.object(kcs_ops, "HTTPSHandler", wraps=kcs_ops.HTTPSHandler) as factory:
            opener = kcs_ops.kcs_opener()
        context = factory.call_args.kwargs["context"]
        # The connection decides after the direct peer is known. The shared context stays strict.
        self.assertTrue(context.check_hostname)
        self.assertEqual(ssl.CERT_REQUIRED, context.verify_mode)
        self.assertTrue(ssl.create_default_context().check_hostname)
        redirects = [h for h in opener.handlers if isinstance(h, HTTPRedirectHandler)]
        self.assertEqual([kcs_ops.NoRedirectHandler], [type(h) for h in redirects])
        self.assertFalse(any(isinstance(h, ProxyHandler) and h.proxies for h in opener.handlers))

    def test_http_and_https_still_require_bare_origins(self):
        for scheme in ("http", "https"):
            origin = scheme + "://kcs.example.invalid"
            validate_base_url(origin)
            for value in (origin + "/path", origin + "?a=1", origin + "#frag",
                          scheme + "://user:pass@kcs.example.invalid"):
                with self.subTest(value=value), self.assertRaises(KcsOpsError):
                    validate_base_url(value)

    def test_only_replica_ordering_converts_decimal_strings(self):
        for path in ("data.0.desired_count", "data.12.run_count"):
            with self.subTest(path=path):
                self.assertEqual(2, ordered_value(path, "2"))
                self.assertLess(ordered_value(path, "2"), ordered_value(path, "10"))
                self.assertEqual(10, ordered_value(path, 10))
                for invalid in ("", "1.5", "+1", " 1", "1e4", "1_2", "NaN"):
                    with self.subTest(invalid=invalid), self.assertRaises(KcsOpsError):
                        ordered_value(path, invalid)
        self.assertEqual("2", ordered_value("data.0.lstime", "2"))
        self.assertFalse(json_equal(2, "2"))
        self.assertFalse(json_equal(0, False))
