import contextlib
import io
import re
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import tasks  # noqa: E402

MAKEFILE = (ROOT / "Makefile").read_text(encoding="utf-8")
PHONY = {name for match in re.finditer(r"^\.PHONY:(.*)$", MAKEFILE, re.M) for name in match.group(1).split()}
TARGETS = set(re.findall(r"^([A-Za-z][A-Za-z0-9_-]*):", MAKEFILE, re.M))


def make(*args):
    return subprocess.run(["make", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


@unittest.skipUnless(shutil.which("make"), "GNU Make is not installed")
class MakefileTests(unittest.TestCase):
    def test_phony_matches_the_defined_targets(self):
        # A target that is not .PHONY is skipped when a file or folder of that name exists (e.g. ./venv).
        self.assertEqual(TARGETS - PHONY, set())
        self.assertEqual(PHONY - TARGETS, set())

    def test_help_lists_every_target(self):
        help_text = make("help").stdout
        missing = [t for t in sorted(TARGETS - {"help"}) if not re.search(rf"make {re.escape(t)}(\s|$)", help_text)]
        self.assertEqual(missing, [])

    def test_recipes_run_existing_scripts_with_valid_commands(self):
        parser = tasks.build_parser()
        for target in sorted(TARGETS - {"help"}):
            with self.subTest(target=target):
                result = make("-n", target)
                self.assertEqual(result.returncode, 0, result.stderr)
                for line in result.stdout.splitlines():
                    if line.lstrip().startswith("echo"):
                        continue
                    for path in re.findall(r"[\w.-]+(?:[\\/][\w.-]+)+\.(?:ps1|py)\b", line):
                        self.assertTrue((ROOT / path.replace("\\", "/")).exists(), f"{path} does not exist")
                    match = re.search(r"scripts/tasks\.py\s+(.+)$", line)
                    if match:
                        with contextlib.redirect_stderr(io.StringIO()):
                            try:
                                parser.parse_args(shlex.split(match.group(1)))
                            except SystemExit:
                                self.fail(f"invalid tasks.py command: {match.group(1)}")

    def test_unit_test_targets_point_at_existing_test_files(self):
        for target in ("test-launcher", "test-model-picker", "test-config-models"):
            with self.subTest(target=target):
                name = re.search(r"-p \"?(test_\w+\.py)", make("-n", target).stdout).group(1)
                self.assertTrue((ROOT / "tests" / name).exists())

    def test_prune_is_passed_to_update_config_models(self):
        self.assertIn("--prune", make("-n", "update-config-models", "PRUNE=1").stdout)
        self.assertNotIn("--prune", make("-n", "update-config-models").stdout)


if __name__ == "__main__":
    unittest.main()
