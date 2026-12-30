# Agent guide

For every coding agent in this repository. Background, architecture and the list of Makefile
targets are in `CLAUDE.md`. This file says how to make and verify a change without asking.

**Work unattended:** make the change, run the checks for what you changed, fix what fails, and
report. Ask only for the actions under "Ask first".

A direct instruction in the current task overrides this file. It counts as approval for the action it
names, including the actions under "Ask first". The "Never" rules stand unless the user names them in
that instruction.

## The proxy on this machine is live

The `copilot-proxy` containers serve the user's Claude Code sessions on port 4444, possibly the one
you are running in. Stopping or restarting them cuts that connection.

## Checks

After editing, run `make check` from the repository root, without asking. It runs the unit tests,
parses the PowerShell scripts, validates the proxy's Compose file and parses `copilot-config.yaml`.
It starts no containers. It does not test what a PowerShell script does, and changes under
`services/proxy/` have no safe runtime check (see "Ask first").

If a check fails for a reason unrelated to your change (a pre-existing failure, or an environment
problem such as a missing PowerShell or venv), do not modify unrelated tests or code. Setup targets
such as `make venv` are fine. If it is cheap, confirm that the same check also fails on the unchanged
baseline, without stashing or reverting the user's uncommitted changes. Report it under what was not
verified.

While iterating, `make test-launcher`, `make test-model-picker` and `make test-config-models` run one
area. The unit tests mock the network and use temporary settings folders. If an import fails, run
`make venv`, then `make test-scripts PYTHON=venv\Scripts\python.exe`.

Also safe at any time: `make help`, `make proxy-status`, `make task-status`, and `make test` (sends
one real request through the running proxy; it does not exercise uncommitted changes to the image).

`.claude/settings.json` allows these commands for Claude Code without a prompt, and prompts for or
blocks the ones below. Keep it in step with this file.

## Ask first

- `make proxy-rebuild`, `proxy-rollback`, `proxy-restart`, `task-start`, `task-stop`, `task-restart`, `install-task`,
  `uninstall-task`, `copilot-login`, `start`, `stop`.
- Any `podman` command that creates, stops or removes containers, images or volumes. This includes a
  second "test" copy of the stack: on 2026-12-28, while one was running, the live proxy lost its
  database connection and then restarted. The kernel killed the live LiteLLM at 13:22 that day, with
  that copy running, because the Podman VM ran out of memory. Whether low memory also caused the
  lost connection is not confirmed. `make proxy-rebuild` starts such a copy too.
- `make claude-enable`, `claude-disable`, `update-model-picker`, `install-hooks*` (they change Claude
  Code settings).
- `make update-config-models PRUNE=1` (removes models). Without `PRUNE=1`, it is safe to run without
  asking only when the task is to update models; for any other task, treat it as "Ask first".
- `git commit`, `git push`.

When a step needs approval, finish everything else first, then ask once. Give the exact commands,
what each one changes, and whether it interrupts the proxy.

A change to `copilot-config.yaml` applies only after a proxy restart. Say so instead of restarting.

## Never

- Print `.env`, `~/.claude/settings.json`, `copilot-config.yaml.modelconfig_backup.*`, or the output
  of `podman compose config` or `podman inspect` without a `--format` that leaves out the
  environment. `make claude-status` prints the settings file, so do not run it either.
- Run `down -v` on the `copilot-proxy` project (deletes its database and Copilot login).
- Delete, skip or weaken a test to get a pass.

## Rules for changes

- Fix a bug in `scripts/` or `src/helpers/` together with a test in `tests/` that fails without the
  fix.
- A new Makefile target needs a `.PHONY` entry and a line in `make help` (`tests/test_makefile.py`
  checks both). Add it to `CLAUDE.md` and `.claude/skills/make/SKILL.md` too.
- Task or container behavior changes: update `services/README.md`.
- Keep `copilot-config.yaml` CRLF and `*.sh` LF.
- No em-dash characters in `.ps1` files.

## Report

State what changed, which checks ran and their result, what was not verified, and which commands
the user still has to run.
