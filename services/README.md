# ClaudeCodeProxy Windows Scheduled Task

This directory contains scripts for running ClaudeCodeProxy as a Windows Scheduled Task that starts automatically when you log in.

## Overview

The ClaudeCodeProxy scheduled task provides:
- **Auto-start on login**: Task starts when you log into Windows (not at boot)
- **Containerized proxy**: The task starts the proxy, PostgreSQL and Redis containers (`services/docker-compose/docker-compose.yml`)
- **GitHub Copilot authentication**: Full access to your credentials (no auth issues)
- **Auto-restart**: Automatically restarts on failure (up to 3 times)
- **Background operation**: Runs hidden without terminal windows
- **User context**: Runs with your permissions and environment

## Why Scheduled Task Instead of Windows Service?

**The Problem with Windows Services:**
- Services start at boot, **before you log in**
- Your GitHub Copilot credentials are only accessible **after login**
- This causes authentication failures after every reboot

**Scheduled Task Solution:**
- Triggers **at user logon** (perfect timing)
- Has full access to your user profile and GitHub credentials
- No authentication issues after reboot

## Quick Start

### Prerequisites
- Windows 10/11 or Windows Server 2016+
- PowerShell Core (pwsh) installed
- Administrator privileges for installation
- Completed project setup (run `make setup` first)
- Podman with a running machine and a Compose provider (`podman compose`)
- `PROXY_PORT`, `PROXY_SSL_CERTFILE` and `PROXY_SSL_KEYFILE` set in `.env`
- GitHub Copilot login done once in the container (`make copilot-login`, after the task has started)

### Installation
```powershell
# Run as Administrator, from the project root
make install-task
```

This will:
1. Replace any existing ClaudeCodeProxy scheduled task
2. Create a Scheduled Task with "At logon" trigger
3. Start the task immediately
4. Verify it's working

The task runs `src/scripts/pwsh/make-start-wrapper.ps1`. If the task was installed
before that script moved from `services/`, run `make install-task` again to
register the new path.

### Basic Operations
```powershell
# Start the task
make task-start

# Check task status
make task-status

# Restart the task
make task-restart

# Stop the task
make task-stop
```

### Uninstallation
```powershell
# Run as Administrator
Unregister-ScheduledTask -TaskName ClaudeCodeProxy -Confirm:$false
```

Or use Make:
```bash
make uninstall-task
```

## Task Architecture

### Components
- **Scheduled Task**: Windows Task Scheduler entry
- **Wrapper Script**: PowerShell script that starts the containers and copies the proxy log
- **Task Manager**: Simple script for task lifecycle management
- **Containers**: Proxy, PostgreSQL and Redis (Compose project `copilot-proxy`)
- **Log Files**: LiteLLM output in services/logs/

### File Structure
```
services/
├── docker-compose/             # Compose file for the proxy containers (see its header)
│   └── docker-compose.yml      # PostgreSQL, Redis and the proxy containers
├── backups/                    # Database backups
└── logs/                       # Task logs
    └── ClaudeCodeProxy_YYYY-MM-DD.out.log  # Daily rotating logs
```

The PowerShell scripts live in `src/scripts/pwsh/`:
```
├── install-login-task.ps1      # Registers the scheduled task (make install-task)
├── task-manager.ps1            # Task management script (includes DB health checks)
├── make-start-wrapper.ps1      # Task action: starts the containers, log cleanup, log copy
├── proxy-compose.ps1           # Podman Compose command shared by the task scripts
└── stop-proxy.ps1              # Stops the proxy started by make start
```

## Database Integration

The task's containers have their own PostgreSQL and Redis, with data in the `copilot-proxy_postgres-data` volume.

### Automatic Startup

When the task starts:
1. Waits up to 10 minutes for Podman, and starts the Podman machine itself if it is still not answering after 90 seconds
2. Runs `podman compose up -d`, which waits for PostgreSQL and Redis to be healthy before starting the proxy
3. Copies the proxy log to `services/logs/` until the proxy container stops

LiteLLM then applies pending schema migrations with `prisma migrate deploy` (non-destructive).

The image is built only when it is missing. After a change under `services/proxy/`, with the stack running:

