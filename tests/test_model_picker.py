import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import copilot_models
from helpers.proxy_common import ScriptError

ORIGINAL = """{
  "model": "current",
  "env": { "ANTHROPIC_AUTH_TOKEN": "test-key", "timestamp": "2025-03-04T05:06:07Z" },
  "largeNumber": 123456789012345678901234567890,
  "hooks": { "test": ["preserved"] },
  "modelPicker": {
    "replaceBuiltInOptions": false,
    "custom": "preserved",
    "options": [
      { "model": "alpha", "label": "Favorite", "description": "Custom description", "behavesAs": "known-model" },
      { "model": "retired", "label": "Retired" }
    ]
  }
}
"""


def acl_dump(path):
    output = subprocess.run(["icacls", str(path)], capture_output=True, text=True).stdout
    return [line.replace(str(path), "").strip() for line in output.splitlines() if line.strip()
            and not line.startswith("Successfully")]


class ModelPickerTests(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, True)
        self.directory = directory
        self.path = directory / "settings.json"
        patcher = patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(directory)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, text):
        self.path.write_bytes(text.encode("utf-8"))

    def read(self):
        return self.path.read_bytes().decode("utf-8")

    def backups(self):
        return list(self.directory.glob("settings.json.modelpicker_backup.*"))

    def test_updates_picker_and_preserves_other_settings(self):
        self.write(ORIGINAL)

        result = copilot_models.update_picker(["alpha", "beta"])

        before, after = json.loads(ORIGINAL), json.loads(self.read())
        for key in ("model", "env", "largeNumber", "hooks"):
            self.assertEqual(after[key], before[key])
        self.assertEqual(self.read().count("123456789012345678901234567890"), 1)
        picker = after["modelPicker"]
        self.assertIs(picker["replaceBuiltInOptions"], False)
        self.assertEqual(picker["custom"], "preserved")
        self.assertEqual(picker["options"], [before["modelPicker"]["options"][0], {"model": "beta", "label": "beta"}])
        self.assertEqual(result.removed, ["retired"])
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(result.backup.read_bytes().decode("utf-8"), ORIGINAL)

    def test_copilot_labels_replace_only_default_labels(self):
        self.write('{"modelPicker":{"options":[{"model":"alpha","label":"alpha"},{"model":"beta","label":"Mine"},'
                   '{"model":"delta","label":"delta (copilot)"}]}}')

        copilot_models.update_picker(["alpha", "beta", "gamma", "delta"],
                                     {"alpha": "copilot/alpha", "beta": "copilot/beta", "gamma": "copilot/gamma",
                                      "delta": "copilot/delta"})

        options = json.loads(self.read())["modelPicker"]["options"]
        self.assertEqual(options, [{"model": "alpha", "label": "copilot/alpha"}, {"model": "beta", "label": "Mine"},
                                   {"model": "gamma", "label": "copilot/gamma"},
                                   {"model": "delta", "label": "copilot/delta"}])

    def test_second_run_changes_nothing_and_creates_no_backup(self):
        self.write(ORIGINAL)
        copilot_models.update_picker(["alpha", "beta"])
        after_first = self.read()

        result = copilot_models.update_picker(["alpha", "beta"])

        self.assertFalse(result.changed)
        self.assertEqual(self.read(), after_first)
        self.assertEqual(len(self.backups()), 1)

    def test_new_settings_file_replaces_built_in_options(self):
        copilot_models.update_picker(["single"])
        picker = json.loads(self.read())["modelPicker"]
        self.assertIs(picker["replaceBuiltInOptions"], True)
        self.assertEqual(picker["options"], [{"model": "single", "label": "single"}])

    def test_missing_replace_preference_is_not_added(self):
        self.write('{"modelPicker":{"custom":"preserved","options":[]}}')
        copilot_models.update_picker(["valid"])
        picker = json.loads(self.read())["modelPicker"]
        self.assertNotIn("replaceBuiltInOptions", picker)
        self.assertEqual(picker["custom"], "preserved")

    def test_invalid_settings_are_rejected_without_changes(self):
        cases = {"{invalid": "not valid JSON", "[]": "must contain a JSON object",
                 '{"modelPicker":42}': "modelPicker must be a JSON object",
                 '{"modelPicker":{"options":{}}}': "modelPicker.options must be a JSON array"}
        for text, message in cases.items():
            with self.subTest(text=text):
                self.write(text)
                with self.assertRaisesRegex(ScriptError, message):
                    copilot_models.update_picker(["valid"])
                self.assertEqual(self.read(), text)
        self.assertEqual(self.backups(), [])

    @unittest.skipUnless(sys.platform == "win32", "Windows ACLs")
    def test_file_permissions_are_preserved(self):
        self.write(ORIGINAL)
        subprocess.run(["icacls", str(self.path), "/grant", "*S-1-1-0:(R)"], capture_output=True, check=True)
        before = acl_dump(self.path)

        result = copilot_models.update_picker(["alpha", "beta"])

        self.assertEqual(acl_dump(self.path), before)
        self.assertEqual(acl_dump(result.backup), before)


if __name__ == "__main__":
    unittest.main()
