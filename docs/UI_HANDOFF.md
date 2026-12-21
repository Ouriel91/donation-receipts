# Windows UI maintenance

Use ui/README.md for installation. The root tree remains the CLI and engineering environment. Keep test processes separate so the two src namespaces cannot shadow each other. Preserve the evaluation harness, CI, agent loop, hooks and project rules. Only ui/RELEASE_FILES.txt defines application package contents.

## Acceptance

Use Python 3.14 x64 with the UI dependencies and pytest. From ui run python -m pytest -o pythonpath=ui tests ../ui-tests in a fresh process. Run ui-tests/test_daily.ps1 in a separate PowerShell process. Its ScheduledTasks functions are mocks. With Chrome and playwright-core installed for development, run node ui-tests/browser.cjs without arguments for synthetic browser checks. Use isolated private storage. Never reuse a configured account or bind a test operation to a real scheduled task.

The worker uses the per-installation settings, a limited interactive principal and the same household lock. Status reads Task Scheduler on demand. Configuration drift requires manual inspection in Task Scheduler. A connected mailbox requiring a first preview blocks the daily run until an attended scan is completed. A closed browser does not stop the worker. The signed-in Windows session is required.

Findings are private, versioned, local attestations. No contact with the personal tax portal is made. Check each receipt against the personal portal before recording confirmation. Older two-part decisions stay in the event history. Only fully confirmed legacy pairs count as verified. Changed evidence triggers a new check. Preserve reporting history with the workspace when backing up.

## Updating and restoring

When idle, verify a private hash inventory of application files, settings, data, exports and task definition. Preserve the exact installation path. Keep dependencies unchanged during a source-only update. Close the matching local server, replace only reviewed application files and verify the inventory before restarting. Roll back the application files from that inventory at the same path if checks fail. Do not revert newer data, reset checkpoints or re-enable a legacy task. Verify the serving JavaScript matches disk, the bound account list, annual report links and one active task.
