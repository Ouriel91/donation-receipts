# Command-line reference

[Back to the Windows guide](README.md)


The optional CLI examples use a separate demo workspace. First complete location setup in the UI. All data paths below are relative to the selected data directory, except program commands, which run in the installation folder.

## Install

Use 64-bit Windows and Python 3.14 with the Python launcher. Install Python from [python.org](https://www.python.org/downloads/windows/) if needed. Extract the ZIP into a new private, writable folder on a local NTFS drive outside cloud sync. Keep the folder in place so links and checkpoints continue to work. Open PowerShell there and run

```powershell
py -3.14 --version
.\install.cmd
.\start.cmd
# Complete location setup and stop the server after it is idle.
.\run.cmd --help
.\run.cmd --mode create-user --user demo
```

Installation needs internet, creates .venv and checks dependencies. After setup use the registry update command before scanning. The first install can take several minutes. Stop on errors. Create each user once. Replace demo and inbox consistently with short lowercase labels using letters, digits, hyphens or underscores. Avoid reserved labels manual and combined. Use separate OS accounts and separate installations for different people.

## Start with local PDFs

No Gmail setup is needed for MANUAL. Close Excel and back up your folder before processing. Put **copies** of individual PDF receipts in the inbox. Intake moves files out of the inbox. This example uses 2026.

```powershell
$data = .\.venv\Scripts\python.exe -B -c "from src.installation import require_root; print(require_root())"
New-Item -ItemType Directory -Force (Join-Path $data 'receipts\demo\manual\inbox')
# Copy PDFs into the new folder before continuing.
.\run.cmd --mode manual --user demo --year 2026
.\run.cmd --mode manual --user demo --year 2026 --diagnose-review
.\run.cmd --mode combined --user demo --year 2026
```

PDF extraction is local. Publication may contact the Israeli Tax Authority for Section 46 checks. Offline or failed checks can leave unresolved items. Scans without readable text, conflicting amounts, missing dates and uncertain identities may need review. No OCR is included.

## Organization names and Section 46

For name lookup, load the [Ministry of Justice association registry](https://data.gov.il/dataset/moj-amutot/resource/be5b7935-3922-45d4-9638-08871b17ec95) before processing. No dataset is bundled. In a fresh PowerShell session without custom DONATION_RECEIPTS_* settings, run

```powershell
.\.venv\Scripts\python.exe -m src.registry_sync
```

The existing daily automation checks the local cache and invokes a due refresh after seven UTC calendar days. Manual imports do not delay official checks. Use --force for an immediate official attempt. On HTTP 403 from the CSV endpoint the app can read a complete projection from the same government DataStore resource. The names refresh makes no Section 46 requests. If unavailable, check the status and retry later or download the official CSV and use `--manual-csv "associations.csv"` with the same command. Keep the local snapshot private. An empty or outdated registry limits name matching and verification. Registry membership alone cannot establish approval.

Live checks submit association numbers to openapi.taxes.gov.il. The returned interval may cover only part of the organization's history. Treat unavailable, ambiguous, stale or missing evidence as unresolved. A current absence does not establish historical denial. Verify the donation date and supporting evidence independently.

## Gmail with your own Personal Mode client

Skip this section for local files. Each mailbox needs its own creator account and Desktop client. There is no shared client.

1. Sign in to Google with the mailbox you want to read. Follow **Quick setup for personal use** in [Google's setup guide](https://support.google.com/cloud/answer/15544987) and open its **Personal mode onboarding page** link.
2. Create a new Personal project or select your own existing Personal project. Google may create the first one automatically. Existing External or Internal projects cannot be converted. Personal is a permanent audience choice.
3. Choose **Desktop app**, accept the terms and click **Continue**. Click **Download JSON** before closing the creation dialog. Keep this file private. If lost, create a new client.
4. Select that project in the [API Library](https://console.cloud.google.com/apis/library/gmail.googleapis.com) and enable **Gmail API** if needed. See the [Python quickstart](https://developers.google.com/workspace/gmail/api/quickstart/python) for Desktop details. Follow the Personal audience steps above.
5. Register your primary Gmail address locally. At the prompt type the address of the Google account that created the client.

```powershell
$mailbox = Read-Host "Primary Gmail address"
.\run.cmd --mode configure-account --user demo --account inbox --mailbox $mailbox
```

6. Move the downloaded JSON into `accounts\demo\inbox\credentials.json`. Show file extensions in Explorer to avoid a double extension. Keep the downloaded contents unchanged. Optional `config.json` in the same directory can contain `{"display_name":"Demo","operating_timezone":"Asia/Jerusalem"}`.
7. Run the explicit authorization command, then the narrow smoke test twice. Even dry-run contacts Gmail. An empty result is fine.

```powershell
.\run.cmd --mode authorize --user demo --account inbox
.\run.cmd --mode gmail --user demo --account inbox --dry-run --query "newer_than:1d has:attachment filename:pdf"
```

Only explicit authorization opens a browser. Allow the return to localhost on a temporary port and choose the creator account. The **gmail.readonly** scope grants read access across the mailbox, including attachments. The query limits the search only. The app verifies the Gmail profile before saving credentials or reading messages. If a refresh fails, repeat authorization for that mailbox. A mismatch leaves the previous token in place. Never schedule the authorize command.

[Google's audience rules](https://support.google.com/cloud/answer/15549945?hl=en) exempt Personal clients from app verification and the External Testing seven-day expiry. Tokens can still be revoked. For client_user_mismatch, use the creator account. Workspace administrators may restrict access. To disconnect, revoke access in your Google Account and remove the local token. When replacing a client, remove the old token before reconnecting.

## Annual workflow

For the household UI use `start.cmd` and configure scheduling from Gmail accounts. Run an attended Delta for each new account first. A daily task with an uninitialized scope stops for a preview. The worker uses the signed-in Windows profile, its installation and the same household settings as the UI. A locked session works. A signed-out session cannot run the task. The worker waits up to 15 minutes for a busy workspace and Windows limits the task to two hours. Check the last result after interruptions and run an attended update if needed.

```powershell
.\run.cmd --mode full --user demo --account inbox --year 2026 --plan
.\run.cmd --mode product --user demo --account inbox --year 2026
```

The first command plans the account run. The second searches the annual Gmail arrival window, downloads candidates, processes receipts, checks potential receipts and updates MANUAL and COMBINED. Check adjacent years for late mail. For just the account report, use the first command without --plan. Start with full or product. Annual sync expects an existing baseline. Inspect partial or failed results before rerunning. Keep Excel closed during writes.

Under `reports\demo`, inspect these files

- `inbox\2026\donation_summary_2026.xlsx` for the account report.
- `manual\2026\manual_receipts_2026.xlsx` for local submissions and review.
- `manual\2026\potential_receipts_2026.xlsx` for discovery leads when generated. These are outside donation totals.
- `combined\2026\donation_2026_combined.xlsx` for consolidated sources.

The application tracks downloaded messages and document hashes. Original/copy (O/C) matching depends on identity evidence and the workflow. Check suspected duplicates and unresolved rows before using totals. Do not add account and MANUAL totals to COMBINED.

## Privacy and limits

Credentials, tokens, mailbox bindings, PDFs, workbooks, logs and checkpoints are local files without application-level encryption. Protect the entire installation and backups. User labels separate paths but provide no OS access control. Keep account folders, receipts, reports, runtime, registry snapshots and terminal output out of Git and support posts. Publish only a pristine distribution. Use trusted PDFs. Review spreadsheet links before opening them. Direct dependencies are pinned. Transitive versions can change. Tested on Windows with Python 3.14. Live Gmail consent and remote service availability require local confirmation.

## Routine updates

Use the configured user for this installation. The examples below use the separate demo user.

```powershell
.\run.cmd --mode product-delta --user demo --plan
.\run.cmd --mode product-delta --user demo
```

ProductDelta and its scheduled entry point select connected mailboxes with saved authorization. A new mailbox starts January 1 in its operating time zone. The selected dashboard year does not constrain Delta. Plan requires no Google login and does not save floors or checkpoints. Execution records approved floors before Gmail discovery. Each account retains its checkpoint and normal 48-hour overlap. Existing saved coverage survives rollover. A legacy Delta cursor or active search can carry continuity across January 1. Annual coverage by itself does not authorize historical discovery.

Use --account to restrict the run. For an explicit earlier backfill on that account supply --discovery-floor with a timezone-aware ISO timestamp, first with --plan. The earlier floor remains in effect. A scheduler must use the same Windows identity, installation and data roots. Resolve missing or expired authorization through the Gmail accounts screen.

## Release checks

Use the pinned Windows x64 environment. After installation run `.\.venv\Scripts\python.exe -B -m unittest discover -s tests` for the offline credit checks. [Tax rules](TAX_RULES.md) · [Dependency inventory](DEPENDENCIES.md) · [License status](THIRD_PARTY_NOTICES.md).
