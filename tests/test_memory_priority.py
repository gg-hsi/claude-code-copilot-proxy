"""Kill order when the Podman VM runs out of memory (services/README.md, "Memory and kill order")."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ROOT / "services" / "docker-compose"
OVERRIDE = "rebuild-test.override.yml"


def rebuild_code():
    """proxy-rebuild.ps1 without its help block, which also describes the check."""
    script = ROOT / "src" / "scripts" / "pwsh" / "proxy-rebuild.ps1"
    return script.read_text(encoding="utf-8").split("#>", 1)[1]


class MemoryPriorityTests(unittest.TestCase):
    def test_every_test_stack_service_is_killed_at_650(self):
        override = (COMPOSE / OVERRIDE).read_text(encoding="utf-8")
        values = dict(re.findall(r"^  (\w+):\n    oom_score_adj: (-?\d+)$", override, re.M))
        self.assertEqual(values, {"postgres": "650", "redis": "650", "proxy": "650"})

    def test_live_compose_file_sets_no_value(self):
        # Adding one would recreate the live containers on the next 'up'.
        self.assertNotIn("oom_score_adj", (COMPOSE / "docker-compose.yml").read_text(encoding="utf-8"))

    def test_only_the_test_stack_is_started_with_the_override(self):
        lines = [line.strip() for line in rebuild_code().splitlines() if OVERRIDE in line]
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0], r"^Invoke-ProxyCompose -f \S+ -p \$testProject up -d proxy$")

    def test_memory_is_checked_before_the_build(self):
        code = rebuild_code()
        self.assertIn("MemAvailable:", code)
        self.assertLess(code.index("MemAvailable:"), code.index("Invoke-ProxyCompose build proxy"))


if __name__ == "__main__":
    unittest.main()
