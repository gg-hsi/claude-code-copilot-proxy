# Simplified Makefile for Claude Code over GitHub Copilot model endpoints

.PHONY: help venv venv-activate setup install-claude start stop test check test-scripts test-launcher test-model-picker test-config-models claude-enable claude-disable claude-status list-models list-models-enabled update-model-picker update-config-models add-models install-task uninstall-task task-start task-stop task-restart task-status proxy-status copilot-login proxy-rebuild proxy-rollback install-hooks install-hooks-global verify-hooks verify-hooks-global cleanup-logs db-start db-stop db-restart db-status db-logs db-backup db-restore db-reset db-shell db-enable db-disable

PYTHON ?= python
TASKS = $(PYTHON) scripts/tasks.py
# Lets the scripts and tests import the modules under src/ (helpers)
export PYTHONPATH := $(CURDIR)/src
PWSH_FILE = pwsh -NoProfile -ExecutionPolicy Bypass -File

# Default target
help:
	@echo "Setup:"
	@echo "  make venv          - Create the local Python venv (./venv) and install the dependencies"
	@echo "  make venv-activate - Show how to activate the venv in your terminal"
	@echo "  make setup         - venv + Prisma client + .env (first-time setup)"
	@echo "  make install-claude - Install Claude Code via npm"
	@echo ""
	@echo "Proxy:"
	@echo "  make start         - Start LiteLLM proxy server"
	@echo "  make stop          - Stop the proxy started by make start"
	@echo "  make test          - Test the proxy connection"
	@echo "  make cleanup-logs  - Remove proxy log files older than 7 days"
	@echo ""
	@echo "Claude Code configuration:"
	@echo "  make claude-enable  - Configure Claude Code to use local proxy"
	@echo "  make claude-status  - Show current Claude Code configuration"
	@echo "  make claude-disable - Restore Claude Code to default settings"
	@echo ""
	@echo "Models:"
	@echo "  make list-models        - List all GitHub Copilot models"
	@echo "  make list-models-enabled - List only enabled models"
	@echo "  make update-config-models - Add listed Copilot models to copilot-config.yaml (PRUNE=1 also removes unlisted ones)"
	@echo "  make add-models         - Add enabled Copilot models missing from copilot-config.yaml"
	@echo "  make update-model-picker - Update copilot-config.yaml, then Claude Code's model picker, then run the model tests"
	@echo ""
	@echo "Tests (tests/):"
	@echo "  make check              - Run all tests and check the scripts, Compose file and config (starts no containers)"
	@echo "  make test-scripts       - Run all Python tests"
	@echo "  make test-launcher      - Run the LiteLLM launcher tests"
	@echo "  make test-model-picker  - Run the model picker tests"
	@echo "  make test-config-models - Run the copilot-config.yaml sync tests"
	@echo ""
	@echo "Claude Code hooks:"
	@echo "  make install-hooks        - Install hooks for this project"
	@echo "  make install-hooks-global - Install hooks globally for all projects"
	@echo "  make verify-hooks         - Verify hooks installation (project)"
	@echo "  make verify-hooks-global  - Verify hooks installation (global)"
	@echo ""
	@echo "Windows Scheduled Task Management:"
	@echo "  make install-task      - Install ClaudeCodeProxy as login task (requires admin)"
	@echo "  make task-start        - Start the scheduled task"
	@echo "  make task-stop         - Stop the scheduled task and the proxy container"
	@echo "  make task-restart      - Restart the scheduled task"
	@echo "  make task-status       - Show task status and health"
	@echo "  make proxy-status      - Show proxy endpoint and database health"
	@echo "  make copilot-login     - Log the proxy container in to GitHub Copilot"
	@echo "  make proxy-rebuild     - Rebuild the proxy image, test it, then switch the proxy to it"
	@echo "  make proxy-rollback    - Switch the proxy back to its previous image"
	@echo "  make uninstall-task    - Remove scheduled task"
	@echo ""
	@echo "PostgreSQL Database Management:"
	@echo "  make db-start          - Start PostgreSQL and Redis containers"
	@echo "  make db-stop           - Stop PostgreSQL and Redis containers"
	@echo "  make db-restart        - Restart PostgreSQL and Redis containers"
	@echo "  make db-status         - Show database and Redis status and health"
	@echo "  make db-logs           - View database and Redis logs (follow mode)"
	@echo "  make db-backup         - Create database backup"
	@echo "  make db-restore        - Restore database from backup (interactive)"
	@echo "  make db-reset          - Reset database (delete all data)"
	@echo "  make db-shell          - Open PostgreSQL shell (psql)"
	@echo "  make db-enable         - Enable database + Redis support (credentials, containers, Prisma client, DATABASE_URL, REDIS_*)"
	@echo "  make db-disable        - Disable database + Redis support (comment out DATABASE_URL, REDIS_HOST/PORT)"
	@echo ""
	@echo "  Python: set PYTHON=<interpreter> to override the default 'python' (used to create ./venv)"

# Create the local Python virtual environment and install the dependencies (pyproject.toml)
venv:
	@$(TASKS) venv

# activate virtual environment
# Note: make runs recipes in a subshell, so this cannot activate the venv in your terminal.
venv-activate:
	@echo To activate the venv, run: .\venv\Scripts\Activate.ps1

# Set up environment (venv, Prisma client, .env)
setup:
	@$(TASKS) setup

# Install Claude Code desktop application
install-claude:
	@$(TASKS) install-claude

# Start LiteLLM proxy
start:
	@$(TASKS) start

# Stop running processes (Windows-only: finds the proxy process by command line)
stop:
	@$(PWSH_FILE) src\scripts\pwsh\stop-proxy.ps1

# Test proxy connection
test:
	@$(TASKS) test

