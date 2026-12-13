# Getting started

This guide covers a clean public checkout on Windows. Run commands from its root in Windows PowerShell. Product operation is local except for the selected Gmail and official registry/Section 46 requests. It does not call AI models.

## 1. Prepare the checkout

Install Git and CPython 3.14. Create a virtual environment and install the published dependencies. The constraints file pins the reviewed dependency set; use a separate environment for development work.

~~~powershell
git clone https://github.com/Ouriel91/donation-receipts.git
Set-Location donation-receipts
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c requirements-dev-lock.txt
.\.venv\Scripts\python.exe -m src.main --help
~~~

The launcher checks each file in [the public source manifest](../production-source-manifest.json) before it starts Python. The manifest describes this public source checkout; it is not an installed private-state inventory. If it reports changed source, inspect the checkout and do not edit the manifest to bypass the check.

## 2. Create a user and bind accounts

A user is an isolated local scope, with its own accounts, receipts, reports, and runtime state. Each account binds one Gmail mailbox. Identifiers use letters, digits, underscores, and hyphens, start with a letter or digit, are at most 64 characters, and are normalized to lowercase. The names manual, combined, con, prn, aux, nul, com0 through com9, and lpt0 through lpt9 are reserved. One mailbox cannot be assigned to two configured accounts.

~~~powershell
.\scripts\Run-DonationReceipts.ps1 -Action CreateUser -User sample
.\scripts\Run-DonationReceipts.ps1 -Action ConfigureAccount -User sample -Account primary -Mailbox 'person@example.com'
.\scripts\Run-DonationReceipts.ps1 -Action ConfigureAccount -User sample -Account second -Mailbox 'second@example.com'
~~~

Use your own mailbox addresses; the examples are placeholders. The second account line is optional. To add another user, create that user first and configure their accounts separately. A user marker is stored at accounts/<user>/.user; mailbox ownership records are stored at accounts/.mailboxes/ and checked with the Gmail profile before message access. Verify the address before configuring it: an existing account refuses a different mailbox. A typo needs a separately reviewed local transition before Product runs against that user; merely adding another account leaves the erroneous binding active.

For an offline smoke check after creating the user, preview the synthetic harness. It reads local fixtures only and does not contact Gmail:

~~~powershell
.\.venv\Scripts\python.exe -B -m src.main --mode harness --user sample --dry-run
~~~

The older standalone gmail and summary modes also require --user and a configured --account; current product operation uses Product or ProductDelta. Legacy gmail, harness, and summary do not take the product's user lock. Keep even this harness preview separate from an active scheduled or interactive writer for the same user.

Optional account settings live at accounts/<user>/<account>/config.json. Copy the generic template only into the account you just configured:

~~~powershell
Copy-Item -LiteralPath examples/account-config.example.json -Destination accounts/sample/primary/config.json
~~~

The template contains display_name, expected_donor_names, and expected_donor_ids. Add real values only in the ignored local file. Configured IDs take priority for donor matching; names are a fallback when an ID is unavailable. Do not commit or paste the file into a review.

## 3. Set up Gmail OAuth

For each mailbox, create or select your own Google Cloud project, enable the Gmail API, configure its OAuth consent screen, and create a **Desktop app** OAuth client. If the app is External and in Testing, add the mailbox as a test user. Google's [Python Gmail quickstart](https://developers.google.com/workspace/gmail/api/quickstart/python) describes that setup.

Place the downloaded client JSON at:

~~~text
accounts/<user>/<account>/credentials.json
~~~

The first Gmail operation opens an interactive browser authorization and stores token.json in the same account directory. The requested scope is https://www.googleapis.com/auth/gmail.readonly. Token refresh may run later; a failed refresh can require browser authorization again. A Gmail **dry run still authenticates and reads messages**. Keep credentials and tokens out of Git, shared prompts, and logs. Configure every account's intended mailbox before authorizing it.