```powershell
make proxy-rebuild    # build, back up the database, try the image in a throwaway stack, then switch
make proxy-rollback   # switch back to the image the proxy ran before
```

`make proxy-rebuild` keeps or restores the running image when the new one does not become healthy. Database dumps go to `services/backups/`. Neither target restores the database.

### Database Lifecycle

**Manual Stop:**
- `make task-stop` stops the proxy container. PostgreSQL and Redis keep running
- Stop the whole stack: `podman compose --env-file .env -f services/docker-compose/docker-compose.yml stop proxy postgres redis`

**Health Monitoring:**
- `make task-status` shows proxy liveness, whether the proxy is connected to its database (`/health/readiness`), and the database container health

## Logging

### Log Files

The scheduled task creates **date-based log files** that rotate automatically:

**Current Logs (Updated Daily):**
- `logs/ClaudeCodeProxy_YYYY-MM-DD.out.log` - All output (stdout + stderr combined)
  - Database startup messages (if configured)
  - LiteLLM startup messages
  - Request logs
  - Error messages
  - Status updates

**Example:** `ClaudeCodeProxy_2026-04-22.out.log`

**Legacy Files (Obsolete):**
- `logs/ClaudeCodeProxy.wrapper.log` - Old WinSW operational log (no longer updated)
- `logs/ClaudeCodeProxy_2026-04-20.*.log` - Logs from WinSW service testing phase

### Log Rotation

Logs automatically rotate **daily at midnight**:
- New log file created each day with current date
- Old log files preserved indefinitely (manual cleanup recommended)
- File naming: `ClaudeCodeProxy_YYYY-MM-DD.out.log`

### Log Format

**Clean, ANSI-free output:**
- No color codes or escape sequences (removed by the wrapper script)
- Plain text, readable in any editor
- UTF-8 encoded for Unicode support

**Example log entries:**
```
LiteLLM: Proxy initialized with Config, Set models:
    gpt-4
    claude-sonnet-4
INFO:     Uvicorn running on https://0.0.0.0:443 (Press CTRL+C to quit)
INFO:     127.0.0.1:54657 - "POST /v1/messages?beta=true HTTP/1.1" 200 OK
```

### Viewing Logs

**Check latest entries:**
```powershell
# View last 20 lines of today's log
Get-Content .\logs\ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Tail 20

# Monitor logs in real-time
Get-Content .\logs\ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Wait -Tail 10
```

**View all logs:**
```powershell
# List all log files
Get-ChildItem .\logs\ClaudeCodeProxy_*.out.log | Sort-Object LastWriteTime -Descending

# View specific date
Get-Content .\logs\ClaudeCodeProxy_2026-04-22.out.log
```

### Log Cleanup

**Manual cleanup recommended:**
```powershell
# Delete logs older than 30 days
Get-ChildItem .\logs\ClaudeCodeProxy_*.out.log | 
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | 
    Remove-Item -Force

# Delete legacy WinSW logs
Remove-Item .\logs\ClaudeCodeProxy.wrapper.log -ErrorAction SilentlyContinue
Remove-Item .\logs\ClaudeCodeProxy_2026-04-20.*.log -ErrorAction SilentlyContinue
```

## Task Configuration

### Basic Settings
- **Task Name**: ClaudeCodeProxy
- **Trigger**: At logon (for current user)
- **Action**: Run pwsh.exe with src/scripts/pwsh/make-start-wrapper.ps1 (which runs `podman compose`)
- **User**: Runs as your user account
- **Privileges**: Highest available

### Auto-Restart Policy
- **Restart attempts**: 3 times
- **Restart interval**: 1 minute between attempts
- **Execution time limit**: 365 days (essentially unlimited)

### Environment
- **Working Directory**: Project root
- **PowerShell**: pwsh.exe (PowerShell Core)
- **UTF-8 Encoding**: Set via environment variables
- **User Profile**: Full access to your credentials and config

## Management Scripts

### install-login-task.ps1
Installs ClaudeCodeProxy as a Scheduled Task (`make install-task`).

**What it does:**
- Replaces any existing ClaudeCodeProxy scheduled task
- Creates Scheduled Task with login trigger
- Starts the task immediately
- Verifies HTTP endpoint is responding

