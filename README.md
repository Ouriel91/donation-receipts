# Donation Receipts

**Automated, local-first donation receipt management for Windows**

![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB)
![Windows PowerShell](https://img.shields.io/badge/Windows-PowerShell-2671BE)
![Excel workbooks](https://img.shields.io/badge/Reports-Excel%20.xlsx-217346)

Collect donation receipt PDFs from configured Gmail mailboxes and a local inbox, review uncertain matches, and publish Hebrew right-to-left Excel workbooks. Gmail access uses read-only OAuth. Receipt files, reports, and operating state stay under the operator's control. Normal operation runs without AI services.

## Choose a path

| If you want to… | Start here |
| --- | --- |
| Install and create a user | [Getting started](docs/GETTING_STARTED.md) |
| Run annual or incremental processing, recover a run, or schedule Windows tasks | [Operations](docs/OPERATIONS.md) |
| Understand data flow, report types, evidence, and boundaries | [Architecture](docs/ARCHITECTURE.md) |
| Understand tests, specifications, AI collaboration, and review gates | [Development](docs/DEVELOPMENT.md) |

## Product capabilities

- **Collect from multiple mailboxes.** Each local user scope owns its account bindings, receipt PDFs, workbooks, and operating state. Users can also submit PDFs through a manual inbox.
- **Extract and review evidence.** PDF text extraction, Hebrew normalization, identifier checks, and conservative deduplication help organize eligible sources. Registry identity and Section 46 evidence have separate checks. Ambiguous items stay visible for review.
- **Publish traceable reports.** PRIMARY covers accepted Gmail PDFs. MANUAL covers accepted local PDFs. COMBINED brings their annual publications together with source provenance. POTENTIAL lists Gmail candidates by arrival year in a separate review workbook.
- **Resume recurring work.** ProductDelta uses private checkpoints and pending queues. An operator can register a Windows task once coverage and OAuth are established.

```mermaid
flowchart TB
    Entry["PowerShell launcher or Python CLI"] --> Scope["User scope and Product coordinator"]
    Scope --> Intake["Gmail PDF and manual PDF intake"]
    Scope --> Discovery["Gmail candidate discovery"]
    Scope --> State[("Private checkpoints and run records")]
    Intake --> Evidence["PDF extraction, normalization and evidence checks"]
    Reference["Registry and Section 46 evidence"] --> Evidence
    Evidence --> Publish["Deduplication and financial publication"]
    Publish --> Books[("PRIMARY, MANUAL and COMBINED")]
    Discovery --> Potential[("POTENTIAL review workbook")]
```

Verify extracted fields, duplicate decisions, and Section 46 evidence against the sources before tax use. Keep original PDFs and protect the local data directories.

### Synthetic fixture demonstration

The March worksheet of a COMBINED report, captured in Microsoft Excel, shows six of the seven fictional receipts generated for the demonstration. The Hebrew columns read from right to left. In the workbook, the blue links open the receipt PDF or its list of sources. All data and evidence shown come from fictional fixtures. [How the demonstration was produced](docs/DEVELOPMENT.md#portfolio-demonstration)

![Synthetic COMBINED report in Excel showing the Hebrew right-to-left March worksheet and blue receipt PDF and source list links](docs/assets/synthetic-combined-excel.png)

## Run on Windows

Use Git, Windows PowerShell, and CPython 3.14. Run commands from the checkout root.

```powershell
git clone https://github.com/Ouriel91/donation-receipts.git
Set-Location donation-receipts
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -c requirements-dev-lock.txt
.\.venv\Scripts\python.exe -m src.main --help
```

Create a user, bind each mailbox, place its Google Desktop OAuth client in the account directory, and bootstrap the registry before running either workflow. Use your own values in place of `sample` and the example dates. [Getting started](docs/GETTING_STARTED.md)

### Annual Product

Choose this first when you want the reports for a specific financial year. The launcher runs across the user's configured accounts. To start recurring work afterward, inspect a ProductDelta plan and confirm its coverage before the first incremental run.

```powershell
.\scripts\Run-DonationReceipts.ps1 -Action Product -User sample -Year 2026
```

### ProductDelta

Choose this first when you want recurring processing across affected years. Start with a local plan. If it reports missing coverage, choose and review an explicit starting date before the first run. [Incremental-first setup](docs/GETTING_STARTED.md#incremental-first)

```powershell
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample -Plan
```

Once coverage is established for every account, run ProductDelta without a floor for ordinary recurring work.

```powershell
.\scripts\Run-DonationReceipts.ps1 -Action ProductDelta -User sample
```

For task registration, execution checks, manual intake, and recovery, see [Operations](docs/OPERATIONS.md).

## Developed with Claudex

Claudex is the project's AI-assisted development workflow. Codex implements scoped changes, Claude independently reviews an identified revision, and the Orchestrator coordinates task handoffs and bounded correction rounds where enabled. The owner sets acceptance criteria and controls publication.

The public repository includes the workflow records, synthetic harnesses, and Agent Loop experiments. One supervised integration used fixed acceptance tests and a review tied to the candidate's source hash. The broader working infrastructure remains private, and general Live adapters remain gated pending isolation verification. [Development](docs/DEVELOPMENT.md)

## Repository map

```text
src/main.py                 CLI dispatch and scope checks
src/product.py              Annual Product and ProductDelta coordination
src/sync.py, delta_sync.py  PRIMARY annual and incremental processing
src/potential_receipts.py   Candidate discovery and review queue
src/manual_receipts.py      Local PDF intake and review
src/combined_report.py      Annual cross-source publication
src/receipt_*.py            Extraction, metadata, summary, deduplication
src/registry_*.py           Official registry import and refresh
src/section46_*.py          Section 46 evidence and rechecks
src/user_scope.py            User and account paths and ownership
src/private_runtime.py      Atomic private I/O and locks
src/private_git_guard.py    Publication safety audit
scripts/                    Windows launcher and task preparation
agent_loop/                 Experimental, separate development tooling
tests/                      Synthetic and mocked verification
docs/                       Guides, policies, and historical records
```

User data is ignored by Git under `accounts/`, `receipts/`, `reports/`, and `runtime/`. The public `production-source-manifest.json` pins launcher-checked source bytes. It is distinct from an operator-managed installed inventory. See [Architecture](docs/ARCHITECTURE.md#privacy-and-publication-boundaries).

## Limits

There is no OCR fallback for image-only PDFs. Keyword discovery, PDF text readers, and metadata rules can miss or misclassify unusual documents; image attachments do not become PDF summary rows. Section 46 evidence may be unknown, stale, or ambiguous and is not a legal determination. ProductDelta coverage depends on trustworthy checkpoints or an operator-selected floor; periodic annual checks remain a safety net for delayed Gmail search indexing. A Windows task definition must be reviewed and activated by an operator. See [Operations](docs/OPERATIONS.md#troubleshooting-and-recovery).

This public repository contains source and synthetic tests. Real receipts, workbooks, and OAuth credentials stay in the operator's private environment.