test-launcher:
	@$(PYTHON) -m unittest discover -s tests -p test_litellm_launcher.py

# Unit tests, then checks of the files they do not cover
check: test-scripts
	@$(PWSH_FILE) src\scripts\pwsh\check.ps1

# Run every Python test under tests/
test-scripts:
	@$(PYTHON) -m unittest discover -s tests -p "test_*.py"

test-model-picker:
	@$(PYTHON) -m unittest discover -s tests -p "test_model_picker.py"

test-config-models:
	@$(PYTHON) -m unittest discover -s tests -p "test_config_models.py"

claude-enable:
	@$(TASKS) claude-enable

claude-disable:
	@$(TASKS) claude-disable

claude-status:
	@$(TASKS) claude-status

list-models:
	@$(TASKS) list-models

list-models-enabled:
	@$(TASKS) list-models-enabled

update-model-picker: update-config-models
	@$(TASKS) update-model-picker
	@$(MAKE) --no-print-directory test-model-picker

update-config-models:
	@$(TASKS) update-config-models $(if $(PRUNE),--prune)
	@$(MAKE) --no-print-directory test-config-models

# Add enabled Copilot models that are missing from copilot-config.yaml
add-models:
	@echo "Adding enabled GitHub Copilot models to copilot-config.yaml..."
	@$(TASKS) update-config-models --enabled-only

# Windows Scheduled Task Management
# Note: These targets only work on Windows and require PowerShell

# Scheduled task targets are Windows-only. Recipes avoid shell-specific syntax
# (sh `if`/`command -v` or cmd `if`) because make may run them through cmd.exe.

# Install ClaudeCodeProxy as scheduled task
install-task:
	@echo "Installing ClaudeCodeProxy as scheduled task (requires admin)..."
	$(PWSH_FILE) src\scripts\pwsh\install-login-task.ps1

# Start the scheduled task
task-start:
	@echo "Starting ClaudeCodeProxy task..."
	$(PWSH_FILE) src\scripts\pwsh\task-manager.ps1 -Action start

# Stop the scheduled task
task-stop:
	@echo "Stopping ClaudeCodeProxy task..."
	$(PWSH_FILE) src\scripts\pwsh\task-manager.ps1 -Action stop

# Restart the scheduled task
task-restart:
	@echo "Restarting ClaudeCodeProxy task..."
	$(PWSH_FILE) src\scripts\pwsh\task-manager.ps1 -Action restart

# Show task status and health
task-status:
	@echo "Checking ClaudeCodeProxy task status..."
	$(PWSH_FILE) src\scripts\pwsh\task-manager.ps1 -Action status

# Show proxy endpoint and database health (fails if the endpoint is not responding)
proxy-status:
	$(PWSH_FILE) src\scripts\pwsh\proxy-status.ps1

# Waits for the proxy container to be online, then runs the GitHub device login in it
copilot-login:
	@$(PWSH_FILE) src\scripts\pwsh\copilot-login.ps1

# Builds the image, tries it in a throwaway stack, then switches the proxy to it
proxy-rebuild:
	@$(PWSH_FILE) src\scripts\pwsh\proxy-rebuild.ps1

# Switches the proxy back to the image it ran before the last proxy-rebuild
proxy-rollback:
	@$(PWSH_FILE) src\scripts\pwsh\proxy-rollback.ps1

# Uninstall the scheduled task
uninstall-task:
	@echo "Uninstalling ClaudeCodeProxy task..."
	pwsh -NoProfile -ExecutionPolicy Bypass -Command "Unregister-ScheduledTask -TaskName ClaudeCodeProxy -Confirm:$$false"
	@echo "✓ Task uninstalled"

# Install PowerShell hooks
install-hooks:
	@echo "Installing PowerShell hooks..."
	@$(TASKS) install-hooks

# Install PowerShell hooks globally
install-hooks-global:
	@echo "Installing PowerShell hooks globally..."
	@$(TASKS) install-hooks-global

# Verify hooks installation
verify-hooks:
	@echo "Verifying hooks installation..."
	@$(TASKS) verify-hooks

# Verify global hooks installation
verify-hooks-global:
	@echo "Verifying global hooks installation..."
	@$(TASKS) verify-hooks-global

# Clean up old log files (keep last 7 days)
cleanup-logs:
	@echo "Cleaning up old log files..."
	@$(TASKS) cleanup-logs
	@echo "✓ Log cleanup complete"

# PostgreSQL Database Management

# Start PostgreSQL database
db-start:
	@echo "Starting PostgreSQL database..."
	@$(TASKS) db start

# Stop PostgreSQL database
db-stop:
	@echo "Stopping PostgreSQL database..."
	@$(TASKS) db stop

# Restart PostgreSQL database
db-restart:
	@echo "Restarting PostgreSQL database..."
	@$(TASKS) db restart

# Show database status
db-status:
	@echo "Checking database status..."
	@$(TASKS) db status

# View database logs
db-logs:
	@echo "Showing database logs..."
	@$(TASKS) db logs

# Create database backup
db-backup:
	@echo "Creating database backup..."
	@$(TASKS) db backup

# Restore database from backup
db-restore:
	@echo "Restoring database from backup..."
	@$(TASKS) db restore

# Reset database (delete all data)
db-reset:
	@echo "Resetting database..."
	@$(TASKS) db reset

# Open PostgreSQL shell
db-shell:
	@echo "Opening PostgreSQL shell..."
	@$(TASKS) db shell

# Enable database support (install Prisma and enable config)
db-enable:
	@echo "Enabling database support..."
	@$(TASKS) db-enable

# Disable database support (disable config)
db-disable:
	@echo "Disabling database support..."
	@$(TASKS) db-disable
