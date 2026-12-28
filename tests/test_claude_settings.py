import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import claude_settings
from helpers.proxy_common import ScriptError


class ClaudeSettingsTests(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, True)
        self.directory = directory
        self.path = directory / "settings.json"
        for patcher in (patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(directory)}),
                        patch.object(claude_settings, "parse_env_file", return_value={"LITELLM_MASTER_KEY": "key"})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_quietly(self, function, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            function(*args)
        return output.getvalue()

    def settings(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_enable_configures_proxy_keeps_other_settings_and_backs_up(self):
        self.path.write_text('{"theme": "dark"}', encoding="utf-8")

        self.run_quietly(claude_settings.enable)

        settings = self.settings()
        self.assertEqual(settings["theme"], "dark")
        self.assertEqual(settings["model"], claude_settings.CLAUDE_MODEL)
        self.assertEqual(settings["env"]["ANTHROPIC_AUTH_TOKEN"], "key")
        self.assertEqual(settings["env"]["ANTHROPIC_BASE_URL"], claude_settings.PROXY_URL)
        self.assertIn("$schema", settings)
        backups = list(self.directory.glob("settings.json.backup.*"))
        self.assertEqual([b.read_text(encoding="utf-8") for b in backups], ['{"theme": "dark"}'])

    def test_enable_requires_a_master_key(self):
        with patch.object(claude_settings, "parse_env_file", return_value={}):
            with self.assertRaisesRegex(ScriptError, "LITELLM_MASTER_KEY"):
                self.run_quietly(claude_settings.enable)

    def test_enable_trusts_the_proxy_certificate_only_when_tls_is_configured(self):
        with patch.object(claude_settings, "PROXY_TLS", False):
            self.run_quietly(claude_settings.enable)
        self.assertNotIn("NODE_EXTRA_CA_CERTS", self.settings()["env"])

        with patch.object(claude_settings, "PROXY_TLS", True), \
                patch.object(claude_settings, "PROXY_CERT_FILE", "C:/certs/proxy.crt"):
            self.run_quietly(claude_settings.enable)
        self.assertEqual(self.settings()["env"]["NODE_EXTRA_CA_CERTS"], "C:/certs/proxy.crt")

    def test_disable_removes_proxy_configuration_without_a_backup(self):
        self.path.write_text('{"env": {"A": "1"}, "model": "' + claude_settings.CLAUDE_MODEL + '", "theme": "dark"}', encoding="utf-8")

        self.run_quietly(claude_settings.disable)

        self.assertEqual(self.settings(), {"model": "opusplan", "theme": "dark"})
        self.assertEqual(len(list(self.directory.glob("settings.json.proxy_backup.*"))), 1)

    def test_disable_restores_the_latest_backup(self):
        self.path.write_text('{"proxy": true}', encoding="utf-8")
        old, new = (self.directory / f"settings.json.backup.{n}" for n in ("old", "new"))
        old.write_text('{"restored": "old"}', encoding="utf-8")
        new.write_text('{"restored": "new"}', encoding="utf-8")
        os.utime(old, (time.time() - 100, time.time() - 100))

        self.run_quietly(claude_settings.disable)

        self.assertEqual(self.settings(), {"restored": "new"})

    def test_global_hooks_are_installed_and_verified(self):
        self.run_quietly(claude_settings.install_hooks, True)

        for hook in claude_settings.REQUIRED_HOOKS:
            self.assertTrue((self.directory / "hooks" / hook).exists())
        hooks = self.settings()["hooks"]
        self.assertEqual([e["matcher"] for e in hooks["PreToolUse"]], ["Bash", "Glob"])
        self.assertEqual(hooks["PreToolUse"][0]["hooks"][0]["command"], "~/.claude/hooks/pre-bash-pwsh-script.sh")
        self.assertEqual([e["matcher"] for e in hooks["PostToolUse"]], ["Edit", "Write"])
        report = self.run_quietly(claude_settings.verify_hooks, True)
        self.assertIn("OK PreToolUse Bash hooks: 2 configured", report)
        self.assertNotIn("WARN", report)
        self.assertNotIn("ERROR", report)

    def test_project_hooks_reference_the_project_directory(self):
        self.run_quietly(claude_settings.install_hooks, False)
        command = self.settings()["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertEqual(command, '"$CLAUDE_PROJECT_DIR"/.claude/hooks/pre-bash-pwsh-script.sh')

    def test_invalid_settings_are_not_overwritten_by_hook_install(self):
        self.path.write_text("{invalid", encoding="utf-8")
        with self.assertRaisesRegex(ScriptError, "not valid JSON"):
            self.run_quietly(claude_settings.install_hooks, False)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{invalid")


if __name__ == "__main__":
    unittest.main()
