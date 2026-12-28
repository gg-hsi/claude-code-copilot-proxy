$hookInput = [Console]::In.ReadToEnd() | ConvertFrom-Json
$filePath = $hookInput.tool_input.file_path

if ($filePath -notmatch '\.ps1$') { exit 0 }
if ($filePath -match '[/\\]scratchpad[/\\]') { exit 0 }
if (-not (Test-Path $filePath)) { exit 0 }

$lines = Get-Content -Path $filePath
$violations = @()
for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match [char]0x2014) {
        $trimmed = $lines[$i].TrimStart()
        if ($trimmed -notmatch '^#') {
            $violations += "Line $($i + 1): $($trimmed)"
        }
    }
}
if ($violations.Count -gt 0) {
    $violationText = $violations -join '; '
    @{
        decision = 'block'
        reason   = "EM-DASH (U+2014) in code in $($filePath). PS 5.1 cannot parse this character in string literals. Use -- instead. Violations: $violationText"
    } | ConvertTo-Json -Depth 2
}
