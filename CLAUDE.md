# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

## ⚠️ CRITICAL: Always Use Makefile Targets

**ALWAYS use Makefile targets when running commands in this project.** Never directly invoke PowerShell scripts, Python scripts, or other executables. The Makefile provides a unified interface that ensures correct execution. This project targets Windows 11 only.

### Examples
```bash
make setup           # NOT: python scripts/tasks.py setup
make start           # NOT: python scripts/tasks.py start
make test            # NOT: python test.py
```

The Makefile handles:
- Script invocation (Python task runner `scripts/tasks.py`; PowerShell only for Windows-specific commands)
- Environment setup and path resolution
- Error handling and exit codes

**Exception**: Windows Task Scheduler scripts in `services/` can be run directly as they are Windows-specific management tools.

## Project Overview

This project enables using Claude Code with GitHub Copilot endpoints instead of Anthropic's servers for enterprise environments. It uses LiteLLM as a local translation proxy to route Claude Code requests to GitHub Copilot's API while maintaining compatibility.

**Architecture:**
- **LiteLLM Proxy**: Runs locally on port 4444, translates between Claude Code and GitHub Copilot APIs
- **GitHub Integration**: Connects directly to GitHub Copilot models with authentication
- **Claude Code Configuration**: Modified to use the local proxy endpoint

## Essential Development Commands

**ALWAYS use these Makefile targets** (Windows 11):

```bash
# Initial setup and installation
make venv                 # Create ./venv and install the dependencies from pyproject.toml
make setup                # venv + Prisma client + .env (first-time setup)
make install-claude       # Install Claude Code via npm

# Configuration and testing
make claude-enable        # Configure Claude Code to use local proxy
make start               # Start LiteLLM proxy (first run requires GitHub auth)
make test                # Test proxy connection
make claude-status       # Check current configuration
make test-scripts        # Run the Python unit tests (tests/)
make check               # Unit tests plus script, Compose file and config checks

# Management
make stop                # Stop proxy server
make claude-disable      # Restore original Claude Code settings
make list-models         # List available GitHub Copilot models
make update-config-models # Add listed GitHub Copilot and NVIDIA models to copilot-config.yaml (PRUNE=1 removes unlisted)
make update-model-picker  # Update copilot-config.yaml, then Claude Code's /model picker
```

### Alternative: Direct Python Commands (NOT RECOMMENDED)
**⚠️ Only use these if Makefile is unavailable. Prefer `make` commands above.**

```powershell
python scripts/tasks.py setup                # Create venv, install dependencies, generate .env
python scripts/tasks.py install-claude       # Install Claude Code via npm
python scripts/tasks.py claude-enable        # Configure Claude Code to use local proxy
python scripts/tasks.py start                # Start LiteLLM proxy (first run requires GitHub auth)
python scripts/tasks.py test                 # Test proxy connection
python scripts/tasks.py claude-status        # Check current configuration
python scripts/tasks.py claude-disable       # Restore original Claude Code settings
python scripts/tasks.py list-models          # List available GitHub Copilot models
python scripts/tasks.py --help               # All commands (hooks, models, health)
```

`make stop` runs `src/scripts/pwsh/stop-proxy.ps1` (Windows-only process lookup).

### Windows Task Scheduler (Optional - Auto-start on Login)
**Note**: These are Windows-specific tasks; use the Makefile targets (they run `src/scripts/pwsh/*.ps1`).

```powershell
# Task installation (run as Administrator; also re-run it after the task script moved)
make install-task                       # Install (or replace) the login task

# Task operations
make task-start                         # Start task
make task-status                        # Check task status and health
make task-restart                       # Restart task
make task-stop                          # Stop task
make copilot-login                      # GitHub device login in the proxy container (once)
make proxy-rebuild                      # After changes under services/proxy: build, test, switch
make proxy-rollback                     # Back to the image the proxy ran before
make proxy-restart                      # Restart the proxy container only, after copilot-config.yaml or .env changes

# Task removal (run as Administrator)
make uninstall-task
```

## Core Architecture Components

