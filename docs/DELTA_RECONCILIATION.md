# Windows upgrade and offline Delta repair

Upgrade from v0.1.1-beta (aa8bae2) using the reviewed fix commit. Verify files against that fix commit. The repair operates on the current Windows user's configured local household, one mailbox and year at a time. No Gmail sync is needed.

1. Record the application path, data path, current account names and scheduled task settings. Pause automatic runs, finish pending reviews, exit the UI and close Excel. Keep other users and sync clients out until verification finishes.
2. Make a private, access-controlled backup of the entire application directory, the entire data directory (including hidden files, accounts, runtime, manifests, receipts, reports and submissions), and the installation settings in %LOCALAPPDATA%\DonationReceiptsUI. Verify file counts and SHA256 hashes, and confirm you can restore the backup. Keep credentials and donor information local. Never publish the backup.
3. Keep the same application path and Windows profile. With the app stopped, install only the reviewed changes to src\sync_workbook.py, src\private_runtime.py and src\delta_reconcile.py from the release's ui directory. Verify hashes against the reviewed build. Keep the existing virtual environment and settings. Never unpack a release over the data tree. For legacy installations with data inside the app, preserve all data folders in place.
4. In PowerShell in the installed application directory, preview each affected account and year. Replace primary and 2026 as needed.

   ```powershell
   .\.venv\Scripts\python.exe -B -m src.delta_reconcile primary 2026
   ```

5. A zero count means no verified repair was proposed. Investigate any remaining discrepancies manually. For a proposal, compare each archive and survivor worksheet and row with the backup, both PDFs, reporting numbers, notes, manual corrections and expected year total. Do not proceed on ambiguity. Close Excel. Only after approving the entire list, substitute the exact preview token below.

   ```powershell
   .\.venv\Scripts\python.exe -B -m src.delta_reconcile primary 2026 --approve TOKEN
   ```

6. Check the private recovery set in runtime\users\local\report-backups\delta under the returned snapshot ID. Its snapshot.json lists original hashes and marks absent files with null. Check the verified workbook backup in runtime\users\local\report-backups under the account and year. Confirm the original rows remain hidden with their corrections, all source hashes and PDF files remain available, and the survivor opens the intended receipt. Confirm PRIMARY, COMBINED and the UI each count the donation once and show the expected tax number. Check for warnings, pending COMBINED work and review items. Repeat the preview and expect zero changes. Re-enable scheduled runs only after verification.

**Recovery** — A stale token requires a new preview. Workbook replacement is atomic per workbook. The catalog, Delta queue and COMBINED update separately. On any interrupted apply, error, pending output or incorrect result, leave automation off, stop the app, preserve the failed state privately, and restore the complete matched application, data and settings snapshot to the original paths. Verify hashes and totals before resuming. An interrupted write leaves delta-repair-pending.json in the user runtime and blocks new operations using the household lock. Do not delete the marker to bypass recovery. Restoring just one workbook can leave the ledger inconsistent.
