# Disposable native Windows PowerShell 5.1 acceptance of the pinned handoff.
# Uses only Git blobs and generated files. Run from the finalized checkout.
$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -ne 'Desktop' -or $PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) {
    throw 'Run this verification using native Windows PowerShell 5.1 (powershell.exe).'
}
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$doc = Get-Content -Raw -LiteralPath (Join-Path $repo 'docs/FINAL_RECEIPT_STABILIZATION.md') -Encoding UTF8
$blocks = @([regex]::Matches($doc, '(?s)```powershell\r?\n(.*?)\r?\n```') | ForEach-Object { $_.Groups[1].Value })
$prepare = @($blocks | Where-Object { $_.Contains('$archivePaths =') })
$apply = @($blocks | Where-Object { $_.Contains('Write-Host ''All installed runtime hashes') })
$rollback = @($blocks | Where-Object { $_.Contains('$parsedRuntime =') })
if ($prepare.Count -ne 1 -or $apply.Count -ne 1 -or $rollback.Count -ne 1) { throw 'Missing exact handoff procedures' }
$base = [regex]::Match($prepare[0], "(?m)^\`$base = '([0-9a-f]{40})'").Groups[1].Value
if (-not $base) { throw 'Missing baseline commit' }
$root = Join-Path $env:TEMP ('receipt-rollback-51-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
$environment = @{}
foreach ($name in @('LOCALAPPDATA','USERPROFILE','TEMP','RECEIPT_TEST_DATA','RECEIPT_TEST_BACKUP_FILE')) {
    $environment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
function Run-Child([string]$Script, [bool]$Success) {
    $out = Join-Path $root ([guid]::NewGuid().ToString('N') + '.out')
    $err = "$out.err"
    $child = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList @('-NoProfile','-NonInteractive','-File',('"' + $Script + '"')) -WorkingDirectory $repo -Wait -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
    if (($child.ExitCode -eq 0) -ne $Success) {
        throw "Unexpected child exit code $($child.ExitCode). See disposable logs in $root"
    }
}
try {
    $env:LOCALAPPDATA = Join-Path $root 'local app data'
    $env:USERPROFILE = Join-Path $root 'profile'
    $env:TEMP = Join-Path $root 'temp'
    $env:RECEIPT_TEST_DATA = Join-Path $root 'synthetic data'
    $env:RECEIPT_TEST_BACKUP_FILE = Join-Path $root 'backup-path.txt'
    $app = Join-Path $env:LOCALAPPDATA 'DonationReceiptsLive\app'
    $settings = Join-Path $env:LOCALAPPDATA 'DonationReceiptsUI'
    foreach ($path in @($app,$settings,$env:USERPROFILE,$env:TEMP,$env:RECEIPT_TEST_DATA,(Join-Path $env:RECEIPT_TEST_DATA 'empty directory'))) {
        New-Item -ItemType Directory -Force -Path $path | Out-Null
    }
    $dataFile = Join-Path $env:RECEIPT_TEST_DATA 'sample.txt'
    $settingFile = Join-Path $settings 'sample.txt'
    Set-Content -LiteralPath $dataFile -Value 'baseline data' -Encoding UTF8
    Set-Content -LiteralPath $settingFile -Value 'baseline settings' -Encoding UTF8
    $archive = Join-Path $root 'baseline.zip'
    & git -C $repo archive --format=zip "--output=$archive" $base ui
    if ($LASTEXITCODE -ne 0) { throw 'Baseline archive failed' }
    $staging = Join-Path $root 'baseline'
    Expand-Archive -LiteralPath $archive -DestinationPath $staging
    Get-ChildItem -LiteralPath (Join-Path $staging 'ui') -Force | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $app -Recurse -Force }
    $prompts = @'
function Read-Host([string]$Prompt) {
    if ($Prompt -like '*data folder*') { return $env:RECEIPT_TEST_DATA }
    return (Get-Content -Raw -LiteralPath $env:RECEIPT_TEST_BACKUP_FILE).Trim()
}
'@
    $upgradeScript = Join-Path $root 'upgrade.ps1'
    $rollbackScript = Join-Path $root 'rollback.ps1'
    Set-Content -LiteralPath $upgradeScript -Encoding UTF8 -Value ($prompts + "`n" + $prepare[0] + "`n" + $apply[0] + "`n" + 'Set-Content -LiteralPath $env:RECEIPT_TEST_BACKUP_FILE -Value $backup')
    Set-Content -LiteralPath $rollbackScript -Encoding UTF8 -Value ($prompts + "`n" + $rollback[0])
    Run-Child $upgradeScript $true
    $backup = (Get-Content -Raw -LiteralPath $env:RECEIPT_TEST_BACKUP_FILE).Trim()
    $manifestPath = Join-Path $backup 'runtime-manifest.json'
    $manifestBytes = [IO.File]::ReadAllBytes($manifestPath)
    $parsed = ConvertFrom-Json -InputObject (Get-Content -Raw -LiteralPath $manifestPath)
    $runtimeFiles = @(foreach ($file in $parsed) { $file })
    if ($runtimeFiles.Count -ne 12) { throw 'Expected exactly 12 manifest entries' }
    Set-Content -LiteralPath $dataFile -Value 'newer data' -Encoding UTF8
    Set-Content -LiteralPath $settingFile -Value 'newer settings' -Encoding UTF8
    function Assert-NoRollbackWrites {
        if ((Get-Content -LiteralPath $dataFile) -ne 'newer data' -or (Get-Content -LiteralPath $settingFile) -ne 'newer settings') { throw 'Preflight modified the active trees' }
        foreach ($file in $runtimeFiles) {
            if ((Get-FileHash -LiteralPath (Join-Path $app $file.Path) -Algorithm SHA256).Hash -ne $file.After) { throw 'Preflight modified the runtime' }
        }
        if (@(Get-ChildItem -LiteralPath $root -Filter 'synthetic data-before-rollback-*').Count -or @(Get-ChildItem -LiteralPath $env:LOCALAPPDATA -Filter 'DonationReceiptsUI-before-rollback-*').Count) { throw 'Preflight moved an active tree' }
    }
    foreach ($case in @('missing-entry','duplicate-path','bad-target-hash','bad-baseline-hash','unexpected-baseline-hash')) {
        $parsed = ConvertFrom-Json -InputObject (Get-Content -Raw -LiteralPath $manifestPath)
        $bad = @(foreach ($file in $parsed) { $file })
        switch ($case) {
            'missing-entry' { $bad = @($bad | Select-Object -First 11) }
            'duplicate-path' { $bad[1].Path = $bad[0].Path }
            'bad-target-hash' { $bad[0].After = '0' * 64 }
            'bad-baseline-hash' { $bad[0].Before = '0' * 64 }
            'unexpected-baseline-hash' { ($bad | Where-Object { $null -eq $_.Before }).Before = '0' * 64 }
        }
        ConvertTo-Json -InputObject $bad -Depth 4 | Set-Content -LiteralPath $manifestPath -Encoding UTF8
        Run-Child $rollbackScript $false
        Assert-NoRollbackWrites
        [IO.File]::WriteAllBytes($manifestPath, $manifestBytes)
    }
    $absent = Join-Path (Join-Path $backup 'app') ($runtimeFiles | Where-Object { $null -eq $_.Before }).Path
    Set-Content -LiteralPath $absent -Value 'unexpected baseline file'
    Run-Child $rollbackScript $false
    Assert-NoRollbackWrites
    Remove-Item -LiteralPath $absent
    $savedData = Join-Path $backup 'data\sample.txt'
    $oldData = [IO.File]::ReadAllBytes($savedData)
    Set-Content -LiteralPath $savedData -Value 'corrupt backup data'
    Run-Child $rollbackScript $false
    Assert-NoRollbackWrites
    [IO.File]::WriteAllBytes($savedData, $oldData)
    $savedSettings = Join-Path $backup 'settings'
    Move-Item -LiteralPath $savedSettings -Destination (Join-Path $backup 'hidden-settings')
    Run-Child $rollbackScript $false
    Assert-NoRollbackWrites
    Move-Item -LiteralPath (Join-Path $backup 'hidden-settings') -Destination $savedSettings
    Run-Child $rollbackScript $true
    foreach ($file in $runtimeFiles) {
        $path = Join-Path $app $file.Path
        if ($null -eq $file.Before) {
            if (Test-Path -LiteralPath $path) { throw 'New runtime file survived rollback' }
        } elseif ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $file.Before) { throw 'Baseline runtime restoration failed' }
    }
    if ((Get-Content -LiteralPath $dataFile) -ne 'baseline data' -or (Get-Content -LiteralPath $settingFile) -ne 'baseline settings') { throw 'Recovery tree restoration failed' }
    $newerData = @(Get-ChildItem -LiteralPath $root -Filter 'synthetic data-before-rollback-*')
    $newerSettings = @(Get-ChildItem -LiteralPath $env:LOCALAPPDATA -Filter 'DonationReceiptsUI-before-rollback-*')
    if ($newerData.Count -ne 1 -or $newerSettings.Count -ne 1 -or (Get-Content -LiteralPath (Join-Path $newerData[0].FullName 'sample.txt')) -ne 'newer data' -or (Get-Content -LiteralPath (Join-Path $newerSettings[0].FullName 'sample.txt')) -ne 'newer settings') { throw 'Newer trees were not preserved' }
    Write-Host 'WINDOWS_POWERSHELL_51_ROLLBACK_OK (eight rejected preflights; complete fresh-session restore)'
    Write-Host "Disposable fixture and logs: $root"
} finally {
    foreach ($name in $environment.Keys) { [Environment]::SetEnvironmentVariable($name, $environment[$name], 'Process') }
}