**Requirements:**
- Administrator privileges
- PowerShell Core (pwsh)
- Completed project setup

### task-manager.ps1
Manages the scheduled task.

**Actions:**
- `start`: Start the task manually
- `stop`: Stop the task
- `restart`: Stop and start the task
- `status`: Show detailed task status and health

**Parameters:**
- `-Action`: Required action to perform

## Troubleshooting

### Task Won't Start After Login
1. Open Task Scheduler (Win+R → taskschd.msc)
2. Find "ClaudeCodeProxy" task
3. Check "Last Run Result" - should be 0 (success)
4. Verify trigger is set to "At log on" for your user
5. Check task history for errors

### HTTP Endpoint Not Responding
1. Wait 30-60 seconds after login for task to fully start (including database)
2. Check if task is running: `make task-status`
   - Also shows database status and health
3. **Check logs:** `Get-Content .\logs\ClaudeCodeProxy_$(Get-Date -Format yyyy-MM-dd).out.log -Tail 30`
   - Look for database startup messages
   - Look for LiteLLM startup messages
4. Check the containers: `podman compose --env-file .env -f services/docker-compose/docker-compose.yml ps`

### Task Shows "Running" But Endpoint Down
1. Check for port conflicts: `netstat -an | findstr :4444`
2. Check the containers: `podman ps -a`
3. Stop task and restart: `make task-restart`

### Database Not Starting
1. Check if Podman is installed and running: `podman ps`
2. Check the database log: `podman compose --env-file .env -f services/docker-compose/docker-compose.yml logs postgres`

### GitHub Authentication Failing
1. Run `make copilot-login` (it prints how to remove a stored token if you need to log in again)
2. Restart the proxy: `make task-restart`
3. Verify task runs as your user (not SYSTEM)

## Advanced Configuration

### Modifying the Task
Open Task Scheduler and edit the ClaudeCodeProxy task:
- **Trigger**: Change when it starts
- **Conditions**: Power/network settings
- **Settings**: Restart behavior, time limits

### Manual Task Creation
If you prefer to create the task manually:
```powershell
$action = New-ScheduledTaskAction -Execute "pwsh.exe" `
    -Argument "-WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PWD\src\scripts\pwsh\make-start-wrapper.ps1`"" `
    -WorkingDirectory "$PWD"

$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
    -LogonType Interactive -RunLevel Highest

Register-ScheduledTask -TaskName "ClaudeCodeProxy" `
    -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description "LiteLLM proxy for Claude Code" -Force
```

## Integration with Existing Tools

The task works alongside existing project tools:

### Coexistence
- **Manual start**: `make start` works when task is stopped
- **Task start**: Task can run independently
- **No conflicts**: Both read the same `copilot-config.yaml` and `.env`, and only the task's containers use a database

### Monitoring
- **Health checks**: Use existing `make test` command
- **Status**: Task status available via `make task-status`
- **Task Scheduler**: View in Windows Task Scheduler for detailed history

### Development Workflow
1. **Development**: Use `make start` for interactive development
2. **Auto-start**: Use scheduled task for convenience (auto-starts at login)
3. **No manual steps**: Just log in and Claude Code works

## Host Proxy Database

`make start` runs the proxy without a database: `.env` has no database settings, so LiteLLM starts without one. The containerized proxy above has its own PostgreSQL and Redis, separate from
anything on the host.

### Using Podman vs Docker

The compose file works with both Podman and Docker. The scripts use `podman compose`.

## Support

### Viewing Task Information
```powershell
# PowerShell commands
Get-ScheduledTask -TaskName ClaudeCodeProxy
Get-ScheduledTaskInfo -TaskName ClaudeCodeProxy

# Task manager script
make task-status
```

### Task Scheduler GUI
1. Press Win+R, type `taskschd.msc`
2. Navigate to Task Scheduler Library
3. Find "ClaudeCodeProxy"
4. Right-click for options (Run, End, Properties, History)

### Reporting Issues
When reporting task issues, include:
1. Task status: `Get-ScheduledTaskInfo -TaskName ClaudeCodeProxy`
2. Last run result and error logs
3. Manual start works: Test with `make start`
4. Windows version and PowerShell version
