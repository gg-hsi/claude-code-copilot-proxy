#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Manages the ClaudeCodeProxy scheduled task

.DESCRIPTION
    Simple script to start, stop, and check status of the ClaudeCodeProxy
    scheduled task.

.PARAMETER Action
    The action to perform: start, stop, status, restart

.EXAMPLE
    pwsh src\scripts\pwsh\task-manager.ps1 -Action start
#>

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('start', 'stop', 'status', 'restart')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$TaskName = "ClaudeCodeProxy"
. (Join-Path $PSScriptRoot 'proxy-task-action.ps1')
. (Join-Path $PSScriptRoot 'proxy-health.ps1')
. (Join-Path $PSScriptRoot 'proxy-compose.ps1')

function Write-Status {
    param([string]$Message, [string]$Color = "Green")
    Write-Host "✓ $Message" -ForegroundColor $Color
}

function Write-Error {
    param([string]$Message)
    Write-Host "✗ $Message" -ForegroundColor Red
}

function Write-Info {
    param([string]$Message)
    Write-Host "ℹ $Message" -ForegroundColor Cyan
}

# The containers run detached, so ending the task does not stop them.
function Stop-ProxyContainer {
    Invoke-ProxyCompose stop proxy
    if ($LASTEXITCODE -ne 0) { throw "podman compose stop failed with exit code $LASTEXITCODE" }
}

try {
    # Check if task exists
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Error "Scheduled task '$TaskName' not found"
        Write-Info "Run make install-task to create it"
        exit 1
    }

    switch ($Action) {
        'start' {
            Write-Info "Starting ClaudeCodeProxy task..."
            Start-ScheduledTask -TaskName $TaskName
            Start-Sleep -Seconds 5

            $task = Get-ScheduledTask -TaskName $TaskName
            if ($task.State -eq 'Running') {
                Write-Status "Task started"

                Start-Sleep -Seconds 5
                if (Test-ProxyHealth) {
                    Write-Status "HTTP endpoint is responding"
                }
                else {
                    Write-Info "Endpoint not responding yet (wait 30 seconds)"
                }
            }
            else {
                Write-Error "Task failed to start. State: $($task.State)"
            }
        }

        'stop' {
            Write-Info "Stopping ClaudeCodeProxy task..."
            Stop-ScheduledTask -TaskName $TaskName
            Stop-ProxyContainer
            Write-Status "Task and proxy container stopped"

            # The PostgreSQL and Redis containers of the Compose stack keep running.
        }

        'restart' {
            Write-Info "Restarting ClaudeCodeProxy task..."
            Stop-ScheduledTask -TaskName $TaskName
            Stop-ProxyContainer
            Start-Sleep -Seconds 3
            Start-ScheduledTask -TaskName $TaskName
            Start-Sleep -Seconds 5
            Write-Status "Task restarted"

            if (Test-ProxyHealth) {
                Write-Status "HTTP endpoint is responding"
            }
        }

        'status' {
            $taskInfo = Get-ScheduledTaskInfo -TaskName $TaskName

            Write-Info "ClaudeCodeProxy Task Status"
            Write-Info "============================"
            Write-Host "Task Name: " -NoNewline
            Write-Host $task.TaskName -ForegroundColor Cyan

            Write-Host "State: " -NoNewline
            $stateColor = switch ($task.State) {
                'Running' { 'Green' }
                'Ready' { 'Yellow' }
                'Disabled' { 'Red' }
                default { 'White' }
            }
            Write-Host $task.State -ForegroundColor $stateColor

            Write-Host "Last Run: " -NoNewline
            Write-Host $taskInfo.LastRunTime -ForegroundColor Cyan

            Write-Host "Last Result: " -NoNewline
            if ($taskInfo.LastTaskResult -eq 0) {
                Write-Host "Success (0)" -ForegroundColor Green
            }
            else {
                Write-Host $taskInfo.LastTaskResult -ForegroundColor Red
            }

            Write-Host "Next Run: " -NoNewline
            Write-Host $taskInfo.NextRunTime -ForegroundColor Cyan

            Write-Host "Command: " -NoNewline
            if (Test-ProxyTaskAction -Actions $task.Actions -Expected (Get-ProxyTaskAction -ScriptDir $PSScriptRoot)) {
                Write-Host "Matches expected" -ForegroundColor Green
            }
            else {
                Write-Host "DOES NOT MATCH expected command. Run make install-task to fix." -ForegroundColor Red
            }

            # Checked regardless of task state: the endpoint may be served by a process the task does not own
            Write-Host ""
            & (Join-Path $PSScriptRoot 'proxy-status.ps1')
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
    }

}
catch {
    Write-Error "Action failed: $($_.Exception.Message)"
    exit 1
}
