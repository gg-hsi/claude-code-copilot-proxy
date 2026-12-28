# ClaudeCodeProxy Windows Scheduled Task

This directory contains scripts for running ClaudeCodeProxy as a Windows Scheduled Task that starts automatically when you log in.

## Overview

The ClaudeCodeProxy scheduled task provides:
- **Auto-start on login**: Task starts when you log into Windows (not at boot)
- **Containerized proxy**: The task starts the proxy, PostgreSQL and Redis containers (`services/docker-compose.proxy.yml`)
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
├── docker-compose.proxy.yml    # Containers the scheduled task runs
├── proxy/                      # Proxy image (Dockerfile, entrypoint, corporate CA folder)
├── docker-compose/             # PostgreSQL and Redis for 'make start'
│   └── docker-compose.yml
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

The task's containers have their own PostgreSQL and Redis, with data in the `copilot-proxy_postgres-data` volume. They are separate from the `litellm-postgres` database that `make start` and the `make db-*` targets use.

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
- Stop the whole stack: `podman compose --env-file .env -f services/docker-compose.proxy.yml stop`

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
4. Check the containers: `podman compose --env-file .env -f services/docker-compose.proxy.yml ps`

### Task Shows "Running" But Endpoint Down
1. Check for port conflicts: `netstat -an | findstr :4444`
2. Check the containers: `podman ps -a`
3. Stop task and restart: `make task-restart`

### Database Not Starting
1. Check if Podman is installed and running: `podman ps`
2. Check the database log: `podman compose --env-file .env -f services/docker-compose.proxy.yml logs postgres`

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
- **No conflicts**: Both read the same `copilot-config.yaml` and `.env`, but use separate databases

### Monitoring
- **Health checks**: Use existing `make test` command
- **Status**: Task status available via `make task-status`
- **Task Scheduler**: View in Windows Task Scheduler for detailed history

### Development Workflow
1. **Development**: Use `make start` for interactive development
2. **Auto-start**: Use scheduled task for convenience (auto-starts at login)
3. **No manual steps**: Just log in and Claude Code works

## PostgreSQL Database Setup

The LiteLLM Admin UI requires a PostgreSQL database to store users, API keys, and analytics data. **Database support is optional** - the proxy works without it, but the Admin UI won't be available.

### Quick Start (Enable Database)

**1. Enable database support:**
```powershell
make db-enable
```

This will:
- Add `POSTGRES_USER`, `POSTGRES_DB`, a random `POSTGRES_PASSWORD` and a random `REDIS_PASSWORD` to `.env` (only if missing; existing values are kept)
- Start the PostgreSQL 17 and Redis 8 containers and wait until both accept connections
- Generate the Prisma client
- Set `DATABASE_URL` in `.env` (derived from the values above); LiteLLM reads it from the environment
- Set `REDIS_HOST`/`REDIS_PORT` in `.env`; LiteLLM uses Redis for router state and proxy coordination (rate limits, budgets, cache invalidation), which removes the "Redis not configured" warning. Response caching stays off.

**2. Restart LiteLLM proxy:**
```powershell
# If using scheduled task
make task-restart

# If using manual start
make stop
make start
```

LiteLLM applies schema migrations on startup with `prisma migrate deploy`. Run `make db-backup` before upgrading LiteLLM so you have a restore point.

**3. Access Admin UI:**
- URL: `<proxy URL>/ui/login` (`http://localhost:4444/ui/login` by default; see `PROXY_HOST` and `PROXY_SSL_*` in `.env`)
- Username: `admin`
- Password: Your `LITELLM_MASTER_KEY` from `.env` file

### Disable Database Support

If you want to run without the database (no Admin UI):

```powershell
make db-disable
make task-restart
```

This comments out `DATABASE_URL`, `REDIS_HOST` and `REDIS_PORT` in `.env`. Credentials and data are kept.

### Database Management

**Enable/Disable Database:**
```powershell
make db-enable    # Enable database support (credentials, container, Prisma client, DATABASE_URL)
make db-disable   # Disable database support (Admin UI won't work)
```

**Check database status** (exits non-zero if not running or not accepting connections):
```powershell
make db-status
```

**View database logs:**
```powershell
make db-logs
```

**Stop database:**
```powershell
make db-stop
```

**Backup database:**
```powershell
make db-backup
# Creates backup in: services/backups/litellm_backup_YYYY-MM-DD_HH-mm-ss.sql
```

**Restore from backup:**
```powershell
make db-restore
# Interactive prompt to select backup file. Stop the proxy first.
# Runs in a single transaction and stops on the first error, so a failed restore changes nothing.
```

**Reset database (DANGER):**
```powershell
make db-reset
# Removes all data and container - requires confirmation
```

**Open PostgreSQL shell:**
```powershell
make db-shell
# Interactive psql session - use \q to exit
```

### Database Configuration

**Connection Details:**
- Image: `postgres:17-alpine`
- Host: `127.0.0.1:5432` (bound to loopback only)
- Database: `litellm`
- User: `litellm`
- Password: Auto-generated in `.env`
- Connection String: `DATABASE_URL` in `.env` (not printed by the scripts)

**Redis:**
- Image: `redis:8-alpine` (container `litellm-redis`, no persistence; it only holds transient proxy state)
- Host: `127.0.0.1:6379` (bound to loopback only)
- Password: `REDIS_PASSWORD`, auto-generated in `.env`

**Storage Location:**
- Database files: Podman named volume `postgres-data`
- Backups: `services/backups/`

**Configuration Files:**
- `docker-compose/docker-compose.yml` - Podman/Docker Compose configuration
- `.env` - Database credentials and `DATABASE_URL`

### Troubleshooting Database

**Proxy shuts down immediately after successful startup on Windows:**

LiteLLM's Prisma health watchdog probes the query engine with `os.kill(pid, 0)`.
On Windows, signal `0` is `CTRL_C_EVENT`, not a harmless process-existence check.
The shared launcher replaces `os.kill` on Windows with a safe existence check for
signal `0` (`OpenProcess`/`GetExitCodeProcess`), so the watchdog keeps working
without interrupting the proxy. Other signals are passed through unchanged.

On a fresh database, PostgreSQL may log missing `_prisma_migrations` or spend views
while LiteLLM checks for them before creating them. These initial checks alone do
not indicate a failed migration. Repeated errors after initialization require investigation.

**Database won't start:**
```powershell
# Check Podman is running
podman ps

# Check for port conflicts
netstat -an | findstr :5432

# View detailed logs
make db-logs
```

**Admin UI shows "Not connected to DB":**
```powershell
# Verify database is running
make db-status

# Should show: ✅ Container: Running, ✅ Database: Accepting connections, Proxy enabled: yes

# If "Proxy enabled: no", enable it
make db-enable

# Restart LiteLLM proxy to reconnect
make task-restart
```

**Prisma client errors:**
```powershell
# "Client hasn't been generated yet" or "No module named 'prisma.builder'"
make setup        # Installs the pinned Prisma version (0.11.0)
make db-enable    # Regenerates the Prisma client
make task-restart
```

**Database connection timeout:**
```powershell
# Wait for database to be ready (takes 10-30 seconds after start)
make db-status
```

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
