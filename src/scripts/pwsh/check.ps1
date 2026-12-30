#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Checks the files that the unit tests do not cover

.DESCRIPTION
    Run by 'make check' after the unit tests. Parses the PowerShell scripts, validates the proxy's
    Compose file (alone and with rebuild-test.override.yml) and parses copilot-config.yaml. Starts
    no containers and prints no secrets.

.EXAMPLE
    pwsh src\scripts\pwsh\check.ps1
#>

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'proxy-compose.ps1')
Set-Location $script:ComposeRoot
$failed = @()

foreach ($file in Get-ChildItem src/scripts/pwsh/*.ps1) {
    $errors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$null, [ref]$errors)
    if ($errors) {
        Write-Host "  $($file.Name) line $($errors[0].Extent.StartLineNumber): $($errors[0].Message)"
        $failed += 'PowerShell'
    }
}

# 'config' prints the resolved file, secrets included, so only its error stream is kept.
# The second round adds the override that proxy-rebuild.ps1 uses for its test stack.
foreach ($override in @(), @('-f', 'services/docker-compose/rebuild-test.override.yml')) {
    $problems = Invoke-ProxyCompose @override config 2>&1 | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] }
    if ($LASTEXITCODE -ne 0) {
        $secrets = Get-Content .env -ErrorAction SilentlyContinue | ForEach-Object {
            if ($_ -match '^\s*\w*(KEY|PASSWORD|SALT|TOKEN|URL)\w*\s*=\s*["'']?(.{6,}?)["'']?\s*$') { $Matches[2] }
        }
        foreach ($problem in $problems) {
            $line = "$problem"
            foreach ($secret in $secrets) { $line = $line.Replace($secret, '***') }
            Write-Host "  $line"
        }
        $failed += 'Compose'
    }
}

# Only the error and its position are shown: a YAML error also quotes the line, which may hold a secret.
$python = (Test-Path venv/Scripts/python.exe) ? 'venv/Scripts/python.exe' : 'python'
$output = & $python -c "import yaml; yaml.safe_load(open('copilot-config.yaml', encoding='utf-8'))" 2>&1
if ($LASTEXITCODE -ne 0) {
    $output | Where-Object { "$_" -match 'Error:|line \d+, column' } | ForEach-Object { Write-Host "  $_" }
    $failed += 'YAML'
}

if ($failed) {
    Write-Host "✗ Failed: $(($failed | Select-Object -Unique) -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host '✓ PowerShell scripts, Compose files and copilot-config.yaml are valid' -ForegroundColor Green
