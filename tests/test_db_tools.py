import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

from helpers import db_tools
from helpers.proxy_common import ScriptError


def reply(status, payload):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return patch.object(db_tools, "request_status", return_value=(status, body))


class CredentialTests(unittest.TestCase):
    def test_adds_only_the_credentials_that_are_missing(self):
        present = {"POSTGRES_USER": "u", "POSTGRES_DB": "d", "REDIS_PASSWORD": "r"}
        with patch.dict(os.environ, present), patch.object(db_tools, "load_env_file"), \
                patch.object(db_tools, "set_env_value") as set_value, contextlib.redirect_stdout(io.StringIO()):
            os.environ.pop("POSTGRES_PASSWORD", None)
            db_tools.ensure_database_credentials()
        set_value.assert_called_once()
        name, value = set_value.call_args.args
        self.assertEqual(name, "POSTGRES_PASSWORD")
        self.assertEqual(len(value), 48)


class ProxyDatabaseStateTests(unittest.TestCase):
    def test_reports_each_state_the_proxy_can_return(self):
        cases = [
            (200, {"status": "healthy", "db": "connected"}, "connected"),
            (503, {"status": "healthy", "db": "disconnected"}, "disconnected"),
            (503, {"status": "healthy", "db": "stalled"}, "stalled"),
            (200, {"status": "healthy", "db": "Not connected"}, "not-configured"),
            (503, {"status": "shutting_down"}, "shutting-down"),
            (200, {"status": "healthy", "db": "something-new"}, "unknown"),
            (200, {"status": "healthy"}, "unknown"),
            (200, [1, 2], "unknown"),
            (200, b"<html>not json</html>", "unknown"),
        ]
        for status, payload, expected in cases:
            with self.subTest(payload=payload), reply(status, payload):
                self.assertEqual(db_tools.proxy_database_state(), expected)

    def test_unreachable_proxy(self):
        with patch.object(db_tools, "request_status", side_effect=ScriptError("refused")):
            self.assertEqual(db_tools.proxy_database_state(), "unreachable")

    def test_uses_the_unauthenticated_readiness_endpoint_without_a_key(self):
        with reply(200, {"db": "connected"}) as request_status:
            db_tools.proxy_database_state()
        (url,), kwargs = request_status.call_args
        self.assertTrue(url.endswith("/health/readiness"))
        self.assertNotIn("headers", kwargs)
        self.assertTrue(kwargs["local"])


if __name__ == "__main__":
    unittest.main()