## 4. Bootstrap organization reference data

The registry cache supplies official organization identity and is **required before a Product or ProductDelta execution**. On Windows, its default root is %LOCALAPPDATA%\DonationReceiptsRuntime\registry; DONATION_RECEIPTS_REGISTRY_ROOT can select another location. Choose an absolute path. If it is inside the checkout, the code permits only ignored runtime, cache, data, or reports directories. The same root must be used for import, refresh, and product runs.

To import a previously downloaded official CSV without network access:

~~~powershell
.\.venv\Scripts\python.exe -m src.registry_import --csv 'C:\path\to\official-registry.csv'
~~~

To download and refresh the configured official public registry source, run this **networked** command deliberately:

~~~powershell
.\.venv\Scripts\python.exe -m src.registry_sync
~~~

Registry sync records snapshots and a due-time state, normally downloads only when seven days have elapsed, and reports unavailable on failure. It does not make Section 46 approval follow from registry existence. The offline importer accepts --root or --cache for explicit locations; the refresher accepts --root. Use the same selected root for product processing. See [Architecture](ARCHITECTURE.md#registry-and-section-46-evidence).

## 5. Choose a first run

### Annual first

Choose Annual Product if you want to assemble and review reports for a specific financial year. Close any open receipt workbooks and complete Gmail authorization for each configured account during the run.

~~~powershell
.\scripts\Run-DonationReceipts.ps1 -Action Product -User sample -Year 2026
~~~

The launcher processes all configured accounts. Its `-Account` parameter has no effect for Annual Product. To select one account for the Gmail stages, use the direct CLI. The MANUAL and COMBINED stages still run at user scope for the requested year. [Annual and incremental runs](OPERATIONS.md#annual-and-incremental-runs)

If you later start ProductDelta, inspect its plan. A completed annual run contributes durable coverage evidence. ProductDelta uses a separately saved discovery floor for each account.

### Incremental first

ProductDelta Plan Only reads local checkpoints and pending work without Gmail access or writes. A slot in `discovery_floor_required` needs explicit authorization of its starting date, even when an annual run recorded coverage.

~~~powershell
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample -Plan
~~~

Review the account slots and proposed arrival years. Use the account identifier you configured in step 2, such as `primary` or `second`. Choose the earliest authorized arrival date for that account as an ISO 8601 timestamp with a timezone offset, at or before the run time. Preview the selected account first, then repeat the command without `-Plan` to authorize the floor and start live discovery.

~~~powershell
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample -Account primary -Plan -DiscoveryFloor '2026-01-01T00:00:00+02:00'
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample -Account primary -DiscoveryFloor '2026-01-01T00:00:00+02:00'
~~~

Repeat for each account with a missing floor, including newly added accounts. Explicit earlier backfill uses the same commands with an earlier authorized date. The earlier authorization survives interruption, and a later date preserves the existing floor. A single-account user may omit `-Account` when setting a floor. Once every account has a saved floor, omit both options for ordinary manual and scheduled runs.

~~~powershell
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample
~~~

Complete any browser authorization during the interactive run. Inspect the JSON status, stage counts, and private state. A run can exit zero with work still pending review or retry. [Operations](OPERATIONS.md)

## First-run checklist

1. Keep the checkout and private data in locations accessible only to the intended operator. Do not put real PDFs in the repository's tracked examples or tests.
2. Verify the chosen user, mailbox binding, year, registry root, and discovery floor before a networked run.
3. Keep Excel closed while a workbook may be replaced; retain original PDFs and a consistent private backup.
4. Check PRIMARY, POTENTIAL, MANUAL, and COMBINED reports against actual source documents. Unknown or pending evidence needs review.

There is no automatic migration from an arbitrary older installation. [Product policy](PRODUCT-POLICY.md) records the accepted migration constraint; an operator must verify an existing installation's user marker, mailbox ownership, catalogs, and paths before any transition.
