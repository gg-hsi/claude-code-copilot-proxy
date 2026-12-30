#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Entry point of the ClaudeCodeProxy scheduled task

.DESCRIPTION
    Task Scheduler launches this script (see install-login-task.ps1). It waits for Podman, starts
    the proxy containers of services/docker-compose/docker-compose.yml, and copies the proxy's log to
    services/logs until the proxy container stops.

    The image is built only when it is missing. After a change under services/proxy/, run
    'make proxy-rebuild'.
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-compose.ps1')

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
Set-Location $projectRoot
[Console]::OutputEncoding = [Text.Encoding]::UTF8

$logDir = Join-Path $projectRoot 'services\logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$day = Get-Date -Format 'yyyy-MM-dd'
$log = [IO.StreamWriter]::new((Join-Path $logDir "ClaudeCodeProxy_$day.out.log"), $true)
$log.AutoFlush = $true

function Write-Log {
    param([string]$Line)
    $entry = '{0:HH:mm:ss} - {1}' -f (Get-Date), ($Line -replace '\x1b\[[0-9;]*m', '')
    Write-Host $entry
    $log.WriteLine($entry)
}

function Wait-Podman {
    $deadline = (Get-Date).AddMinutes(10)
    # The "Start Podman Machine" logon task, where present, gets this long before we start it here.
    $startAt = (Get-Date).AddSeconds(90)
    while ($true) {
        podman info *> $null
        if ($LASTEXITCODE -eq 0) { return }
        if ((Get-Date) -gt $deadline) { throw 'Podman did not answer within 10 minutes. Check "podman machine list".' }
        if ($startAt -and (Get-Date) -gt $startAt) {
            # Name the default machine: a bare 'podman machine start' looks for 'podman-machine-default'.
            # The list has an empty line for every machine that is not the default.
            $machine = (podman machine list --format '{{if .Default}}{{.Name}}{{end}}' | Where-Object { $_ } | Select-Object -First 1) -replace '\*$', ''
            $startArgs = @('machine', 'start'); if ($machine) { $startArgs += $machine }
            podman @startArgs 2>&1 | ForEach-Object { Write-Log "$_" }
            $startAt = $null
        }
        Start-Sleep -Seconds 5
    }
}

try {
    Write-Log 'Waiting for Podman...'
    Wait-Podman

    $python = Join-Path $projectRoot 'venv\Scripts\python.exe'
    if (Test-Path $python) {
        & $python (Join-Path $projectRoot 'scripts\tasks.py') cleanup-logs 2>&1 | ForEach-Object { Write-Log "$_" }
    }

    Write-Log 'Starting the proxy containers...'
    $since = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    # Names the proxy, so the host database in the same file stays down. Its dependencies start with it.
    Invoke-ProxyCompose up -d proxy 2>&1 | ForEach-Object { Write-Log "$_" }
    if ($LASTEXITCODE -ne 0) { throw "podman compose up failed with exit code $LASTEXITCODE" }

    $id = Get-ProxyContainerId 'proxy'
    if (-not $id) { throw 'The proxy container was not created.' }
    # Follow by name: the name stays the same when the container is rebuilt.
    $name = podman inspect $id --format '{{.Name}}'

    do {
        podman logs -f --since $since $name 2>&1 | ForEach-Object { Write-Log "$_" }
        # 'podman logs -f' ends when the container stops, also for a restart.
        $since = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
        Start-Sleep -Seconds 5
        $state = podman inspect $name --format '{{.State.Status}}' 2>$null
    } while ($state -in 'running', 'restarting')

    Write-Log "The proxy container is no longer running (state: $state)."
}
catch {
    Write-Log "[ERROR] $($_.Exception.Message)"
    Add-Content (Join-Path $logDir "ClaudeCodeProxy_$day.err.log") "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] [ERROR] $($_.Exception.Message)"
    exit 1
}
finally {
    $log.Dispose()
}
