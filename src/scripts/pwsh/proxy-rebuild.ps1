#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Rebuilds the proxy image and switches the proxy to it

.DESCRIPTION
    Run by 'make proxy-rebuild'. Builds the image, backs up the database, and tries the image in a
    throwaway stack. Only when that is healthy is the proxy switched to it. On any failure the
    proxy keeps, or gets back, the image it was running. That image stays tagged
    claude-copilot-proxy:previous for 'make proxy-rollback'.

    The throwaway stack starts with an empty database, so it does not test upgrading the data.

    It stops before building when the Podman VM has less than 1.5 GiB of memory available. The
    throwaway stack runs with a higher oom_score_adj than the proxy, so that the kernel kills it
    first when memory runs out.

.EXAMPLE
    pwsh src\scripts\pwsh\proxy-rebuild.ps1
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-compose.ps1')
Set-Location $script:ComposeRoot

$image = 'claude-copilot-proxy:local'
$previous = 'claude-copilot-proxy:previous'
$testProject = 'copilot-proxy-rebuild-test'
$failureLog = 'services/logs/proxy-rebuild-failed.log'
$requiredMemoryGiB = 1.5

function Save-ProxyLog {
    param([string]$Container)
    New-Item -ItemType Directory -Force -Path (Split-Path $failureLog) | Out-Null
    podman logs $Container *> $failureLog
    Write-Host "  Its log is in $failureLog"
}

$live = Get-ProxyContainerId 'proxy'
$database = Get-ProxyContainerId 'postgres'
if (-not $live -or -not $database -or (podman inspect $database --format '{{.State.Status}}') -ne 'running') {
    Stop-WithError 'The proxy stack is not running. Start it with: make task-start'
}
$runningImage = podman inspect $live --format '{{.Image}}'

# The build and the throwaway stack run beside the proxy. 'podman info' reports free memory, not
# available memory, so the figure is read in the database container, which shows the VM's.
$meminfo = (podman exec $database cat /proc/meminfo) -join "`n"
if ($LASTEXITCODE -ne 0 -or $meminfo -notmatch '(?m)^MemAvailable:\s+(\d+) kB') {
    Stop-WithError 'Cannot read the available memory of the Podman VM. Nothing was changed.'
}
$availableGiB = [long]$Matches[1] / 1MB   # KiB / 1024^2
if ($availableGiB -lt $requiredMemoryGiB) {
    Stop-WithError ('Only {0:N2} GiB of memory is available in the Podman VM; a rebuild needs {1:N2} GiB. Closing Claude Code sessions stops any SonarQube containers and frees their memory. Nothing was changed.' -f $availableGiB, $requiredMemoryGiB)
}

Write-Host 'Building the image...'
Invoke-ProxyCompose build proxy
if ($LASTEXITCODE -ne 0) { Stop-WithError 'The build failed. The proxy is unchanged.' }
if ((podman image inspect $image --format '{{.Id}}') -eq $runningImage) {
    Write-Host '✓ The proxy already runs this image; nothing to switch.' -ForegroundColor Green
    exit 0
}

# The new image now has the tag that the next start uses, so every way out of this block that is
# not a successful switch has to restore it (also Ctrl+C, hence 'finally').
podman tag $runningImage $previous
$switched = $false
$deployed = $false
try {
    $dump = 'services/backups/copilot-proxy-{0:yyyyMMdd-HHmmss}.dump' -f (Get-Date)
    New-Item -ItemType Directory -Force -Path (Split-Path $dump) | Out-Null
    Write-Host "Backing up the database to $dump..."
    podman exec $database sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/rebuild.dump'
    if ($LASTEXITCODE -ne 0) { throw 'The database backup failed.' }
    podman cp "${database}:/tmp/rebuild.dump" $dump
    if ($LASTEXITCODE -ne 0) { throw 'Copying the database backup failed.' }
    podman exec $database rm /tmp/rebuild.dump

    Write-Host 'Trying the new image in a separate stack...'
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $freePort = $listener.LocalEndpoint.Port
    $listener.Stop()
    $savedPort = $env:PROXY_PORT
    $env:PROXY_PORT = $freePort
    try {
        Invoke-ProxyCompose -f services/docker-compose/rebuild-test.override.yml -p $testProject up -d proxy
        if ($LASTEXITCODE -ne 0) { throw 'The test stack did not start.' }
        $test = Invoke-ProxyCompose -p $testProject ps -a -q proxy 2>$null | Select-Object -First 1
        if (-not (Wait-ProxyHealthy $test)) {
            Save-ProxyLog $test
            throw 'The new image did not become healthy.'
        }
    }
    finally {
        # -p keeps this away from the proxy's own containers. 'down -v' is not used: the Compose file also
        # declares the host database's volume, so the test stack's two volumes are removed by name.
        Invoke-ProxyCompose -p $testProject down
        podman volume rm -f "${testProject}_postgres-data" "${testProject}_copilot-auth" *> $null
        $env:PROXY_PORT = $savedPort
    }

    Write-Host 'Switching the proxy to the new image...'
    $switched = $true
    Invoke-ProxyCompose up -d proxy
    if ($LASTEXITCODE -ne 0) { throw 'Starting the proxy on the new image failed.' }
    $live = Get-ProxyContainerId 'proxy'
    if (-not (Wait-ProxyHealthy $live)) {
        Save-ProxyLog $live
        throw 'The proxy did not become healthy on the new image.'
    }
    $deployed = $true
}
catch {
    Write-Host "✗ $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    if (-not $deployed) {
        podman tag $previous $image
        if ($switched) {
            Write-Host 'Restoring the previous image...'
            Invoke-ProxyCompose up -d proxy
            if (Wait-ProxyHealthy (Get-ProxyContainerId 'proxy')) {
                Write-Host "The proxy runs the previous image again. If it misbehaves, the database dump is $dump"
            }
            else {
                Write-Host "✗ The proxy is not healthy on the previous image either. The database dump is $dump" -ForegroundColor Red
            }
        }
        else {
            Write-Host 'The proxy is unchanged.'
        }
    }
}

if (-not $deployed) { exit 1 }
Write-Host '✓ The proxy runs the new image. Undo with: make proxy-rollback' -ForegroundColor Green
