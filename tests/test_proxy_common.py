import contextlib
import http.server
import io
import os
import shutil
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from helpers import proxy_common
from helpers.cleanup_logs import cleanup_logs
from helpers.proxy_common import ScriptError


class RequestTests(unittest.TestCase):
    def serve(self, status, body):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}/"

    def test_request_status_returns_the_status_and_body_of_error_responses(self):
        url = self.serve(503, b'{"db": "disconnected"}')
        self.assertEqual(proxy_common.request_status(url, local=True), (503, b'{"db": "disconnected"}'))

    def test_request_raises_for_error_responses_with_the_body(self):
        url = self.serve(401, b"bad key")
        with self.assertRaisesRegex(ScriptError, "HTTP 401.*bad key"):
            proxy_common.request(url, local=True)

    def test_request_returns_the_body_of_successful_responses(self):
        self.assertEqual(proxy_common.request(self.serve(200, b"ok"), local=True), b"ok")

    def test_unreachable_servers_raise(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        url = f"http://127.0.0.1:{server.server_port}/"
        server.server_close()
        with self.assertRaisesRegex(ScriptError, "failed"):
            proxy_common.request_status(url, local=True, timeout=2)


class EnvFileTests(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, True)
        self.path = directory / ".env"

    def test_parse_handles_quotes_comments_and_whitespace(self):
        self.path.write_text('A=1\n# B=2\n  C = "three" \nD=\'four\'\nbad line\n', encoding="utf-8")
        self.assertEqual(proxy_common.parse_env_file(self.path), {"A": "1", "C": "three", "D": "four"})

    def test_parse_reports_a_missing_file(self):
        with self.assertRaisesRegex(ScriptError, "make setup"):
            proxy_common.parse_env_file(self.path)

    def test_set_replaces_commented_and_active_values_or_appends(self):
        self.path.write_bytes(b"A=1\r\n# DATABASE_URL=old\r\n")
        proxy_common.set_env_value("DATABASE_URL", "new", self.path)
        proxy_common.set_env_value("A", "2", self.path)
        proxy_common.set_env_value("B", "3", self.path)
        self.assertEqual(self.path.read_bytes(), b"A=2\r\nDATABASE_URL=new\r\nB=3\r\n")

    def test_disable_comments_out_only_matching_values(self):
        self.path.write_text("DATABASE_URL=x\nOTHER=1\n", encoding="utf-8")
        self.assertTrue(proxy_common.disable_env_value("DATABASE_URL", self.path))
        self.assertFalse(proxy_common.disable_env_value("MISSING", self.path))
        self.assertEqual(self.path.read_text(encoding="utf-8"), "# DATABASE_URL=x\nOTHER=1\n")


class WriteTextSafelyTests(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, True)
        self.directory = directory
        self.path = directory / "file.txt"

    def test_previous_content_moves_to_the_backup(self):
        self.path.write_bytes(b"old\r\n")
        backup = self.directory / "file.txt.bak"
        proxy_common.write_text_safely(self.path, "new\n", backup=backup)
        self.assertEqual(self.path.read_bytes(), b"new\n")
        self.assertEqual(backup.read_bytes(), b"old\r\n")
        self.assertEqual([p.name for p in self.directory.iterdir()].count("file.txt"), 1)
        self.assertEqual(len(list(self.directory.glob("*.tmp"))), 0)

    def test_concurrent_changes_are_detected(self):
        self.path.write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ScriptError, "changed during the update"):
            proxy_common.write_text_safely(self.path, "new", backup=self.directory / "b", expected_original="original")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "changed")
        self.assertEqual(len(list(self.directory.glob("*.tmp"))), 0)


class CleanupLogsTests(unittest.TestCase):
    def test_only_old_proxy_logs_are_removed(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, True)
        now = datetime.now()
        files = {"ClaudeCodeProxy_old.out.log": 10, "ClaudeCodeProxy_old.err.log": 8,
                 "ClaudeCodeProxy_new.out.log": 1, "notes.log": 30}
        for name, age_days in files.items():
            path = directory / name
            path.write_text("x", encoding="utf-8")
            stamp = (now - timedelta(days=age_days)).timestamp()
            os.utime(path, (stamp, stamp))

        with contextlib.redirect_stdout(io.StringIO()):
            removed = cleanup_logs(directory, now=now)

        self.assertEqual(sorted(p.name for p in removed), ["ClaudeCodeProxy_old.err.log", "ClaudeCodeProxy_old.out.log"])
        self.assertEqual(sorted(p.name for p in directory.iterdir()), ["ClaudeCodeProxy_new.out.log", "notes.log"])

    def test_missing_directory_is_not_an_error(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cleanup_logs(Path(tempfile.gettempdir()) / "does-not-exist-logs"), [])


if __name__ == "__main__":
    unittest.main()
