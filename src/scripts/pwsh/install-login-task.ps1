#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Installs ClaudeCodeProxy as a user login task

.DESCRIPTION
    Creates (or replaces) a Task Scheduler task that:
    - Starts automatically when you log into Windows
    - Runs with your user credentials (access to GitHub Copilot)
    - Restarts on failure
    - Runs in the background

.EXAMPLE
    pwsh src\scripts\pwsh\install-login-task.ps1
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-task-action.ps1')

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

function Write-Warning {
    param([string]$Message)
    Write-Host "⚠ $Message" -ForegroundColor Yellow
}

function Test-AdminPrivileges {
    $currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($currentUser)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

try {
    Write-Info "Installing ClaudeCodeProxy as a User Login Task"
    Write-Info "================================================"
    Write-Info ""

    # Check for admin privileges (needed to create a task that runs with highest privileges)
    if (-not (Test-AdminPrivileges)) {
        Write-Error "This script requires Administrator privileges."
        Write-Info "Right-click PowerShell and select 'Run as Administrator'"
        exit 1
    }

    $TaskName = "ClaudeCodeProxy"
    $expected = Get-ProxyTaskAction -ScriptDir $PSScriptRoot
    if (-not (Test-Path $expected.Execute)) {
        throw "PowerShell 7 not found at $($expected.Execute). Install it from https://aka.ms/powershell"
    }

    # Step 1: Remove existing scheduled task if present
    Write-Info "Step 1: Checking for existing scheduled task..."
    $existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existingTask) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Status "Removed existing scheduled task"
    }

    # Step 2: Create new scheduled task
    Write-Info "Step 2: Creating scheduled task..."

    # Task action - run the wrapper script with pwsh
    $action = New-ScheduledTaskAction `
        -Execute $expected.Execute `
        -Argument $expected.Arguments `
        -WorkingDirectory $expected.WorkingDirectory

    # Task trigger - at user logon
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

    # Task settings
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit (New-TimeSpan -Days 365)

    # Task principal - run as current user with highest privileges
    $principal = New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME `
        -LogonType Interactive `
        -RunLevel Highest

    # Register the task
    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Description "LiteLLM proxy for Claude Code GitHub Copilot integration" `
        -Force | Out-Null

    # Enforce the command: read back what Task Scheduler stored and fail if it differs
    $registered = Get-ScheduledTask -TaskName $TaskName
    if (-not (Test-ProxyTaskAction -Actions $registered.Actions -Expected $expected)) {
        throw "Registered task '$TaskName' does not run the expected command. Expected: $($expected.Execute) $($expected.Arguments) (in $($expected.WorkingDirectory))"
    }

    Write-Status "Scheduled task created (action verified)"

    # Step 3: Start the task immediately
    Write-Info "Step 3: Starting the task..."
    Start-ScheduledTask -TaskName $TaskName
    Start-Sleep -Seconds 5

    # Step 4: Verify it's running
    Write-Info "Step 4: Verifying task is running..."
    $task = Get-ScheduledTask -TaskName $TaskName
    $taskInfo = Get-ScheduledTaskInfo -TaskName $TaskName

    Write-Host ""
    Write-Host "Task Status: " -NoNewline
    if ($task.State -eq 'Running') {
        Write-Host "RUNNING" -ForegroundColor Green
    }
    else {
        Write-Host $task.State -ForegroundColor Yellow
    }

    # Test HTTP endpoint (URL and TLS settings come from .env through tasks.py)
    Start-Sleep -Seconds 5
    Write-Info "Testing HTTP endpoint..."
    $projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
    & (Join-Path $projectRoot 'venv\Scripts\python.exe') (Join-Path $projectRoot 'scripts\tasks.py') health proxy
    if ($LASTEXITCODE -eq 0) {
        Write-Status "HTTP endpoint is responding!"
    }
    else {
        Write-Info "HTTP endpoint not responding yet (this is normal, wait 30 seconds)"
    }

    Write-Info ""
    Write-Status "✨ Installation complete!"
    Write-Info ""
    Write-Info "Configuration:"
    Write-Info "  • Type: Scheduled Task"
    Write-Info "  • Trigger: Starts when you log into Windows"
    Write-Info "  • User: Runs as $env:USERNAME"
    Write-Info "  • Auto-restart: Up to 3 times (1-minute intervals)"
    Write-Info "  • GitHub Auth: Uses your credentials automatically"
    Write-Info ""
    Write-Info "Management:"
    Write-Info "  • View status: Get-ScheduledTask -TaskName ClaudeCodeProxy"
    Write-Info "  • Start manually: Start-ScheduledTask -TaskName ClaudeCodeProxy"
    Write-Info "  • Stop: Stop-ScheduledTask -TaskName ClaudeCodeProxy"
    Write-Info "  • Remove: Unregister-ScheduledTask -TaskName ClaudeCodeProxy"
    Write-Info ""
    Write-Info "Next reboot: Task will start automatically when you log in!"

}
catch {
    Write-Error "Installation failed: $($_.Exception.Message)"
    Write-Info ""
    Write-Info "If you see errors, check:"
    Write-Info "1. You're running PowerShell as Administrator"
    Write-Info "2. Task Scheduler service is running"
    exit 1
}
