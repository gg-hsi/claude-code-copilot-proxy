import os
from pathlib import Path
import runpy
import ssl
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

import certifi


def load_launcher():
    litellm = types.ModuleType("litellm")
    litellm.run_server = lambda: 0
    cli = types.ModuleType("litellm.proxy.proxy_cli")
    cli.ProxyInitializationHelpers = type("Helpers", (), {})
    modules = {"litellm": litellm, "litellm.proxy.proxy_cli": cli}
    original_kill = os.kill
    try:
        with patch.dict(sys.modules, modules), patch.dict(os.environ):
            return runpy.run_path(str(Path(__file__).resolve().parent.parent / "scripts" / "litellm_launcher.py"),
                                  run_name="launcher_test")
    finally:
        os.kill = original_kill


@unittest.skipUnless(sys.platform == "win32", "Windows-only workaround")
class WindowsCaBundleTests(unittest.TestCase):
    def test_bundle_appends_windows_x509_certificates_after_certifi(self):
        root_der = b"\x30\x03\x02\x01\x01"
        stores = {"ROOT": [(root_der, "x509_asn", True), (b"pkcs7", "pkcs_7_asn", True)], "CA": []}
        build = load_launcher()["_windows_ca_pem_bundle"]
        with patch.object(ssl, "enum_certificates", side_effect=lambda store: stores[store]):
            bundle = build()
        self.assertTrue(bundle.startswith(Path(certifi.where()).read_text(encoding="utf-8")))
        self.assertTrue(bundle.endswith(ssl.DER_cert_to_PEM_cert(root_der)))
        self.assertNotIn("pkcs7", bundle)


@unittest.skipUnless(sys.platform == "win32", "Windows-only workaround")
class WindowsKillProbeTests(unittest.TestCase):
    def setUp(self):
        self.kill = load_launcher()["_windows_kill"]

    def test_signal_zero_reports_running_process_without_interrupting_console(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            self.kill(child.pid, 0)
            self.assertIsNone(child.poll())
        finally:
            child.kill()
            child.wait()

    def test_signal_zero_raises_for_exited_process(self):
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        with self.assertRaises(ProcessLookupError):
            self.kill(child.pid, 0)


if __name__ == "__main__":
    unittest.main()
