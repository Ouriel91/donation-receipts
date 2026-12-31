# Receipt correction update

## Scope and acceptance

The base is the deployed commit `6b1523dbad83a7baa102b3764701138194b98718`. The annual table uses the published reports and checks their workbook versions. A missing receipt number is flagged directly by the number field. Clicking “השלמת מספר” verifies the selected source. The table offers a focused duplicate comparison when the published fields indicate a possible match. Filling two independently verified numbers and archiving a duplicate are separate approvals.

The source correction and export paths recheck live evidence. Receipt publication still uses the existing operational lock, matched recovery snapshot, repair marker, and COMBINED publication. The test fixture uses generated PDFs and published workbooks. It has no connection to Gmail or production data.

## Windows upgrade

1. In the app’s installation details, record the app directory, port, and active data directory. Confirm the installed code is the deployed base above. Wait for active work to finish, close Excel, and stop the matching `start.cmd` server.
2. Make a private backup of the installation’s current runtime files and retain the installation’s existing data backup. Keep the app at its current path so the installation binding and daily task continue to point to it.
3. From the approved fix commit, extract the four entries in the hash table below. In an installed copy, `ui/web_ui.py` and `ui/ui.js` go next to `start.cmd`, and both `ui/src/` files go into its `src` directory. Verify each SHA-256 with PowerShell `Get-FileHash -Algorithm SHA256 -LiteralPath <path>` before and after copying. The existing virtual environment and dependencies can be used.
4. Use the same `start.cmd`. Check the installation details, switch between published years, and verify a known missing-number row shows “השלמת מספר”. Open the correction and close it to check the workflow without making a decision.
5. To roll back, close the matching server while idle and restore the four backed-up code files to their original paths. Preserve newer application data and follow the existing recovery instructions if a publication or repair marker is pending.

### Runtime SHA-256

| Runtime file | SHA-256 |
|---|---|
| `ui/web_ui.py` | `37af234d001b6b27f1a21465c249f441ee4b0f7e51d04b9beb6a0f938a86faac` |
| `ui/ui.js` | `b5548b4033724ce76af84a45d5479052c8638b0694a972a72a9ca006c9bcaab8` |
| `ui/src/delta_reconcile.py` | `5542ab74401a7c54490db08c9201d3d3f6dc26e67d9bb5013c75b55b77f2d9fc` |
| `ui/src/historical_review.py` | `2cb4c1ee4726ead6cb6dd5fd894baf54de31955c054cf6ceef6e628dcd2e02fe` |

The optional offline diagnostic can be run locally from the installed app directory with `.\.venv\Scripts\python.exe -B -m src.delta_reconcile --historical`. It prints audit counts. Run it against an installation only when you intend to inspect its source files.

## Reproducing the synthetic checks and timing

Use Python 3.14 with the UI dependencies and pytest, Node.js, `playwright-core`, and Chrome or Chromium. Set `CHROME_PATH` to the browser executable if Playwright cannot locate installed Chrome. In a separate shell from any real installation, use a new synthetic directory and a separate settings directory. The profiler resets its marked synthetic data from a local archive between trials.

From the fix checkout on Windows, with absolute paths for the baseline source checkout and a clean test environment:

```powershell
$base = 'C:\Test\receipt-baseline'
$data = 'C:\Test\receipt-synthetic'
$settings = 'C:\Test\receipt-synthetic-settings'
$python = 'C:\Test\receipt-env\Scripts\python.exe'
& $python ui-tests/profile_receipt_ui.py seed $base $data $settings
node ui-tests/profile_receipt_ui.cjs $base $data $python 3
node ui-tests/profile_receipt_ui.cjs . $data $python 3
```

The runner uses the real server and Chromium over loopback. It sets the browser clock to December 2026 and switches through 2020–2026 with 38, 62, 81, 101, 120, 139, and 155 rows. Cold includes the new server and browser processes. Warm reopens the page in the same browser and server. Year and refresh measurements end at the visible table. Opening ends at the editable dialog, and saving ends when the updated number appears in the table. Measurements are in milliseconds and server stages go to stderr. An unavailable correction is represented by a timeout and a null save measurement.

For regression coverage, set `RECEIPT_BROWSER=1` and a fresh temporary `LOCALAPPDATA`, then run from `ui`:

```powershell
& $python -m pytest -q -o pythonpath=. ../ui-tests/test_delta_reissue_product.py
```

Run `node ui-tests/browser.cjs` from the repository root for the desktop and narrow UI scenarios.

<!-- RESULTS -->
