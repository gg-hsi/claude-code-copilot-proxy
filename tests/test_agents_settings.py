import copy
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
SETTINGS = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8-sig"))["permissions"]
SHELLS = ("Bash", "PowerShell")

# The "Ask first" bullets. The paragraph after them has backticked text that is not a command.
ASK_SECTION = re.search(r"^## Ask first\n(.*?)^When a step needs approval", AGENTS, re.M | re.S).group(1)


def command_name(text):
    """'make start *' -> 'make start', 'podman *' -> 'podman', 'git commit *' -> 'git commit'."""
    match = re.match(r"(make [\w-]+|podman|git [\w-]+)", text)
    return match.group(1) if match else None


def documented_command(token):
    """Command named by a backticked token in AGENTS.md. A bare target such as `start` means `make start`."""
    command = command_name(token)
    if command:
        return command
    if re.fullmatch(r"[\w-]+\*?", token):
        return "make " + token.rstrip("*")
    return None


def settings_commands(entries, shell):
    commands = set()
    for entry in entries:
        match = re.fullmatch(r"(Bash|PowerShell)\((.*)\)", entry)
        if match and match.group(1) == shell:
            commands.add(command_name(match.group(2)) or entry)
    return commands


ASKED = {documented_command(t) for t in re.findall(r"`([^`]+)`", ASK_SECTION)} - {None}


class AgentsSettingsTests(unittest.TestCase):
    def test_ask_list_matches_the_ask_first_section(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertEqual(settings_commands(SETTINGS["ask"], shell), ASKED)

    def test_ask_first_commands_are_not_allowed(self):
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertEqual(settings_commands(SETTINGS["allow"], shell) & ASKED, set())

    def test_allowed_and_denied_commands_are_documented(self):
        for key in ("allow", "deny"):
            for shell in SHELLS:
                for command in settings_commands(SETTINGS[key], shell):
                    with self.subTest(list=key, shell=shell, command=command):
                        self.assertRegex(AGENTS, rf"{re.escape(command)}(?![\w-])")

    def test_both_shells_list_the_same_commands(self):
        for key in ("allow", "ask", "deny"):
            with self.subTest(list=key):
                self.assertEqual(settings_commands(SETTINGS[key], "Bash"),
                                 settings_commands(SETTINGS[key], "PowerShell"))


if __name__ == "__main__":
    unittest.main()
