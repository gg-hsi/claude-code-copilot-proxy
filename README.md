<p align="center">
  <img src="docs/images/icon/icon-512.png" width="200" alt="Icon: Copilot goggles above a terminal prompt, circled by two relay arrows">
</p>

# Claude Code over GitHub Copilot-model endpoints - Setup Instructions

## Overview

This project allows you to use Claude Code with GitHub Copilot instead of Anthropic's servers.
We can't send company information to Anthropic, but we already have an agreement with GitHub Copilot for our
VSCode and IDEA agents.

The architecture uses:
- **Translation Layer**: LiteLLM proxy to translate between Claude Code and GitHub Copilot APIs
- **Local Proxy**: LiteLLM running locally (no external traffic to third parties)
- **GitHub Integration**: Direct connection to GitHub Copilot models we're already authorized to use

**References:**
- [Claude Code LLM Gateway Documentation](https://docs.anthropic.com/en/docs/claude-code/llm-gateway)
- [LiteLLM Quick Start](https://docs.litellm.ai/#quick-start-proxy---cli)
- [LiteLLM GitHub Copilot Provider](https://docs.litellm.ai/docs/providers/github_copilot)

## Quick Start

### Windows 11 (Recommended)

The Makefile targets run from PowerShell without Git Bash or jq. They require GNU Make and
Python 3 on `PATH` (`make PYTHON=<interpreter>` overrides the default `python`). PowerShell 7 (`pwsh`)
is only needed for the Windows-specific scripts: `make stop` and the scheduled-task targets.
The scripts use only the Python standard library; run `make test-scripts` for their unit tests (`tests/`).
`make venv` creates just the local `./venv` and installs the dependencies; `make setup` also generates the Prisma client and `.env`.

### 1. Install Claude Code (if not already installed)
```powershell
make install-claude
```

This command installs Claude Code globally using npm. Requires Node.js and npm to be installed.

### 2. Initial Setup
```powershell
make setup
```

This command:
- Creates a Python virtual environment
- Installs the dependencies declared in `pyproject.toml` (`pip install -e .`)
- Generates random UUID-based API keys in `.env` file (only if it doesn't exist)

### 3. Configure Claude Code
```powershell
make claude-enable
```

This command:
- Backs up your existing Claude Code settings
- Configures Claude Code to use the proxy URL as the API endpoint (`http://localhost:4444` by default; `https://<PROXY_HOST>:4444` when TLS is set in `.env`)
- Sets up model mappings (`claude-sonnet-5.5`, `claude-haiku-5.5`, `gpt-4`)

### 4. Start the Proxy Server
- **Important**: The first run will trigger GitHub device authentication - follow the prompts in the terminal
```powershell
make start
```

This starts LiteLLM with the `copilot-config.yaml` configuration.

### 5. Test the Connection
```powershell
make test
```

### 6. In your project folder, start Claude Code
```powershell
claude
```

## Model Configuration

The proxy exposes these models to Claude Code:

| Claude Code Model | Maps to GitHub Copilot           |
|-------------------|----------------------------------|
| `claude-sonnet-5.5` | `github_copilot/claude-sonnet-5.5` |
| `claude-haiku-5.5`  | `github_copilot/claude-haiku-5.5`  |
| `gpt-4`         | `github_copilot/gpt-4`         |

## Additional Commands

### Check Status
```powershell
make claude-status
```

### Restore Original Settings
```powershell
make claude-disable
```

### Stop the Proxy
```powershell
make stop
```

### Install PowerShell Hooks (Optional)

This project includes PowerShell hooks that improve Claude Code's behavior on Windows. The hooks:
- Block problematic PowerShell commands
- Prevent backslash path issues
- Redirect Glob tool to faster `fd` command
- Catch em-dash characters in PowerShell files

```powershell
# Install globally for all projects (Recommended)
make install-hooks-global

# Or install for this project only
make install-hooks

# Verify installation
make verify-hooks
```

See `.claude/README.md` for detailed documentation.

### List Available Models
```powershell
make list-models
make list-models-enabled
make update-model-picker
```

`make update-model-picker` first runs `make update-config-models` (`PRUNE=1` is
passed through), then updates the user-level Claude Code `modelPicker` with
the chat models from `make list-models`, and finally runs
`make test-config-models` and `make test-model-picker`. It preserves other settings and existing
labels and metadata for models that remain in the list. Entries not returned by
the current model list are removed, with a warning. New pickers replace the
built-in options; existing picker preferences are retained. The target uses
`~/.claude/settings.json`, or `settings.json` under `CLAUDE_CONFIG_DIR` when set.
Before changing an existing file, it creates a timestamped
`settings.json.modelpicker_backup.*` backup beside it. It requires Python 3,
Claude Code 2.1.242 or newer, and an authenticated Copilot session.

The list includes unconfigured or unavailable models. The picker step itself does
not change `copilot-config.yaml` or restart the proxy; a model must be enabled and
configured there before the proxy can serve it.

`make update-config-models` adds every model from `make list-models` that is
missing from `copilot-config.yaml`, inside `model_list`. Existing entries, other
settings, comments, and line endings are untouched. Models in the config that
are not in the list are kept with a warning; `make update-config-models PRUNE=1`
removes them. A timestamped `copilot-config.yaml.modelconfig_backup.*` copy is
written first (git-ignored). Restart the proxy afterwards. The model list can
vary between requests, so review the result before using `PRUNE=1`.

## Windows Scheduled Task (Optional - Auto-start on Login)

For always-on setups, you can install ClaudeCodeProxy as a Windows Scheduled Task that starts automatically when you log in and restarts on failure.

**Benefits over Windows Service:**
- Starts **after you log in** (access to your GitHub Copilot credentials)
- No authentication issues after reboot
- Runs with your user permissions
- Auto-restarts on failure (up to 3 times)

### Task Installation
```powershell
# Run as Administrator
make install-task
```

This will:
- Replace any existing ClaudeCodeProxy scheduled task
- Create a Scheduled Task that triggers at user login
- Start the task immediately
- Verify it's working

The task runs the proxy in Podman containers (`services/docker-compose/docker-compose.yml`), through
`src/scripts/pwsh/make-start-wrapper.ps1`. It needs Podman, `PROXY_PORT`, `PROXY_SSL_CERTFILE`
and `PROXY_SSL_KEYFILE` in `.env`, and a one-time Copilot login in the container
(`make copilot-login`); see
`services/README.md`. If the task was installed before that script moved, run `make install-task`
again (as Administrator) to register the new path.

### Task Management
```powershell
# Start the task
make task-start

# Check task status and health
make task-status

# Restart the task
make task-restart

# Stop the task
make task-stop
```

### Using Make
```bash
make install-task    # Install as scheduled task
make task-start      # Start task
make task-status     # Check status
make task-restart    # Restart task
make task-stop       # Stop task
make uninstall-task  # Remove task
```

### Task Features
- **Auto-start on login**: Task starts when you log into Windows (not at boot)
- **GitHub Copilot auth**: Full access to your credentials (no authentication issues)
- **Auto-restart**: Automatically restarts on failure (up to 3 times, 1-minute intervals)
- **Background operation**: Runs hidden without terminal windows
- **User context**: Runs with your permissions and environment
- **Daily log rotation**: Logs rotate automatically with clean, ANSI-free output

### Task Logs

Logs are stored in `services/logs/` with daily rotation:
```powershell
# View today's log
Get-Content services/logs/ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Tail 20

# Monitor logs in real-time
Get-Content services/logs/ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Wait -Tail 10
```

See `services/README.md` for complete logging documentation.

### Task Uninstallation
```powershell
# Run as Administrator
Unregister-ScheduledTask -TaskName ClaudeCodeProxy -Confirm:$false
```

Or use: `make uninstall-task`

**Note**: The task and manual startup methods can coexist. Use manual startup for development and the task for auto-start convenience.

## Troubleshooting

- **Authentication Issues**: The first `make start` will prompt for GitHub authentication
- **Connection Problems**: Use `make test` to verify the proxy is working
- **Configuration Issues**: Use `make claude-status` to check your settings
- **Reset Everything**: Use `make claude-disable` then `make claude-enable` to reconfigure