### Configuration Files
- `copilot-config.yaml`: LiteLLM configuration mapping Claude models to GitHub Copilot endpoints
- `.env`: Contains generated UUID-based API keys (`LITELLM_MASTER_KEY`, `LITELLM_SALT_KEY`)
- `~/.claude/settings.json`: Claude Code settings modified to use local proxy

### Model Mappings
The proxy translates these model names for Claude Code:
- `claude-sonnet-5.5` → `github_copilot/claude-sonnet-5.5`
- `claude-haiku-5.5` → `github_copilot/claude-haiku-5.5`
- `gpt-4` → `github_copilot/gpt-4`
- `gpt-5.3-codex` → `github_copilot/gpt-5.3-codex`

### Scripts Architecture
Python task runner (stdlib only, run through `make`); PowerShell is kept only for Windows-specific commands.
- `scripts/tasks.py`: Task runner with one subcommand per Makefile target (`python scripts/tasks.py --help`)
- `scripts/litellm_launcher.py`: Starts LiteLLM with the OS certificate store
- `tests/test_*.py`: Unit tests (`make test-scripts`; the Makefile sets `PYTHONPATH=src`)
- `src/helpers/proxy_common.py`: Shared helpers (.env handling, HTTP, safe file replacement that keeps ACLs)
- `src/helpers/claude_settings.py`: Claude Code settings: proxy enable/disable/status and hook installation
- `src/helpers/copilot_models.py`: Copilot model discovery; syncs `copilot-config.yaml` and the `/model` picker
- `src/helpers/db_tools.py`: Prisma client generation and the proxy's database readiness check
- `src/helpers/cleanup_logs.py`: Removes proxy logs older than 7 days
- `src/scripts/pwsh/`: The Windows-specific PowerShell scripts (`stop-proxy.ps1` and the scheduled-task scripts below)
- `pyproject.toml`: Project metadata and dependencies (`make setup` runs `pip install -e .`)
- `generate_env.py`: Generates random UUID-based API keys for LiteLLM
- `Makefile`: The command interface; calls `scripts/tasks.py` and the PowerShell scripts

### Windows Task Scheduler Architecture (Optional)
- `src/scripts/pwsh/install-login-task.ps1`: Registers the Scheduled Task (`make install-task`)
- `src/scripts/pwsh/task-manager.ps1`: Task lifecycle management (start/stop/status)
- `src/scripts/pwsh/make-start-wrapper.ps1`: Task action; starts the proxy containers of `services/docker-compose/docker-compose.yml` and copies the proxy log to `services/logs/`
- `src/scripts/pwsh/proxy-compose.ps1`: Podman Compose command shared by the task scripts
- `src/scripts/pwsh/copilot-login.ps1`: Copilot device login in the proxy container (`make copilot-login`)
- `src/scripts/pwsh/proxy-rebuild.ps1`, `proxy-rollback.ps1`: Replace the proxy image, or return to the previous one
- `src/scripts/pwsh/proxy-restart.ps1`: Restarts only the proxy container and waits until it is healthy (`make proxy-restart`)
- Task Scheduler entry: Runs on user login with full credential access

## Development Workflow

### Manual Development (Interactive)
1. **First-time Setup**: Run setup to create virtual environment and install dependencies
2. **Authentication**: First `start` command triggers GitHub device authentication flow
3. **Configuration**: Use `claude-enable` to redirect Claude Code to local proxy
4. **Development**: Start proxy server, then use Claude Code normally in project directories
5. **Testing**: Use `test` command to verify proxy connectivity and authentication

### Task-based Development (Auto-start on Login)
1. **Task Installation**: Install as Windows Scheduled Task for automatic startup when you log in
2. **Task Management**: Use task commands for always-on environments
3. **Auto-restart**: Task automatically restarts on failure (up to 3 times)
4. **Background Operation**: Proxy runs without terminal windows after login

**Note**: Both workflows can coexist - use manual for development, task for auto-start after login.

## Key Technical Details

