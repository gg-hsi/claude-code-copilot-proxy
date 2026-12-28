#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Logs the proxy container in to GitHub Copilot

.DESCRIPTION
    Run by 'make copilot-login'. Waits until the proxy container is online, then starts the GitHub
    device login inside it: open the printed address and enter the code. The token is kept in the
    copilot-auth volume, so this is needed only once.

.EXAMPLE
    pwsh src\scripts\pwsh\copilot-login.ps1
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-compose.ps1')

$id = Get-ProxyContainerId 'proxy'
if (-not $id -or (podman inspect $id --format '{{.State.Status}}') -ne 'running') {
    Stop-WithError 'The proxy container is not running. Start it with: make task-start'
}
$name = podman inspect $id --format '{{.Name}}'

Write-Host 'Waiting for the proxy to come online...'
if (-not (Wait-ProxyHealthy $name -Minutes 3)) {
    Stop-WithError "The proxy did not come online within 3 minutes. See: podman logs $name"
}

podman exec $name sh -c 'test -s "$GITHUB_COPILOT_TOKEN_DIR/access-token"'
if ($LASTEXITCODE -eq 0) {
    Write-Host '✓ Already logged in to GitHub Copilot.' -ForegroundColor Green
    Write-Host "  To log in again, first remove the token: podman exec $name rm /data/github-copilot/access-token"
    exit 0
}

# A separate process, because the running proxy cannot do a device login. It goes through
# proxy-entrypoint so that it also trusts a CA from corp-ca/.
podman exec $name proxy-entrypoint python -c 'from litellm.llms.github_copilot.authenticator import Authenticator; Authenticator().get_access_token()'
if ($LASTEXITCODE -ne 0) { Stop-WithError 'Copilot login failed.' }
Write-Host '✓ Logged in to GitHub Copilot.' -ForegroundColor Green
