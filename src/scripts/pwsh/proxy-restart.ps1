#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Restarts the proxy container and waits until it is healthy

.DESCRIPTION
    Run by 'make proxy-restart'. Restarts only the proxy container of the Compose stack: postgres
    and redis keep running and the scheduled task is left as it is. Live Claude Code sessions are
    interrupted while the proxy restarts.

.EXAMPLE
    pwsh src\scripts\pwsh\proxy-restart.ps1
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-health.ps1')

$container = Get-ProxyContainerId 'proxy'
if (-not $container) {
    Stop-WithError 'The proxy container does not exist. Start the stack with make task-start first.'
}

Write-Host 'Restarting the proxy container...'
Invoke-ProxyCompose restart proxy
if ($LASTEXITCODE -ne 0) { Stop-WithError 'podman compose restart proxy failed.' }

if (-not (Wait-ProxyHealthy -Container $container)) {
    Stop-WithError 'The proxy did not become healthy within 10 minutes. Check its logs in services\logs.'
}

if (-not (Test-ProxyHealth)) {
    Stop-WithError 'The proxy container is healthy, but its HTTP endpoint is not responding.'
}

Write-Host '✓ Proxy restarted and responding' -ForegroundColor Green