- **Port Configuration**: LiteLLM proxy runs on `localhost:4444` by default. Set `PROXY_HOST`, `PROXY_SSL_CERTFILE` and `PROXY_SSL_KEYFILE` in `.env` to serve HTTPS on another host name (for example `proxy.local`)
- **Authentication**: Uses GitHub device flow for Copilot API access
- **Backup Strategy**: Settings are automatically backed up with timestamps before modification
- **Cross-Platform**: Primary support for Windows PowerShell, with Make fallback for Unix systems
- **Environment Isolation**: Python dependencies isolated in `venv/` directory

## Troubleshooting Commands

### Basic Troubleshooting
**Use Makefile targets:**

```bash
# Check current status and configuration
make claude-status

# Test connectivity
make test

# Reset to clean state
make claude-disable
make claude-enable
```

**Alternative (direct Python - NOT RECOMMENDED):**
```powershell
# Check current status and configuration
python scripts/tasks.py claude-status

# Test connectivity
python scripts/tasks.py test

# Reset to clean state
python scripts/tasks.py claude-disable
python scripts/tasks.py claude-enable
```

### Task Troubleshooting
```powershell
# Check task status and health
make task-status

# Restart task if having issues
make task-restart

# View today's logs
Get-Content services\logs\ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Tail 20

# Monitor logs in real-time
Get-Content services\logs\ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Wait -Tail 10

# Check task in Windows Task Scheduler
# Win+R → taskschd.msc → Find "ClaudeCodeProxy"
```

### Task Logs
- **Location**: `services/logs/`
- **Format**: `ClaudeCodeProxy_YYYY-MM-DD.out.log` (daily rotation)
- **Content**: All LiteLLM output (stdout + stderr combined)
- **Encoding**: UTF-8, ANSI-free (no color codes)
- **Obsolete files**: `ClaudeCodeProxy.wrapper.log` (old WinSW log, no longer updated)

### Common Issues
- **Task not starting after reboot**: Ensure task is set to run at logon for your user
- **HTTP endpoint not responding**: Wait 30 seconds after login for task to start, check logs
- **Permission issues**: Ensure task installation ran as Administrator
- **No new logs**: Check date - logs rotate daily with filename pattern `YYYY-MM-DD`

## PowerShell Hooks

This project includes PowerShell hooks that improve Claude Code's behavior on Windows with Git Bash. The hooks address common issues:

- **PowerShell Command Validation**: Blocks problematic `powershell.exe` and `pwsh -Command` usage
- **Path Format Enforcement**: Prevents Windows backslash paths that break in Git Bash
- **Glob Tool Redirect**: Redirects unreliable Glob tool to faster `fd` command
- **Em-Dash Detection**: Catches em-dash characters (U+2014) that break PowerShell 5.1

### Hook Installation

**Use Makefile targets (RECOMMENDED):**
```bash
# Install hooks globally for all projects
make install-hooks-global

# Or install hooks for this project only
make install-hooks

# Verify hooks are configured correctly
make verify-hooks         # Verify project hooks
make verify-hooks-global  # Verify global hooks
```

**Alternative (direct Python - NOT RECOMMENDED):**
```powershell
# Install hooks globally for all projects (Recommended)
python scripts/tasks.py install-hooks-global

# Or install hooks for this project only
python scripts/tasks.py install-hooks

# Verify hooks are configured correctly
python scripts/tasks.py verify-hooks         # Verify project hooks
python scripts/tasks.py verify-hooks-global  # Verify global hooks
```

**Global vs Project-Specific:**
- `install-hooks-global`: Copies hooks to `~/.claude/hooks/`, works across all projects
- `install-hooks`: References hooks in this project's `.claude/hooks/`, project-specific only

### Available Hooks

**PreToolUse (Bash):**
- `pre-bash-pwsh-script.sh` - Enforces `.ps1` file + `pwsh -NoProfile -File` pattern
- `pre-bash-backslash.sh` - Blocks backslash paths, suggests forward slashes

**PreToolUse (Glob):**  
- `redirect-glob.sh` - Redirects to `fd` command with helpful examples

**PostToolUse (Edit/Write):**
- `check-emdash.ps1` - Validates PowerShell files for em-dash characters

See `.claude/README.md` for detailed documentation and troubleshooting.
# CLAUDE.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.
