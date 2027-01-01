# Published duplicate repair

The four Windows files below are the entire runtime patch. Keep Gmail and
scheduling off during repair. No production data belongs in tickets or logs.

## Windows upgrade after approval

Exit the app, pause scheduled runs, close Excel and make a private verified
backup of the entire data root, installed app and its location settings.
Keep the existing app at the same absolute path under the same Windows user.
The folder path is part of the installation binding. Use a clean separate
Git checkout and PowerShell. Substitute the reviewed SHA and installed
application directory (the one containing start.cmd). Only upgrade the
matching deployed build at `6cbdfe0`. If checks fail stop and restore the app backup.
No dependencies change.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location (Read-Host 'Absolute clean Git checkout folder')
$app = Read-Host 'Absolute installed app folder'
$sha = Read-Host 'Reviewed full commit SHA'
if ($sha -notmatch '^[0-9a-f]{40}$') { throw 'Expected full SHA' }
git fetch origin fix/production-reconciliation
if ($LASTEXITCODE -or (git rev-parse FETCH_HEAD) -ne $sha) { throw 'Unexpected revision' }
$base = '6cbdfe07e26edf2f788cd47ed928c559e0d22f4d'
$files = 'src/sync_workbook.py','src/delta_reconcile.py','web_ui.py','ui.js'
foreach ($file in $files) {
  $dst = Join-Path $app $file
  if ((git hash-object --no-filters -- $dst) -ne (git rev-parse "${base}:ui/$file")) { throw "Different installed build: $file" }
}
$stage = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
git worktree add --detach $stage $sha
if ($LASTEXITCODE) { throw 'Cannot stage upgrade' }
try {
$backup = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
Write-Host "Keep this private backup path $backup"
New-Item -ItemType Directory (Join-Path $backup 'src') -Force | Out-Null
foreach ($file in $files) {
  if ((git hash-object --no-filters -- (Join-Path $stage "ui/$file")) -ne (git rev-parse "${sha}:ui/$file")) { throw 'Stage mismatch' }
  Copy-Item -LiteralPath (Join-Path $app $file) -Destination (Join-Path $backup $file)
}
try {
 foreach ($file in $files) {
  $src = Join-Path $stage "ui/$file"
  $dst = Join-Path $app $file
  Copy-Item -LiteralPath $src -Destination $dst
  if ((Get-FileHash $src).Hash -ne (Get-FileHash $dst).Hash) { throw 'Copy failed' }
 }
} catch {
  foreach ($file in $files) {
    Copy-Item -LiteralPath (Join-Path $backup $file) -Destination (Join-Path $app $file)
  }
  throw
}
} finally {
  git worktree remove $stage
}
Set-Location $app
$env:PYTHONPATH = ''
.\.venv\Scripts\python.exe -B -m src.delta_reconcile --audit
if ($LASTEXITCODE) { throw 'Incomplete audit' }
```

## Read-only audit

With the app closed, run the following in the installed folder before
upgrade, after upgrade, after each approved repair and after reopening.

```powershell
$env:PYTHONPATH = ''
.\.venv\Scripts\python.exe -B -m src.delta_reconcile --audit
if ($LASTEXITCODE) { throw 'Incomplete audit' }
```

Check all expected years and accounts, including spouse and MANUAL. Stop on
AUDIT_INCOMPLETE, NO_YEARS, missing coverage, pending recovery or inconsistent
evidence. Compare ACCOUNT_ROWS plus MANUAL with COMBINED_ROWS and UI_ROWS,
allowing for exclusions and CROSS_CONSOLIDATED. Inspect UNVERIFIED_SOURCE,
PDF_MISMATCH, CATALOG_MISMATCH, SOURCE_MISMATCH, UI_MISMATCH, UI_REVIEW and
STALE_OR_MISSING locally. Counts can overlap. Zero proposed archives only
means there are no eligible automatic repairs.

## Local acceptance

1. Run `.\start.cmd`, select 2026, Reports and בדיקת כפילויות beside PRIMARY.
   Expect CONTENT_REISSUE and verified in audit, and exactly December 5
   archived into December 2 for the described pair. If any move is unexpected,
   cancel. Verify the workbook is unchanged. Preview again, approve explicitly,
   and retain the snapshot ID privately.
2. Check one active donation for the pair in PRIMARY, COMBINED and UI,
   reporting number and PDF link from the reported copy, total reduced by
   one amount, original hashes and source links, hidden archived annotations,
   unchanged other accounts and remaining donations. Check consolidated
   increased once. Repeat preview should propose no further change for this pair.
3. Select 2025 and repeat the account check. Automatic moves are presented
   first. Reopen after any approved batch. March 7 and 8 are unresolved
   (CONFLICT_OR_INCOMPLETE). Open both PDFs in the comparison and inspect
   printed identifiers and payment evidence privately. If uncertain choose
   להשאיר לבדיקה or close. Never decide from filenames or date and amount alone.
   Choose שתי תרומות נפרדות for separate gifts or אותה תרומה for a single
   gift only with sufficient independent evidence. Check the second prompt
   before approving. If no comparison appears investigate protections, missing
   sources or larger conflict groups. Do not bypass them.
4. Reopen and audit. Separate gifts keep both rows and CONFIRMED_DISTINCT.
   An approved duplicate retains both documents with one active donation
   and a hidden archive. Verify totals and provenance again after the next
   authorized FULL and Delta runs. This procedure does not authorize Gmail.
5. If interrupted, close the application and keep jobs stopped. Preserve
   the failed state. Use the snapshot ID in `delta-repair-pending.json`
   under the private runtime directory. Restore the matched set under
   `report-backups/delta/<id>` according to `snapshot.json`, verifying
   SHA-256 against each listed file relative to the project root. Move aside
   files marked null that were absent before repair. Only after verification
   move the pending marker aside and rerun audit. Keep original PDFs intact.
   If unsure restore the complete matched private backup before restarting.
