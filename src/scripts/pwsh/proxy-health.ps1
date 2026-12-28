#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Health checks for the LiteLLM proxy and its database

.DESCRIPTION
    Dot-sourced by task-manager.ps1 and proxy-status.ps1. Calls scripts/tasks.py health for the
    proxy, and checks the database container of the Compose stack.
#>

. (Join-Path $PSScriptRoot 'proxy-compose.ps1')

$script:ProxyProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path

function Invoke-Health {
    param([ValidateSet('proxy', 'proxy-database')][string]$Target)

    $python = Join-Path $script:ProxyProjectRoot 'venv\Scripts\python.exe'
    if (-not (Test-Path $python)) { $python = 'python' }
    $output = & $python (Join-Path $script:ProxyProjectRoot 'scripts\tasks.py') health $Target 2>$null
    $script:HealthOutput = "$output".Trim()
    return ($LASTEXITCODE -eq 0)
}

function Test-ProxyHealth { return Invoke-Health 'proxy' }

function Test-DatabaseHealth {
    $id = Get-ProxyContainerId 'postgres'
    return [bool]($id -and (podman inspect $id --format '{{.State.Health.Status}}' 2>$null) -eq 'healthy')
}

# How the running proxy sees its database (/health/readiness): connected, disconnected, stalled,
# not-configured, shutting-down, unknown or unreachable.
function Get-ProxyDatabaseState {
    $null = Invoke-Health 'proxy-database'
    return $script:HealthOutput
}
