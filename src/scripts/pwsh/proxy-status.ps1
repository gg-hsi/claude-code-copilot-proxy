#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Shows the proxy endpoint and database health

.DESCRIPTION
    Exits 1 when the HTTP endpoint is not responding. Used by make proxy-status and make task-status.

.EXAMPLE
    pwsh src\scripts\pwsh\proxy-status.ps1
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-health.ps1')

$endpointUp = Test-ProxyHealth

Write-Host "HTTP Endpoint: " -NoNewline
if ($endpointUp) {
    Write-Host "Responding" -ForegroundColor Green
}
else {
    Write-Host "Not Responding" -ForegroundColor Red
}

Write-Host "Proxy database: " -NoNewline
switch (Get-ProxyDatabaseState) {
    'connected' { Write-Host "Connected" -ForegroundColor Green }
    'not-configured' { Write-Host "Not configured (database disabled)" -ForegroundColor Yellow }
    'unreachable' { Write-Host "Unknown (proxy not responding)" -ForegroundColor Red }
    default { Write-Host "Not connected ($_)" -ForegroundColor Red }
}

Write-Host "Database container: " -NoNewline
if (Test-DatabaseHealth) {
    Write-Host "Running and Healthy" -ForegroundColor Green
}
else {
    Write-Host "Not Running or Not Ready" -ForegroundColor Yellow
}

# Explicit exit codes: $LASTEXITCODE otherwise reflects the last python health call
if (-not $endpointUp) {
    Write-Host "✗ HTTP endpoint is not responding" -ForegroundColor Red
    exit 1
}
exit 0
