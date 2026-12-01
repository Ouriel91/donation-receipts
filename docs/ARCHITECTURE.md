# Architecture

This guide describes the public product. For setup, operators' procedures, and the decisions behind extraction and publication, see [Getting started](GETTING_STARTED.md), [Operations](OPERATIONS.md), and [Product policy](PRODUCT-POLICY.md).

## Runtime boundaries

The CLI in [src/main.py](../src/main.py) validates a required user and mode. [src/user_scope.py](../src/user_scope.py) resolves user-private paths and verifies account ownership before product I/O. The [launcher](../scripts/Run-DonationReceipts.ps1) hashes the public source inventory before starting Python. Annual Product and ProductDelta in [src/product.py](../src/product.py) coordinate existing standalone stages under one per-user lock.

The Gmail provider owns OAuth and mailbox access; extraction, deduplication, report generation, and filesystem publication are separate modules. Standalone modes remain available for focused work. There is no server, database, or cloud workbook store in this repository.

## User, account, and data layout

~~~mermaid
flowchart TB
    Owner[("Local mailbox ownership index")] -->|Validates binding| AccountA["User A accounts"]
    Owner -->|Validates binding| AccountB["User B accounts"]
    subgraph A["User A scope"]
        AccountA --> MailA["Mailbox A and mailbox B<br/>Separate OAuth files and discovery state"]
        AccountA --> StateA[("User A receipt, report and runtime trees")]
    end
    subgraph B["User B scope"]
        AccountB --> MailB["Mailbox C<br/>Own OAuth files and discovery state"]
        AccountB --> StateB[("User B receipt, report and runtime trees")]
    end
~~~

