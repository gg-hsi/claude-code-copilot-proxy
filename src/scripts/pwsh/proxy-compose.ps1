#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Runs Podman Compose for the containerized proxy

.DESCRIPTION
    Dot-sourced by the scripts that work with the proxy containers. The environment variables
    COMPOSE_PROJECT_NAME and PROXY_PORT override the Compose file and .env, which allows a second,
    separate stack.
#>

$script:ComposeRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
# Keeps "Executing external compose provider" out of the output.
$env:PODMAN_COMPOSE_WARNING_LOGS = 'false'

function Invoke-ProxyCompose {
    $envFile = Join-Path $script:ComposeRoot '.env'
    $composeFile = Join-Path $script:ComposeRoot 'services\docker-compose\docker-compose.yml'
    & podman compose --env-file $envFile -f $composeFile @args
}

# ID of a service's container, or nothing when it does not exist.
function Get-ProxyContainerId {
    param([string]$Service)
    return Invoke-ProxyCompose ps -a -q $Service 2>$null | Select-Object -First 1
}

# Runs the Compose file's health check until it passes, without waiting for its next interval.
# False when it does not pass in time, or when the container keeps restarting.
function Wait-ProxyHealthy {
    param([string]$Container, [int]$Minutes = 10)
    $deadline = (Get-Date).AddMinutes($Minutes)
    $restarts = [int](podman inspect $Container --format '{{.RestartCount}}' 2>$null)
    while ((Get-Date) -lt $deadline) {
        podman healthcheck run $Container *> $null
        if ($LASTEXITCODE -eq 0) { return $true }
        if ([int](podman inspect $Container --format '{{.RestartCount}}' 2>$null) - $restarts -ge 2) { return $false }
        Start-Sleep -Seconds 3
    }
    return $false
}

function Stop-WithError {
    param([string]$Message)
    Write-Host "✗ $Message" -ForegroundColor Red
    exit 1
}
