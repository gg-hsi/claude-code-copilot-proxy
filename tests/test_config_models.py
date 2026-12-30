import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import copilot_models
from helpers.proxy_common import ScriptError

try:
    import yaml
except ImportError:
    yaml = None

ALPHA = ["- litellm_params:", "    api_base: https://custom.example", "    model: github_copilot/alpha",
         "  model_name: alpha"]
RETIRED = ["- litellm_params:", "    model: github_copilot/retired", "  model_name: retired"]
NVIDIA_OLD = ["- litellm_params:", "    model: nvidia_nim/nvidia/old", "  model_name: nvidia/old"]


def config_text(eol, models):
    lines = ["general_settings:", "  trusted_proxy_ranges: []", "model_list:", *models, "router_settings:",
             "  num_retries: 2", "  redis_password: test-secret", "  routing_strategy: simple-shuffle"]
    return eol.join(lines) + eol


class ConfigModelsTests(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, True)
        self.directory = directory
        self.path = directory / "copilot-config.yaml"

    def write(self, text):
        self.path.write_bytes(text.encode("utf-8"))

    def read(self):
        return self.path.read_bytes().decode("utf-8")

    def backups(self):
        return list(self.directory.glob("copilot-config.yaml.modelconfig_backup.*"))

    def assert_models(self, expected):
        if yaml:
            names = [m["model_name"] for m in yaml.safe_load(self.read())["model_list"]]
            self.assertEqual(names, expected)

    def test_adds_models_inside_model_list_and_keeps_everything_else(self):
        original = config_text("\r\n", ALPHA + RETIRED)
        self.write(original)

        result = copilot_models.update_config(["alpha", "beta", "gamma"], config_path=self.path)

        updated = self.read()
        self.assertEqual(result.added, ["beta", "gamma"])
        self.assertEqual(result.stale, ["retired"])
        self.assertNotRegex(updated, r"(?<!\r)\n")
        self.assertLess(updated.index("model_name: gamma"), updated.index("router_settings:"))
        self.assertIn("\r\n".join(ALPHA), updated)
        self.assertIn("\r\n".join(RETIRED), updated)
        self.assertEqual(updated[updated.index("router_settings:"):], original[original.index("router_settings:"):])
        self.assert_models(["alpha", "retired", "beta", "gamma"])
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(result.backup.read_bytes().decode("utf-8"), original)

    def test_second_run_changes_nothing_and_creates_no_backup(self):
        self.write(config_text("\n", ALPHA))
        copilot_models.update_config(["alpha", "beta"], config_path=self.path)
        after_first = self.read()

        result = copilot_models.update_config(["alpha", "beta"], config_path=self.path)

        self.assertFalse(result.changed)
        self.assertEqual(self.read(), after_first)
        self.assertEqual(len(self.backups()), 1)

    def test_prune_removes_only_unlisted_models(self):
        original = config_text("\r\n", ALPHA + RETIRED)
        self.write(original)

        result = copilot_models.update_config(["alpha", "beta"], prune=True, config_path=self.path)

        updated = self.read()
        self.assertEqual(result.removed, ["retired"])
        self.assertNotIn("retired", updated)
        self.assertIn("\r\n".join(ALPHA), updated)
        self.assertEqual(updated[updated.index("router_settings:"):], original[original.index("router_settings:"):])
        self.assert_models(["alpha", "beta"])

    def test_lf_line_endings_are_preserved(self):
        self.write(config_text("\n", ALPHA))
        copilot_models.update_config(["alpha", "delta"], config_path=self.path)
        self.assertNotIn("\r", self.read())

    def test_failures_leave_the_config_unchanged(self):
        original = config_text("\n", ALPHA)
        self.write(original)
        with self.assertRaisesRegex(ScriptError, "not safe to write"):
            copilot_models.update_config(["valid", "bad:id"], config_path=self.path)
        self.write("general_settings: {}\n")
        with self.assertRaisesRegex(ScriptError, "model_list was not found"):
            copilot_models.update_config(["valid"], config_path=self.path)
        self.assertEqual(self.read(), "general_settings: {}\n")
        self.assertEqual(self.backups(), [])

    def test_empty_model_list_is_rejected(self):
        with self.assertRaisesRegex(ScriptError, "No GitHub Copilot chat models"):
            copilot_models.model_ids([])

    def test_discovery_failure_is_reported(self):
        with patch.object(copilot_models, "read_token", return_value="token"), \
                patch.object(copilot_models, "request", side_effect=ScriptError("Simulated discovery failure")):
            with self.assertRaisesRegex(ScriptError, "Simulated discovery failure"):
                copilot_models.fetch_models()

    def test_only_enabled_chat_models_are_fetched_when_requested(self):
        data = {"data": [
            {"id": "a", "capabilities": {"type": "chat"}, "policy": {"state": "enabled"}},
            {"id": "b", "capabilities": {"type": "chat"}, "policy": {"state": "unconfigured"}},
            {"id": "c", "capabilities": {"type": "chat"}},
            {"id": "d", "capabilities": {"type": "embeddings"}},
        ]}
        import json
        with patch.object(copilot_models, "read_token", return_value="token"), \
                patch.object(copilot_models, "request", return_value=json.dumps(data).encode()):
            self.assertEqual(copilot_models.model_ids(copilot_models.fetch_models()), ["a", "b", "c"])
            self.assertEqual(copilot_models.model_ids(copilot_models.fetch_models(enabled_only=True)), ["a", "c"])

    def test_nvidia_models_are_added_in_their_own_format(self):
        self.write(config_text("\n", ALPHA))

        result = copilot_models.update_config(["alpha"], config_path=self.path, nvidia_ids=["nvidia/nemo-x"])

        updated = self.read()
        self.assertEqual(result.added, ["nvidia/nemo-x"])
        self.assertIn("- litellm_params:\n    model: nvidia_nim/nvidia/nemo-x\n  model_name: nvidia/nemo-x\n", updated)
        self.assert_models(["alpha", "nvidia/nemo-x"])

    def test_prune_only_touches_the_provider_being_synced(self):
        self.write(config_text("\n", ALPHA + RETIRED + NVIDIA_OLD))

        result = copilot_models.update_config(["alpha"], prune=True, config_path=self.path)
        self.assertEqual(result.removed, ["retired"])
        self.assert_models(["alpha", "nvidia/old"])

        result = copilot_models.update_config(["alpha"], prune=True, config_path=self.path, nvidia_ids=["nvidia/new"])
        self.assertEqual(result.removed, ["nvidia/old"])
        self.assert_models(["alpha", "nvidia/new"])

    def test_nvidia_discovery_skips_non_chat_models_and_needs_a_key(self):
        data = {"data": [{"id": "nvidia/nemotron-3-ultra-550b-a55b"}, {"id": "nvidia/embed-qa-4"},
                         {"id": "nvidia/llama-3.1-nemotron-safety-guard-8b-v3"}, {"id": "google/gemma-3-4b-it"}]}
        with patch.object(copilot_models, "load_env_file", return_value={"NVIDIA_NIM_API_KEY": "key"}), \
                patch.object(copilot_models, "request", return_value=json.dumps(data).encode()) as request:
            self.assertEqual(copilot_models.fetch_nvidia_models(),
                             ["nvidia/nemotron-3-ultra-550b-a55b", "google/gemma-3-4b-it"])
            self.assertEqual(request.call_args.kwargs["headers"], {"Authorization": "Bearer key"})

        only_embeddings = json.dumps({"data": [{"id": "nvidia/embed-qa-4"}]}).encode()
        with patch.object(copilot_models, "load_env_file", return_value={"NVIDIA_NIM_API_KEY": "key"}), \
                patch.object(copilot_models, "request", return_value=only_embeddings):
            with self.assertRaisesRegex(ScriptError, "no chat models"):
                copilot_models.fetch_nvidia_models()

        with patch.object(copilot_models, "load_env_file", return_value={}), \
                patch.object(copilot_models, "request") as request:
            self.assertIsNone(copilot_models.fetch_nvidia_models())
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
