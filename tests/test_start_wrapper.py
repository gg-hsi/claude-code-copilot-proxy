"""The default Podman machine lookup of src/scripts/pwsh/make-start-wrapper.ps1."""

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "src" / "scripts" / "pwsh" / "make-start-wrapper.ps1"


def start_arguments(*listed):
    """Arguments the script would pass to podman when 'podman machine list' prints these lines.

    Runs the script's own two lines against a fake podman.
    """
    lines = [line.strip() for line in SCRIPT.read_text(encoding="utf-8").splitlines()]
    code = [next(line for line in lines if line.startswith(start)) for start in ("$machine = ", "$startArgs = ")]
    output = ", ".join(f"'{name}'" for name in listed)
    command = f"function podman {{ {output} }}; {code[0]}; {code[1]}; $startArgs -join ' '"
    result = subprocess.run(["pwsh", "-NoProfile", "-Command", command], capture_output=True, text=True,
                            check=True)
    return result.stdout.strip()


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 is not installed")
class DefaultMachineTests(unittest.TestCase):
    # The list has one line per machine, empty for every machine that is not the default.
    def test_default_machine_listed_first(self):
        self.assertEqual(start_arguments("hyper-v*", ""), "machine start hyper-v")

    def test_default_machine_listed_after_another(self):
        self.assertEqual(start_arguments("", "hyper-v*"), "machine start hyper-v")

    def test_no_default_machine(self):
        self.assertEqual(start_arguments("", ""), "machine start")


if __name__ == "__main__":
    unittest.main()
