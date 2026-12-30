# Delta reissue acceptance

Scope is the Windows application under `ui`. Start from MAIN
`770d5bbfcf2cb3411175abee278b4fe16aa92814`. The separate root CLI and
Claudex are unchanged. No Gmail scan or rebuild is needed.

## Evidence and policy

The old final veto compared **document SHA keys**, then reserved names.
With one source per row and unequal published reporting values, a shared
key would have to reproduce two different reporting values from the same
catalog entry and fresh PDF. The earlier per-row equality check rules that
out for stable inputs. This implicates the naming guard, but the production
role pattern still needs local confirmation. A synthetic lone numeric O
attachment against an unlabelled reissue reproduced two active rows on MAIN.

A lone strict role or repeats of the identical role and stem may pass
generic reissue verification only with both missing and present reporting
evidence among distinct sources. Workbook, catalog, fresh PDF, identity,
optional fields and protection checks still apply. Names never prove
identity. Complementary roles stay with strict O/C processing. Unresolved
claims and conflicting data require review. A shared hash uses the existing
physical-copy checks separately. Never treat a zero repair preview as an audit.

## Windows upgrade after approval

Exit the app, pause scheduled runs, close Excel and make a private verified
backup of the entire data root, installed app and its location settings.
Keep the existing app at the same absolute path under the same Windows user.
The folder path is part of the installation binding. Use a clean separate
Git checkout and PowerShell. Substitute the reviewed SHA and installed
application directory (the one containing start.cmd). Only upgrade the
matching MAIN build. If checks fail stop and restore the app backup.
No dependencies change.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location (Read-Host 'Absolute clean Git checkout folder')
$app = Read-Host 'Absolute installed app folder'
$sha = Read-Host 'Reviewed full commit SHA'
git fetch origin fix/delta-reissue-acceptance
if ($LASTEXITCODE -or (git rev-parse FETCH_HEAD) -ne $sha) { throw 'Unexpected revision' }
$base = '770d5bbfcf2cb3411175abee278b4fe16aa92814'
$files = 'src/sync_workbook.py','src/delta_reconcile.py','web_ui.py','ui.js'
foreach ($file in $files) {
  $dst = Join-Path $app $file
  if ((git hash-object --no-filters -- $dst) -ne (git rev-parse "${base}:ui/$file")) { throw "Different installed build: $file" }
}
$stage = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
git worktree add --detach $stage $sha
if ($LASTEXITCODE) { throw 'Cannot stage upgrade' }
$backup = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory (Join-Path $backup 'src') -Force | Out-Null
foreach ($file in $files) {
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
} finally {
  git worktree remove $stage
}
Set-Location $app
$env:PYTHONPATH = ''
.\.venv\Scripts\python.exe -B -m src.delta_reconcile --audit
```

## Production acceptance

1. Audit before approval and again after each change. Output is aggregate
   per year for configured accounts and MANUAL. Check years and account
   count against the installation. NO_YEARS, AUDIT_INCOMPLETE, missing
   workbooks or missing expected coverage require investigation.
2. For the affected year confirm the two active rows locally. Check
   RESERVED_SINGLE_ROLE (old guard, now eligible), REPEATED_SHA (old hash
   veto), PLAIN (no veto), STRICT_OC (separate copy path), RESERVED_OC or
   DISPUTED_OC (check names locally). PROTECTED_ROW, PROTECTED_CELL, PROTECTED_SOURCE and CLEARED_REPORT
   preserve decisions. PDF_MISMATCH, PUBLISHED_MISMATCH, CATALOG_MISMATCH
   and PDF_CONFLICT require evidence review. Reason counts overlap categories.
   For conflicts, protected or unverified evidence and CROSS_REVIEW inspect
   source documents privately. Do not override protected decisions.
3. Run `.\start.cmd` from the app folder. Select the year and Reports,
   then בדיקת כפילויות beside the source account. Check **every** archived
   and surviving sheet/row against the local PDFs. Cancel unless the entire
   batch is correct. Confirm explicitly and record the snapshot identifier.
   MANUAL and cross-account cases are audit only. An interrupted repair
   requires restoring the matched snapshot as a unit before further work.
4. Confirm one active donation in PRIMARY, COMBINED and the UI, correct
   total reduced by exactly the archived amount(s), verified reporting
   value and representative link. Verify both PDFs, source hashes, archived
   annotations, unrelated donations and decisions. Re-preview for idempotence.
5. Check all other years and accounts. Compare ACCOUNT_ROWS, MANUAL,
   COMBINED_ROWS and UI_ROWS allowing for exclusions and CROSS_CONSOLIDATED.
   CROSS counters count source pairs. CROSS_DISTINCT respects an existing separate-gift decision.
   Inspect consolidated history and every verified, suspicious and review
   group. Resolve SOURCE_MISMATCH, UI_MISMATCH, DUPLICATE_PROVENANCE,
   SHA_IDENTITY_CONFLICT, STALE_OR_MISSING and UI_REVIEW before relying on totals. Document legitimate
   separate gifts. Do not claim acceptance while a discrepancy is unexplained.
