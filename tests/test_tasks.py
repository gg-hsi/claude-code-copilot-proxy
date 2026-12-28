import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import tasks  # noqa: E402


class HealthCommandTests(unittest.TestCase):
    def run_health(self, target):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = tasks.health(type("Args", (), {"target": target})())
        return code, output.getvalue().strip()

    def test_proxy_checks_the_liveness_endpoint(self):
        with patch.object(tasks, "request") as request:
            self.assertEqual(self.run_health("proxy"), (0, ""))
        self.assertTrue(request.call_args.args[0].endswith("/health/liveness"))
        with patch.object(tasks, "request", side_effect=tasks.ScriptError("down")):
            self.assertEqual(self.run_health("proxy"), (1, ""))

    def test_proxy_database_prints_the_state_and_succeeds_only_when_connected(self):
        for state, code in (("connected", 0), ("not-configured", 1), ("disconnected", 1), ("unreachable", 1)):
            with self.subTest(state=state), patch.object(tasks.db_tools, "proxy_database_state", return_value=state):
                self.assertEqual(self.run_health("proxy-database"), (code, state))


class StartCommandTests(unittest.TestCase):
    def test_start_loads_env_before_launching_litellm(self):
        with patch.object(tasks, "load_env_file") as load, \
                patch.object(tasks, "venv_python", return_value=Path("venv/Scripts/python.exe")), \
                patch.object(tasks, "proxy_server_args", return_value=[]), \
                patch.object(tasks.subprocess, "run", return_value=MagicMock(returncode=0)) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(tasks.start(None), 0)
        load.assert_called_once()
        run.assert_called_once()


class VenvTests(unittest.TestCase):
    def run_task(self, function, env_exists=False):
        calls = []
        env_file = MagicMock()
        env_file.exists.return_value = env_exists
        with patch.object(tasks, "run_checked", side_effect=lambda args, **kw: calls.append([str(a) for a in args])), \
                patch.object(tasks, "venv_python", return_value=Path("venv/Scripts/python.exe")), \
                patch.object(tasks, "ENV_FILE", env_file), \
                patch.object(tasks.db_tools, "prisma_generate") as prisma, \
                patch.object(tasks.db_tools, "ensure_database_credentials") as credentials, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(function(None), 0)
        return calls, prisma, credentials

    def test_venv_creates_the_environment_then_installs_the_project(self):
        calls, prisma, _ = self.run_task(tasks.venv)
        self.assertEqual(calls, [[sys.executable, "-m", "venv", "venv"],
                                 [str(Path("venv/Scripts/python.exe")), "-m", "pip", "install", "-e", "."]])
        prisma.assert_not_called()

    def test_setup_adds_prisma_and_env_generation_to_the_venv_steps(self):
        calls, prisma, credentials = self.run_task(tasks.setup)
        self.assertEqual([c[1:] for c in calls], [["-m", "venv", "venv"], ["-m", "pip", "install", "-e", "."],
                                                   ["generate_env.py"]])
        prisma.assert_called_once()
        credentials.assert_called_once()

    def test_setup_keeps_an_existing_env_file(self):
        calls, _, _ = self.run_task(tasks.setup, env_exists=True)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
