#!/usr/bin/env pwsh
# Stops the LiteLLM proxy started by 'make start'. Windows-only. The ClaudeCodeProxy scheduled task
# runs the proxy in a container: stop that one with 'make task-stop'.

$ErrorActionPreference = 'Stop'
$ProxyPort = 4444
$PythonNames = @('python.exe', 'pythonw.exe')

function Test-Administrator {
    $principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

Write-Output 'Stopping LiteLLM proxy processes...'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
# Match either path separator: older starts passed the launcher path with forward slashes.
$launcher = [regex]::Escape((Join-Path $projectRoot 'scripts\litellm_launcher.py')) -replace '\\\\', '[\\/]'
$targets = @{}
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -in $PythonNames -and
    $_.CommandLine -and $_.CommandLine -match $launcher -and
    $_.CommandLine -match 'copilot-config\.yaml'
} | ForEach-Object { $targets[[int]$_.ProcessId] = $_ }

# Elevated (scheduled task) instances hide their command line from a non-elevated shell, so also
# follow the process listening on the proxy port up through its python ancestors.
$listenerPid = Get-NetTCPConnection -LocalPort $ProxyPort -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty OwningProcess
$current = if ($listenerPid) { Get-CimInstance Win32_Process -Filter "ProcessId=$listenerPid" -ErrorAction SilentlyContinue }
while ($current -and $current.Name -in $PythonNames) {
    $targets[[int]$current.ProcessId] = $current
    $current = Get-CimInstance Win32_Process -Filter "ProcessId=$($current.ParentProcessId)" -ErrorAction SilentlyContinue
}

if ($targets.Count -eq 0) {
    Write-Output 'No matching LiteLLM proxy process found.'
    return
}

$unreadable = @($targets.Values | Where-Object { -not $_.ExecutablePath })
if ($unreadable.Count -gt 0 -and -not (Test-Administrator)) {
    throw 'The proxy runs elevated (scheduled task). Run make stop from an Administrator shell.'
}

foreach ($proc in $targets.Values) {
    # The venv python.exe redirector and its child share a command line; stopping one can end the other.
    try {
        Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop
        Write-Output "Stopped PID $($proc.ProcessId)"
    }
    catch {
        if (Get-Process -Id $proc.ProcessId -ErrorAction SilentlyContinue) { throw }
    }
}

if (Get-NetTCPConnection -LocalPort $ProxyPort -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $ProxyPort is still in use after stopping the proxy"
}

Write-Output 'OK Processes stopped'
