#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Switches the proxy back to its previous image

.DESCRIPTION
    Run by 'make proxy-rollback'. Uses the image that 'make proxy-rebuild' tagged
    claude-copilot-proxy:previous. The database is not restored.

.EXAMPLE
    pwsh src\scripts\pwsh\proxy-rollback.ps1
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-compose.ps1')

$image = 'claude-copilot-proxy:local'
$previous = 'claude-copilot-proxy:previous'

podman image exists $previous
if ($LASTEXITCODE -ne 0) { Stop-WithError 'There is no previous image. make proxy-rebuild keeps one.' }

podman tag $previous $image
Invoke-ProxyCompose up -d proxy
if ($LASTEXITCODE -ne 0) { Stop-WithError 'Starting the proxy on the previous image failed.' }
$id = Get-ProxyContainerId 'proxy'
if (-not (Wait-ProxyHealthy $id)) { Stop-WithError "The proxy did not become healthy. See: podman logs $id" }

Write-Host '✓ The proxy runs the previous image.' -ForegroundColor Green
Write-Host '  services/proxy still has your changes, and the database was not restored'
Write-Host '  (dumps made by make proxy-rebuild are in services/backups).'
