# ProductDelta Windows acceptance and delivery

> **Version-specific acceptance and delivery record.** For commands intended for a new public checkout, use [Getting started](GETTING_STARTED.md) and [Operations](OPERATIONS.md). Angle-bracket placeholders below are descriptive and must be replaced before execution. The installed Production inventory and owner acceptance mentioned here are outside this public repository.

## Interfaces and status

Run these from the isolated or operator-approved project checkout with its pinned virtual environment.

```powershell
.\scripts\Run-DonationReceipts.ps1 -Action Product -User <user> -Year <year>
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User <user> -Plan
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User <user> -DiscoveryFloor '<ISO-8601-with-offset>'
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User <user>
```

Equivalent CLI commands use `python -B -m src.main --mode product --user <user> --year <year>` and `python -B -m src.main --mode product-delta --user <user> [--plan] [--discovery-floor <ISO-8601-with-offset>]`. ProductDelta accepts neither a tax year nor an account. If Plan identifies an account without coverage, select the earliest intended, authorized date for that account or group of accounts and pass the floor explicitly. A later floor cannot narrow established account coverage. An earlier explicit floor widens replay for the selected accounts. Review all proposed arrival-year scopes. Review discovery results after execution. Plan uses local state only.

| Exit | Meaning |
|---:|---|
| 0 | Plan only, success, or success with durable document pending. Read the JSON status and stage counts. |
| 1 | Setup, lock, ownership, integrity or storage failure. Prior completed stages remain durable. |
| 2 | Partial execution needing recovery, or invalid command arguments. A partial run emits a JSON summary with stage outcomes. |
| 130 | Interactive Product or ProductDelta interruption. Completed child-stage commits and private progress remain available. |

ProductDelta summary excerpts with synthetic values:

```json
{"user":"fixture","account_count":2,"status":"success","financial_years":[2025,2026],"affected_years":[2026],"unchanged_reports":2}
{"user":"fixture","account_count":2,"status":"success","financial_years":[2025,2026],"affected_years":[],"unchanged_reports":6}
{"user":"fixture","account_count":2,"status":"partial","stages":{"combined_2026":{"status":"partial","combined_pending":1,"reports_updated":0}}}
```

The full output includes controlled pending reasons and checkpoint cutoffs. It excludes mailbox addresses, filenames, message subjects, PDF hashes and credentials.

## Verify and stage the source candidate

1. Verify the supplied ZIP SHA-256 with `Get-FileHash -Algorithm SHA256 -LiteralPath <zip>`. Extract into a new staging directory. The ZIP contains source, operator notes and pinned requirements only. Never extract over a running checkout.
2. From that staging directory verify every public manifest entry before running anything.

   ```powershell
   $manifest = Get-Content -Raw -LiteralPath .\production-source-manifest.json | ConvertFrom-Json
   foreach ($entry in $manifest.PSObject.Properties) {
       $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $entry.Name).Hash.ToLowerInvariant()
       if ($actual -ne $entry.Value) { throw "Staging hash mismatch: $($entry.Name)" }
   }
   ```

3. Keep the current installed manifest and source tree as the rollback copy. The public manifest is the staged source-candidate inventory. The installed Production manifest has its own identity. Use the separately authorized owner-managed source update package to select the staged bytes and generate the installed inventory for that exact installation. Reconcile unexpected or locally changed installed files with the owner before replacing them. Do not overwrite an installation by applying the public manifest blindly.
4. Before an authorized activation, close Excel, stop scheduled and interactive writers, and take an access-controlled operation-consistent backup of the installed source, private runtime, receipt and workbook trees. Keep account and credential state in its existing private location. Validate on the staged synthetic checkout, then switch only the authorized source files and installed manifest together. Verify the installed hashes again.
5. For rollback, stop writers, preserve a second copy of the post-update state, and restore the previous source and installed manifest together. If a run published files, restore matching private state and workbook versions as a unit from the approved snapshot, or reconcile with the operator to preserve new receipts. Never combine older state with newer workbooks by default. Keep the original PDFs, staged backups and failure logs for recovery.

## Native Windows synthetic verification

Use a separate Windows checkout with the approved public baseline and the verified Phase 3B, 3C and 3D patches applied. This requires a Windows host with CPython 3.14 and Windows PowerShell ScheduledTasks cmdlets. It does not use live Gmail or Production state.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -c requirements-dev-lock.txt
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_product_coordination.py tests/test_release_integration.py
.\scripts\Run-DonationReceipts.ps1 -Action CreateUser -User synthetic_gate
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User synthetic_gate -Plan
if ($LASTEXITCODE -ne 0) { throw 'Plan failed' }
$task = .\scripts\Register-DonationReceiptsDelta.ps1 -ProductDelta -User synthetic_gate -At '09:00'
$task.Definition.Actions.Arguments
$task.Definition.Settings | Select-Object MultipleInstances, StartWhenAvailable
```

Check the Plan has zero accounts, emits no financial writes and leaves `runtime/users/synthetic_gate` absent. Confirm its command omits year and account and selects only the named user. Confirm `IgnoreNew` and `StartWhenAvailable`, both battery restrictions disabled, and wake disabled. Compare the scheduled task list before and after preparation. No task should be registered. Prepare a second synthetic user's definition and verify different task names and explicit user arguments. Run the launcher with `-Action Product` and no `-Year` and confirm rejection before starting Python. Verify the two-process lock test executes and passes on Windows. Verify canonical links and formulas in an actual Windows Excel synthetic workbook before live acceptance.

The preparation command uses the current Windows identity and produces an in-memory definition. It does not register or activate ProductDelta. The supported starter definition is daily with an explicit `-At`; the operator selects frequency and activation after acceptance. Standalone Delta registration behavior is unchanged.

For ProductDelta, task preparation captures the current runtime and registry
roots. Use `-PrivateRoot` and `-RegistryRoot` to specify them explicitly, or
prepare from the environment used for the regular Product. Precedence is
explicit parameter, matching process environment variable, then the regular
Windows default (checkout runtime and the per-profile registry). Both paths
must be absolute. The definition records them as UTF-8 argument tokens so the
scheduler environment cannot substitute different roots. Prepare a new
definition if the intended roots change. Verify coverage with an interactive
Plan before scheduling.

The scheduled invocation uses the same ProductDelta CLI, with separate
timestamped stdout and stderr files under `<private root>/users/<user>/logs`.
Restrict access to that runtime and keep logs local. The task reports the
ProductDelta process exit code. A setup failure before usable logs exist is
reported as a nonzero task result. There is no default wake, and battery use
does not disable or interrupt a ProductDelta run.

## Proposed live operator acceptance after separate authorization

1. Choose the configured user and one known newly received donation receipt. Record its verified donation year and accepted baseline evidence locally. Keep the receipt and account details outside shared logs. Stop overlapping scheduling and close Excel.
2. Run Plan, review each account's coverage, and supply an explicit floor only where needed. Verify intended year scopes. Record workbook SHA-256 values and the current user-private run stamps locally.
3. Run ProductDelta once. Require status success or understood document pending. Check the new donation in its verified tax year's monthly worksheet and annual summary, its original PDF link, accepted publication ID and COMBINED provenance. Check that accounts, prior totals, protected adjustments and the other user's state are unchanged except for expected authorized reconciliation.
4. Run again with no arrivals or operator edits. Require no duplicate donations, unchanged financial workbook bytes, and a newer successful operational stamp. Check that source checkpoints and COMBINED acknowledgements are consistent.
5. If status is partial, retain the output and private backups. Resolve the identified source or provider problem and rerun before accepting. Leave scheduling inactive until this procedure has passed and activation is separately approved.
