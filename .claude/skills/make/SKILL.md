---
name: make
description: Execute Makefile commands for the Claude Code GitHub Copilot proxy setup
user-invocable: true
allowed-tools:
  - Bash
  - PowerShell
  - Read
---

# /make — Make Commands

Execute Makefile commands for the Claude Code over GitHub Copilot proxy setup.

## Usage

`/make [action]`

## Available Actions

- `venv` - Create the local Python venv and install the dependencies
- `setup` - Initial setup (venv, dependencies, Prisma client, .env)
- `install-claude` - Install Claude Code desktop application
- `start` - Start the proxy server manually
- `stop` - Stop the proxy server
- `test` - Test proxy connection
- `test-scripts` - Run the Python unit tests
- `check` - Unit tests plus script, Compose file and config checks
- `status` - Check Claude Code configuration (run `make claude-status` yourself; it prints secrets, so Claude is blocked from it)
- `enable` - Configure Claude Code to use local proxy
- `disable` - Restore original Claude Code settings
- `list-models` - List all GitHub Copilot models
- `list-models-enabled` - List only enabled models
- `update-model-picker` - Update copilot-config.yaml, then the Claude Code model picker, then run the model tests
- `update-config-models` - Add listed Copilot models to copilot-config.yaml (`PRUNE=1` removes unlisted)
- `install-hooks` - Install PowerShell hooks for this project
- `install-hooks-global` - Install hooks globally for all projects
- `verify-hooks` - Verify hooks installation
- `install-task` - Install Windows Scheduled Task (auto-start on login)
- `task-start` - Start the scheduled task
- `task-stop` - Stop the scheduled task
- `task-restart` - Restart the scheduled task
- `proxy-restart` - Restart the proxy container only
- `task-status` - Check task status and health
- `uninstall-task` - Remove scheduled task
- `logs` - View today's logs
- `help` - Show this help

## Instructions

When invoked with an action argument (e.g., `/make start`), execute the corresponding Make command from the project directory.

**Project Detection:**
1. Check if current directory contains `copilot-config.yaml` (project root)
2. If not found, ask the user for the project path

**Execution Steps:**
1. Navigate to project directory
2. Run the appropriate `make` command using Bash tool
3. Display the output to the user
4. If command fails, show error and suggest troubleshooting

**Make Command Mapping:**
- `venv` → `make venv`
- `setup` → `make setup`
- `install-claude` → `make install-claude`
- `start` → `make start`
- `stop` → `make stop`
- `test` → `make test`
- `test-scripts` → `make test-scripts`
- `check` → `make check`
- `status` → tell the user to run `make claude-status` in their own terminal
- `enable` → `make claude-enable`
- `disable` → `make claude-disable`
- `list-models` → `make list-models`
- `list-models-enabled` → `make list-models-enabled`
- `update-model-picker` → `make update-model-picker`
- `update-config-models` → `make update-config-models` (`make update-config-models PRUNE=1` to prune)
- `install-hooks` → `make install-hooks`
- `install-hooks-global` → `make install-hooks-global`
- `verify-hooks` → `make verify-hooks`
- `install-task` → `make install-task`
- `task-start` → `make task-start`
- `task-stop` → `make task-stop`
- `task-restart` → `make task-restart`
- `proxy-restart` → `make proxy-restart`
- `task-status` → `make task-status`
- `uninstall-task` → `make uninstall-task`

**Special Actions:**

**logs**: View today's proxy logs
```powershell
Get-Content services/logs/ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Tail 20
```

**help**: Display this help message with all available actions

**Troubleshooting:**
- If `make` command not found, suggest installing GNU Make or using `python scripts/tasks.py <command>` directly
- If project not found, show expected directory structure
- If port 4444 conflict, suggest stopping manual proxy or task first
- For authentication issues, suggest running `make start` manually once to authenticate

**Notes:**
- The scheduled task is preferred for always-on usage
- Manual start is better for development/testing
- Task and manual start cannot run simultaneously (port conflict)
- Logs rotate daily and are stored in `services/logs/`