~~~text
accounts/<user>/.user
accounts/.mailboxes/<sha256>                  private mailbox ownership records
accounts/<user>/<account>/mailbox.txt
accounts/<user>/<account>/config.json          optional
accounts/<user>/<account>/credentials.json     private OAuth client
accounts/<user>/<account>/token.json           private OAuth token
receipts/<user>/<account>/<year>/<NN_Month>/*.pdf
receipts/<user>/manual/inbox/*.pdf
receipts/<user>/manual/review/*.pdf
reports/<user>/<account>/<year>/donation_summary_<year>.xlsx
reports/<user>/manual/<arrival-year>/potential_receipts_<arrival-year>.xlsx
reports/<user>/manual/<year>/manual_receipts_<year>.xlsx
reports/<user>/combined/<year>/donation_<year>_combined.xlsx
runtime/users/<user>/                           private queues, checkpoints, logs
~~~

The registry default on Windows is under the current profile's LOCALAPPDATA/DonationReceiptsRuntime/registry. Environment variables can select absolute private and registry roots. Account directory names are normalized identifiers. A configured Gmail profile must match its mailbox binding and the shared accounts/.mailboxes/ owner record. A user scope prevents one user's reports and state from being implicitly shared with another. Historical installations require a separate checked transition; an arbitrary old directory layout is not automatically migrated.

The coordinated Gmail and MANUAL receipt stores use digest-derived physical filenames; original attachment or intake names are retained as source metadata. Operators should follow workbook links and catalog provenance rather than expecting the incoming filename on disk. The legacy Gmail mode has different filename behavior.

## Four report roles

| Role | Input and time basis | Output meaning |
| --- | --- | --- |
| PRIMARY | Accepted Gmail PDFs for a configured account, organized by verified donation date | Canonical account/year workbook, linked to saved PDFs and catalog evidence. |
| POTENTIAL | Candidate Gmail messages by **arrival** year | Shared user-level review workbook with account keys, statuses, and links. It is not an amount-bearing donation source for COMBINED. |
| MANUAL | Operator-supplied PDFs in the selected user's manual inbox | Accepted, source-bound donations by verified donation year; uncertain files remain in review. |
| COMBINED | Effective PRIMARY and MANUAL annual publications | Cross-account annual view with provenance and conservative cross-source consolidation. |

Monthly sheets are Hebrew and right-to-left. PRIMARY reports include linked sources and annual counts. A potential candidate is not an accepted receipt merely because it appears in POTENTIAL. The POTENTIAL workbook's location under manual/ is a shared review destination, not a MANUAL donation publication; older account-specific paths are relocation inputs. COMBINED consumes published source rows with their effective decisions; it preserves the preceding workbook when required previously consumed evidence is missing or unverified. Its output name is dynamic per year.

## Annual and incremental execution

~~~mermaid
flowchart TB
    Annual["Annual Product<br/>One user and one requested year"] --> Full["PRIMARY Full<br/>Annual Gmail discovery and publication"]
    Delta["ProductDelta<br/>One user and all configured accounts"] --> Resume["PRIMARY Delta<br/>Covered ranges and outstanding work"]
    Full --> AnnualOut["MANUAL and COMBINED<br/>Requested financial year"]
    Resume --> DeltaOut["MANUAL and COMBINED<br/>Affected financial years"]
    Annual --> AnnualReview["POTENTIAL<br/>Requested arrival year"]
    Delta --> DeltaReview["POTENTIAL<br/>Relevant arrival years"]
~~~

Both executing paths use the per-user lock. Annual Product confines financial publication to the requested year and can retain verified out-of-year discoveries for later routing. ProductDelta can publish to multiple years based on evidence and saved state. POTENTIAL follows Gmail arrival years in its own review workflow.

## Discovery and checkpoint model

~~~mermaid
flowchart LR
    Local[("Coverage and pending state")] --> Plan["Local ProductDelta plan"]
    Plan --> Scope{"Coverage or explicit floor available?"}
    Scope -->|Missing| Floor["Operator selects a starting date"]
    Floor --> Plan
    Scope -->|Available| Run["Execution rechecks under user lock"]
    Run --> Work["Bounded discovery and pending work"]
    Work --> Save["Persist completed coverage or resumable work"]
    Save --> Local
~~~

ProductDelta plans account-specific work from completed, bounded discovery intervals and pending queues. On first use, it refuses execution without a trustworthy prior boundary or an explicit ISO timestamp with timezone. The selected floor defines the beginning of intended attachment discovery; it is an operator decision, not proof of older coverage. An explicit earlier floor can widen replay; it does not shrink established coverage for an account.

PRIMARY persists completed half-open time intervals for the same account and query scope. A Full run can contribute only the actual bounded interval whose work is durable. Disjoint historical searches do not silently fill a gap. Messages outside the replay overlap remain pending when details or documents are unavailable. POTENTIAL has its own per-account, per-arrival-year checkpoint and candidate queue. Its workbook can be restored or rebuilt from validated private state without pretending that an absent workbook proves coverage.

The coordinator records stage outcomes, coverage references, report digests, and consumed source versions in per-user runtime state. A retry can skip durable completed work and revisit pending work. A no-change run can update operational status without changing financial workbook bytes. A manifest ID proves prior ingestion only; it does not prove that an attachment is still present or published.

## PDF extraction and consolidation

The coordinated financial pipeline processes PDFs. PRIMARY Full and Delta request PDF-only intake, and MANUAL scans PDFs from the user inbox. Gmail detection uses Hebrew and English signals. The older standalone gmail mode can save supported JPG, JPEG, and PNG attachments in addition to PDFs. Financial workbook extraction uses PDF sources, and the product has no OCR.

The summary reader uses pypdf and may use PyMuPDF. MANUAL also probes both readers for document type and diagnostics. Normalization helps recover visually reversed or spaced Hebrew. Extraction tracks registration, donor, receipt, tax, amount, and date as distinct evidence fields. [Summary reader](../src/receipt_summary.py) · [Hebrew normalization](../src/hebrew_text_normalizer.py) · [Metadata extraction](../src/receipt_metadata_extractor.py)

A receipt ID requires receipt-specific evidence; unrelated numbers and bare numeric filenames cannot fill it. Conflicting candidates remain unresolved. MANUAL adds document signature, actual-receipt, date, amount, and organization review gates. An approved correction is bound to a document digest and the previously published value; re-extraction does not silently replace a protected decision.

Consolidation combines strong identical copies only when identity and corroborating fields support it. Same-byte copies, independently verified receipt identity, and strict ORIGINAL/COPY pairing are distinct mechanisms. Names can identify a candidate role but do not prove a receipt number. Conflicts, incomplete groups, and protected distinct decisions stay separate for human review. COMBINED retains source publication IDs and PDF provenance; its aggregation does not erase the original account or manual report.

## Registry and Section 46 evidence

[Registry import](../src/registry_import.py) accepts a locally downloaded official CSV. [Registry sync](../src/registry_sync.py) fetches its configured official public resource, validates the download, snapshots it, and normally refreshes when due. Its registry cache identifies organizations; a match is not evidence of Section 46 approval.

[Section 46 logic](../src/section46.py) evaluates explicit evidence intervals against a donation date. The [live adapter](../src/section46_live.py) reads an official service and keeps request-bound evidence in a private cache with freshness rules. Unknown, stale, inconsistent, or unavailable evidence must remain distinct from approval and denial. An operator-attested historical document can be linked by digest through the standalone CLI. Section 46 output is an evidence status for review, not a legal determination or a guarantee of a tax refund.

## Privacy and publication boundaries

~~~mermaid
flowchart LR
    Gmail["Gmail API"] -->|Read-only OAuth| Product["Local product"]
    Registry["Official registry and Section 46 services"] <-->|Reference data and evidence| Product
    Product --> Private[("Ignored local data<br/>PDFs, OAuth, reports and state")]
    Candidate["Source, documentation and synthetic fixtures"] --> Guard["Git Guard and human review"]
    Guard -->|Owner-authorized publication| Public[("Public repository")]
~~~

Account bindings, OAuth files, saved PDFs, donor values, workbooks, source catalogs, pending queues, Section 46 request evidence, and logs belong in ignored local directories. The registry identity cache is shared reference data, while receipt-linked evidence stays private to the user. The code uses safe path checks, exclusive or atomic writes, locks, hashes, and source-version checks to reduce accidental corruption. They do not replace access controls or a consistent backup.

[Git Guard](../src/private_git_guard.py) audits staged content and optionally history for forbidden paths and secret patterns. Repository-local hooks can be installed explicitly; CI checks published content after push. Git ignore rules and Git Guard are safeguards, not encryption or a guarantee that previously committed data has vanished. The [public source manifest](../production-source-manifest.json) pins launcher-checked source bytes and must not be confused with a separately managed installed inventory. No private production checkout, credentials, or donor artifacts are distributed here.

## Windows scheduling

~~~mermaid
flowchart LR
    Prep["ProductDelta preparation"] --> Definition["Task name and in-memory definition"]
    Definition --> Register["Operator inspects and registers"]
    Register --> Event["Daily trigger or on-demand start"]
    Event --> Launcher["PowerShell launcher<br/>User, runtime and registry roots"]
    Launcher --> Wrapper["Scheduled wrapper<br/>Captures logs and returns exit code"]
    Wrapper --> Child["ProductDelta child process"]
    Wrapper -->|Opens files| Logs[("Private stdout and stderr files")]
    Child -->|Writes stdout and stderr| Logs
    Wrapper --> Result["Launcher exit code and scheduler result"]
~~~

The prepared definition uses the current interactive Windows identity. The launcher checks source hashes, then passes the scoped invocation to the scheduled wrapper. Operators verify that interactive authorization and discovery coverage work before registering the task. [Windows scheduling procedure](OPERATIONS.md#windows-scheduling)

## Known architectural limits

- Gmail search, snippets, and keyword rules can miss or misclassify receipts. Delayed search indexing is why periodic annual review remains useful.
- No OCR or image-report path is implemented. A PDF without extractable text may remain pending or rejected.
- Metadata and duplicate evidence are conservative, but extraction and human judgments can still be wrong. Reports are review aids.
- No automatic migration is supplied for an arbitrary older installation.
- The general Agent Loop Live development adapters are gated; their isolation work is separate from the product runtime.
