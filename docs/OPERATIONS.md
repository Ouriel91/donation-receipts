# Operations

Use a configured user from [Getting started](GETTING_STARTED.md). Run from the public checkout root in Windows PowerShell. Every product command selects a user; source account and report year are separate scopes. Real Gmail, registry refresh, and Section 46 live checks use external services, even when a command is described as a preview.

## Annual and incremental runs

Annual Product runs PRIMARY for each configured account, POTENTIAL for the requested arrival year, MANUAL for the requested report year, then COMBINED. The launcher requires an explicit year **for Product**; other actions such as Manual and Combined default to the current year, so supply -Year deliberately for them too:

~~~powershell
.\scripts\Run-DonationReceipts.ps1 -Action Product -User sample -Year 2026
~~~

The direct CLI also supports selecting one account for annual Product:

~~~powershell
.\.venv\Scripts\python.exe -m src.main --mode product --user sample --account primary --year 2026
~~~

Routine ProductDelta plans all configured accounts and routes verified donation dates into affected years, including earlier years.

~~~powershell
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample -Plan
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample
~~~

If Plan lists `discovery_floor_required`, initialize each affected account with `-Account` and an authorized `-DiscoveryFloor`. These options also authorize an explicit earlier backfill for one account. Plan reads local state. Execution revalidates under a per-user lock. [Account initialization instructions](GETTING_STARTED.md#incremental-first)

PRIMARY coverage is maintained per account and query scope as completed, bounded intervals. A completed annual Full contributes its actual durable discovery interval. The saved per-account floor defines routine discovery scope. A manifest entry, report timestamp, or previous exit code does not prove arbitrary mailbox coverage. ProductDelta replays overlap, keeps pending work in private queues, and cannot guarantee discovery of a message delayed by Gmail search indexing. Run periodic annual Product checks as an additional safety net.

| Status or exit | Operator meaning |
| --- | --- |
| 0 with plan_only | Local plan completed; no Gmail or financial writes. |
| 0 with success | Coordinated stages completed. Inspect report and evidence. |
| 0 with success_with_pending | Work was durably queued for review or retry; inspect pending counts. |
| 2 with partial | A retryable or unavailable stage needs recovery; inspect the stage summary and rerun after the cause is resolved. Invalid CLI arguments also use 2. |
| 1 with failed status or setup error | Setup, lock, ownership, integrity, or storage failure; preserve state and investigate before retrying. ProductDelta runtime failures can emit JSON with status failed; setup errors and annual Product failures can be plain text. |
| 130 | Interactive interruption; earlier committed stages may remain durable. |

These product exit meanings follow the CLI and [Windows ProductDelta contract](PRODUCTDELTA-WINDOWS.md). Standalone commands have their own output and error handling.

## Inspect reports

For a user named sample, an account named primary, and year 2026:

| Report | Default path | Purpose |
| --- | --- | --- |
| PRIMARY | reports/sample/primary/2026/donation_summary_2026.xlsx | Accepted Gmail PDF rows and annual metrics for that account. |
| POTENTIAL | reports/sample/manual/2026/potential_receipts_2026.xlsx | Candidate Gmail messages by **arrival** year, shared across configured accounts; review queue, not donation totals. |
| MANUAL | reports/sample/manual/2026/manual_receipts_2026.xlsx | Accepted local PDFs, with review state kept separately. |
| COMBINED | reports/sample/combined/2026/donation_2026_combined.xlsx | Annual effective source publications, cross-source deduplication, and provenance. |

Older POTENTIAL workbooks may exist under reports/sample/<account>/<year>/; the standalone relocation option is controlled in the CLI. The workbook's Hebrew right-to-left monthly sheets, source links, summary metrics, warnings, and provenance need review against actual PDFs. Local file links may need regeneration if receipt folders move. Amounts in unresolved duplicate groups are provisional.

### Review classifications

PRIMARY summary rows use ready, warning, and critical. Missing amount, receipt date, receipt number, or organization registration number is critical, as is a donor mismatch. From report year 2026 onward, a missing tax report number is a warning when no critical condition applies. An undetected configured donor or missing organization name can also warn. Suspected duplicates stay for review and can be raised to warning. The console usability percentage is the share of donation rows classed ready or warning **after consolidation**; it is not extraction accuracy, eligibility, or a statement that a warning is resolved.

## Manual PDF intake

Place PDFs in the selected user's manual inbox, keep a separate backup, and run MANUAL for the intended report year. Intake hashes and inspects each PDF, moves accepted sources into year/month folders, and sends uncertain sources to a review folder. The command consumes inbox files; confirm the copied file and year first.

~~~powershell
New-Item -ItemType Directory -Force -Path receipts/sample/manual/inbox | Out-Null
Copy-Item -LiteralPath 'C:\path\to\receipt.pdf' -Destination receipts/sample/manual/inbox/
.\scripts\Run-DonationReceipts.ps1 -Action Manual -User sample -Year 2026
.\scripts\Run-DonationReceipts.ps1 -Action Combined -User sample -Year 2026
~~~

Accepted MANUAL files are stored by the donation year evidenced by the PDF; the standalone MANUAL command publishes the requested report year. If a file belongs to another year, publish that year separately or use ProductDelta, which scans all affected years. Ambiguous date or identity remains for review. A manual file can duplicate an existing Gmail source; matching bytes or verified identity are handled conservatively. Duplicate submissions and protected corrections are not silently discarded. Use the direct CLI's --mode manual --user sample --year 2026 --diagnose-review for controlled review diagnostics. Review decisions, inclusion exclusions, and fresh extraction have dedicated CLI flags; inspect [the manual implementation](../src/manual_receipts.py) and [product policy](PRODUCT-POLICY.md) before applying a correction.

### Retry extraction and resolve confirmed duplicates

The extractor recognizes complete Hebrew donation titles with a number before the two title words, in either supported word order. It handles reversed Hebrew characters and non-breaking spaces while preserving leading zeros and separating receipt numbers from tax confirmations. Use `-Options @('--retry-review')` with the standalone MANUAL action to retry eligible queued PDFs after an extraction update. The retry inspects all eligible items and publishes the requested report year.

Use the MANUAL review sheet to select the duplicate and its accepted original. Run resolution for the accepted original’s report year. For a byte-identical repeat, use the duplicate’s SHA-256 followed by `:duplicate` as the review item ID. For different bytes, use the review PDF’s SHA-256 as the review item ID and add `--confirm-logical-duplicate` after confirming both PDFs describe the same donation.

~~~powershell
$options = @('--resolve-manual-duplicate', $reviewItemId, $acceptedSha, 'Confirmed duplicate after source review')
.\scripts\Run-DonationReceipts.ps1 -Action Manual -User $user -Year $reportYear -Options $options
~~~

The resolution checks both stored PDFs and one active indexed MANUAL publication under the selected user’s operational lock. Different-byte copies also require a complete, compatible financial identity. A successful decision records the reason and source references in the private intake ledger and preserves both PDFs and the accepted publication. The command reports `manual_duplicate_resolved=1` for a new resolution and `0` when an existing resolution is verified again. Refresh each affected MANUAL workbook to clear the item from its review sheet.

## Registry and Section 46

Registry identity uses the required official public CSV cache. Refresh it separately with the [bootstrap and refresh commands](GETTING_STARTED.md#4-bootstrap-organization-reference-data). Registry sync exits 1 and reports unavailable when it cannot refresh; inspect the local state before a product run. A registry match identifies an organization; it does **not** establish Section 46 approval.

The optional scheduling/task-scheduler.ps1 helper writes a registry-task XML file under the checkout's runtime/registry directory. Passing -Install **registers the task immediately**. The task action calls src.registry_sync without --root and does not pin a custom DONATION_RECEIPTS_REGISTRY_ROOT; confirm that the scheduled environment selects the same registry root as product runs before installing it. The task does not call scheduling/weekly-registry.ps1.

Section 46 status is based on separate private, source-bound official evidence and a donation date. It may be approved, denied, unknown, stale, or ambiguous. The live lookup has a private cache and bounded freshness; relevant rechecks can be coordinated during product work. The standalone python -m src.section46_cli entry point takes --registration-number and --donation-date; importing an operator-attested historical interval also requires --evidence and its digest-bound --document. Do not infer tax eligibility from a green workbook cell or a registry hit. See [Architecture](ARCHITECTURE.md#registry-and-section-46-evidence).

## Windows scheduling

Use Windows PowerShell with the Windows ScheduledTasks module, from the checkout root and under the Windows account that will run the task. First complete a successful interactive ProductDelta run for the selected user, with a floor if needed, and authorize every configured mailbox. Then confirm an ordinary ProductDelta run works without a floor. Use the same runtime and registry roots for interactive and scheduled runs.

The scheduled launcher uses saved discovery floors. After adding a mailbox, initialize that account interactively with `-Account` and `-DiscoveryFloor` before the next trigger. The task runs only while its configured Windows account is signed in. StartWhenAvailable permits a delayed start for an eligible missed trigger. Check the next run time and logs after a missed run. [Microsoft task logon types](https://learn.microsoft.com/en-us/windows/win32/taskschd/principal-logontype) · [Microsoft StartWhenAvailable reference](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-startwhenavailable)

### Prepare and inspect the definition

ProductDelta preparation returns an in-memory object with a task name and a Windows task definition. Keep `-ProductDelta` in the command. Omitting it immediately registers a legacy standalone Delta task. ProductDelta preparation requires an explicit `-At` and rejects `-Account`.

Run the preparation, registration, and verification blocks in the same PowerShell session so the variables carry forward. The example uses default roots when their environment variables are unset. Supply the same absolute paths used by your interactive runs if you override them. Set the first daily trigger after your planned manual test window. The example chooses two hours from preparation time.

~~~powershell
$user = 'sample'
$privateRoot = $env:DONATION_RECEIPTS_PRIVATE_ROOT
if ($null -eq $privateRoot) {
    $privateRoot = Join-Path (Get-Location) 'runtime'
}
$registryRoot = $env:DONATION_RECEIPTS_REGISTRY_ROOT
if ($null -eq $registryRoot) {
    $registryRoot = Join-Path $env:LOCALAPPDATA 'DonationReceiptsRuntime\registry'
}
$at = (Get-Date).AddHours(2)
$task = .\scripts\Register-DonationReceiptsDelta.ps1 -ProductDelta -User $user -At $at -PrivateRoot $privateRoot -RegistryRoot $registryRoot
$taskName = $task.TaskName
$taskPath = '\'
$taskName
$task.Definition.Actions | Select-Object Execute, Arguments, WorkingDirectory
$task.Definition.Triggers | Select-Object Enabled, StartBoundary, DaysInterval
$task.Definition.Principal | Select-Object UserId, LogonType, RunLevel
$task.Definition.Settings | Select-Object MultipleInstances, StartWhenAvailable, WakeToRun, DisallowStartIfOnBatteries, StopIfGoingOnBatteries
~~~

Confirm the action points to the intended checkout and names the intended user. To inspect the opaque root arguments, decode them locally and compare the result with your intended absolute paths.

~~~powershell
$pattern = '-ScheduledPrivateRoot\s+(\S+)\s+-ScheduledRegistryRoot\s+(\S+)$'
$roots = [regex]::Match($task.Definition.Actions[0].Arguments, $pattern)
if (-not $roots.Success) { throw 'Expected ProductDelta root arguments were not found.' }
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($roots.Groups[1].Value))
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($roots.Groups[2].Value))
~~~

The definition uses the current interactive Windows identity and limited privileges, runs daily, starts when available, skips overlapping instances, allows battery operation, and leaves wake disabled.

### Register and inspect the task

Registration activates the daily trigger. Check for an existing task with the same name in the root task folder and inspect it before deciding whether to change it. The example omits -Force and stops on a registration error. Verify the stored definition and next run time before proceeding. [Microsoft Register-ScheduledTask reference](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/register-scheduledtask)

~~~powershell
$existing = Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction SilentlyContinue
if ($existing) {
    $existing | Select-Object TaskName, TaskPath, State
    throw 'A task with this name already exists. Inspect it before making changes.'
}
Register-ScheduledTask -TaskName $taskName -TaskPath $taskPath -InputObject $task.Definition -ErrorAction Stop
$registered = Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction Stop
$registered | Select-Object TaskName, TaskPath, State
$registered.Actions | Select-Object Execute, Arguments, WorkingDirectory
$registered.Triggers | Select-Object Enabled, StartBoundary, DaysInterval
$registered.Principal | Select-Object UserId, LogonType, RunLevel
Get-ScheduledTaskInfo -TaskName $taskName -TaskPath $taskPath |
    Select-Object NextRunTime, LastRunTime, LastTaskResult
~~~

### Run once and verify the result

An on-demand start is a live ProductDelta run. It reads Gmail and can update reports. Pick a time away from the next daily trigger, close receipt workbooks, stop overlapping writers for this user, and stay signed in. Start-ScheduledTask requests an asynchronous run. [Microsoft Start-ScheduledTask reference](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/start-scheduledtask)

~~~powershell
$state = (Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction Stop).State
if ($state -ne 'Ready') { throw "Expected an idle enabled task. Current state: $state" }
$previous = Get-ScheduledTaskInfo -TaskName $taskName -TaskPath $taskPath -ErrorAction Stop
$previous | Select-Object LastRunTime, LastTaskResult
$requestedAt = Get-Date
Start-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction Stop
~~~

Recheck the next block until LastRunTime advances past the previous value and the task is no longer Running or Queued. A result shown before that can belong to an earlier run. The scheduler status 267009 (0x41301) means the task is running. After a completed launcher run, LastTaskResult carries its exit code. [Microsoft Get-ScheduledTaskInfo reference](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/get-scheduledtaskinfo) · [Microsoft task status codes](https://learn.microsoft.com/en-us/windows/win32/taskschd/task-scheduler-error-and-success-constants)

~~~powershell
Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath | Select-Object State
Get-ScheduledTaskInfo -TaskName $taskName -TaskPath $taskPath |
    Select-Object LastRunTime, LastTaskResult, NextRunTime
$logDirectory = Join-Path $privateRoot ('users\{0}\logs' -f $user.ToLowerInvariant())
Get-ChildItem -LiteralPath $logDirectory -Filter 'product-delta-*.log' -File -ErrorAction Stop |
    Where-Object { $_.LastWriteTime -ge $requestedAt } |
    Sort-Object LastWriteTime -Descending |
    Select-Object Name, LastWriteTime, Length
~~~

On first use the log directory may be absent until the wrapper starts. Recheck after the task finishes. Open the matching stdout and stderr files with the same timestamp and unique run suffix. Read the ProductDelta JSON status and stage counts alongside LastTaskResult. Exit zero can include durable pending work. If no new log pair was created, check Task Scheduler history if enabled, the stored action, source manifest, and root access before retrying. Keep task arguments and logs private.

### Disable the schedule or recover a stalled run

Disable future triggers and confirm the task shows Disabled. This block can run in a fresh shell. Replace sample with your configured user identifier and confirm the name and folder match the registered task. [Microsoft Disable-ScheduledTask reference](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/disable-scheduledtask)

~~~powershell
$user = 'sample'
$taskName = "DonationReceipts-$($user.ToLowerInvariant())-ProductDelta"
$taskPath = '\'
Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction Stop |
    Select-Object TaskName, TaskPath, State
Disable-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction Stop
Get-ScheduledTask -TaskName $taskName -TaskPath $taskPath | Select-Object TaskName, State
~~~

Disabling future triggers is separate from stopping an active instance. Prefer letting a healthy run finish. A missing token or failed refresh can open a browser and hold the user lock while waiting. If a run stalls, inspect its logs and stop that instance. [Microsoft Stop-ScheduledTask reference](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/stop-scheduledtask)

~~~powershell
Stop-ScheduledTask -TaskName $taskName -TaskPath $taskPath -ErrorAction Stop
~~~

Confirm the selected user's child ProductDelta process has exited before reauthorizing interactively. In the same shell, under the task's Windows account, check for surviving children. This query displays only process IDs. If command lines are unavailable, verify the child in Task Manager before proceeding.

~~~powershell
$childPattern = '\bsrc\.main\s+--mode\s+product-delta\s+--user\s+' +
    [regex]::Escape($user) + '(?:\s|$)'
Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction Stop |
    Where-Object { $_.CommandLine -match $childPattern } |
    Select-Object ProcessId
~~~

A stop can leave resumable checkpoint work. Resume with an ordinary interactive ProductDelta run. When ready to restore the schedule, use `Enable-ScheduledTask -TaskName $taskName -TaskPath $taskPath` and check the next run time.

See the [Windows delivery notes](PRODUCTDELTA-WINDOWS.md) for the earlier acceptance record.

## Logs, checkpoints, and backup

Default per-user state is runtime/users/<user>/ unless DONATION_RECEIPTS_PRIVATE_ROOT selects an absolute root. It contains the processed-message manifest, source catalogs and queues, coverage checkpoints, run state, and logs. Registry state defaults to a separate per-profile root on Windows. Source workbooks live in reports/<user>/; original PDFs live in receipts/<user>/. Keep these paths together in an access-controlled, operation-consistent backup, including accounts/<user>/ credentials and configuration, the shared accounts/.mailboxes/ ownership records, and the selected registry root. A workbook alone is insufficient to reconstruct publication ownership.

Close Excel and stop overlapping writers before backup or restoration. Product, ProductDelta, Full, Sync/Delta, POTENTIAL, MANUAL, and COMBINED use the per-user operational lock when run through their user-scoped paths; separate users can progress independently. Other review and maintenance commands have their own locking rules, so stop all writers for a consistent backup. The legacy gmail, harness, and summary modes do **not** take the product lock. Do not run those legacy modes against a user with an active ProductDelta schedule or another writer: legacy Gmail and harness also share the processed-message manifest without coordinated checkpoint ownership. The runtime uses atomic private writes and source-version checks in the coordinated flows, but a machine or storage failure can still require examination. Do not delete pending queues, catalogs, run state, or original PDFs to make a run appear complete.

## Troubleshooting and recovery

| Symptom | Check and next action |
| --- | --- |
| Source manifest mismatch | Inspect checkout changes against the published manifest. Use a clean public checkout; do not change manifest hashes to suppress the warning. |
| User/account setup incomplete | Check the user marker, account mailbox binding, and ownership record. Do not reuse a mailbox under a different owner. |
| OAuth or Gmail profile mismatch | Check the configured mailbox, OAuth client, and authorized Google account locally. A dry run still accesses Gmail. |
| discovery_floor_required | Inspect Plan and initialize the affected account with an authorized timestamp with a timezone offset. Each account keeps its own discovery floor. |
| discovery_account_required | Select `-Account` when supplying `-DiscoveryFloor` for a user with multiple accounts. |
| partial or durable pending | Read the JSON stage summary and private logs. Correct provider access or review pending documents, then rerun; completed stages remain durable. |
| COMBINED pending | Verify every previously consumed source workbook and bound PDF is available and consistent. The publisher preserves the previous COMBINED file when required evidence is unavailable. |
| Workbook open or changed concurrently | Close Excel and other writers, preserve a backup, then retry. Do not overwrite the canonical workbook manually. |
| No PDF text | Scanned image-only PDFs have no OCR path; inspect the original manually. |
| Section 46 unknown or stale | Verify the official evidence, date, and cache freshness. A registry identity alone does not resolve approval. |

For a standalone Full or annual Sync interruption with persisted work, the direct CLI supports --resume-pending. Full also supports --refresh-base only together with --resume-pending. These flags are **not** recovery controls for Product or ProductDelta; the Product launcher may forward -ResumePending but its Product path ignores it. Use standalone resume only after inspecting state. The legacy --rebuild option is disabled for user data. Reprocessing can create extra suffixed files and should be deliberate. See [Product policy](PRODUCT-POLICY.md) for protected publication decisions and [Architecture](ARCHITECTURE.md#discovery-and-checkpoint-model) for the recovery model.
