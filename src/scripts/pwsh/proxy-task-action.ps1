#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Single definition of the command the ClaudeCodeProxy scheduled task must run

.DESCRIPTION
    Dot-sourced by install-login-task.ps1 (registers the task with this action) and
    task-manager.ps1 (checks that the registered task still runs it).
#>

function Get-ProxyTaskAction {
    param([Parameter(Mandatory = $true)][string]$ScriptDir)

    $projectRoot = (Get-Item (Join-Path $ScriptDir '..\..\..')).FullName
    $wrapperScript = Join-Path $ScriptDir 'make-start-wrapper.ps1'
    # Task Scheduler cannot launch the Store/WindowsApps 'pwsh.exe' alias (fails with 0x80070002), so use the real install path
    [pscustomobject]@{
        Execute          = Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe'
        Arguments        = "-WindowStyle Hidden -ExecutionPolicy Bypass -File `"$wrapperScript`""
        WorkingDirectory = $projectRoot
    }
}

function Test-ProxyTaskAction {
    param($Actions, [Parameter(Mandatory = $true)]$Expected)

    $list = @($Actions)
    return ($list.Count -eq 1 -and
        $list[0].Execute -eq $Expected.Execute -and
        $list[0].Arguments -eq $Expected.Arguments -and
        $list[0].WorkingDirectory -eq $Expected.WorkingDirectory)
}
