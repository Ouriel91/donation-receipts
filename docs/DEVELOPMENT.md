# Development method

Donation Receipts is a local Python product. Its AI-assisted engineering process is separate from its runtime. Users need Python, PowerShell, their own Gmail OAuth client, and local storage; they do **not** need Codex, Claude, an Orchestrator, or the Agent Loop to process receipts.

This document describes practices evidenced by the published source and records. It does not claim that every private development tool, approval artifact, or production installation is included in this repository.

## The engineering loop

The work began with written tasks and acceptance criteria. [Project rules](RULES.md) and the [task template](TASK_TEMPLATE.md) define a focused scope, affected files, risks, test evidence, and a handoff. Later [Phase 3](PHASE3.md) and [product policy](PRODUCT-POLICY.md) records resolved difficult questions about discovery intervals, date routing, identifier evidence, duplicate handling, publication, and privacy before implementation. Published code and the current Git tree take precedence over older plans.

~~~mermaid
flowchart LR
    Need[Owner need and acceptance criteria] --> Spec[Written specification and test cases]
    Spec --> Build[Codex implements a focused change]
    Build --> Harness[Synthetic harness and regression checks]
    Harness --> Snapshot[Defined diff and evidence handoff]
    Snapshot --> Review[Independent Claude review]
    Review -->|Concrete finding| Build
    Review -->|No substantive finding| Human[Human acceptance and publication decision]
    Human -->|Authorized| Publish[Commit, push, PR, merge as separate actions]
~~~

## Claudex components and responsibilities

Claudex is the project's private working arrangement for Codex, Claude, and the Orchestrator. The diagram shows their responsibilities. The public Agent Loop demonstrates part of this coordination in bounded settings.

~~~mermaid
flowchart TB
    Owner["Owner<br/>Sets scope and acceptance criteria"] --> Task[("Task and handoff<br/>Base revision, scope and evidence")]
    Task --> Orchestrator["Orchestrator<br/>Coordinates stages and routes feedback"]
    Orchestrator --> Codex["Codex<br/>Implements and addresses findings"]
    Codex --> Harness["Harness<br/>Runs the selected checks"]
    Harness -->|Test results| Orchestrator
    Orchestrator -->|Identified revision and results| Claude["Claude<br/>Reviews independently"]
    Claude -->|Verdict and findings| Orchestrator
    Orchestrator -->|Review and evidence| Decision["Owner<br/>Accepts the result and authorizes publication"]
~~~

Codex changes the scoped implementation and addresses actionable findings. Claude reads an identified revision in a fresh review context, cites concrete issues, and separates verified findings from uncertainty. The Orchestrator coordinates the handoffs among implementation, checks, and review where a runner supports them. Owner acceptance and authorization govern commit, push, PR, merge, and deployment as separate actions. [Review workflow](CLAUDE_WORKFLOW.md) · [Project rules](RULES.md)

The task and handoff record carries expected behavior, the starting revision, preserved work, the exact diff including new files, test results, and open decisions. That gives a later session or independent reviewer the evidence needed to evaluate the same candidate. Reusable guidance covers receipt detection, filesystem output, secrets, and test policy. These skills describe how to work. Runtime controls, hooks, and CI enforce their respective checks. [Task template](TASK_TEMPLATE.md) · [Project skills](skills/)

## How the workflow evolved

1. **Written scope and an offline harness.** Early work separated mailbox collection from receipt processing so fixture messages could exercise detection, attachment handling, and output paths before live provider use. Later phase specifications captured decisions on coverage, evidence, publication, and privacy. [Project brief](PROJECT_CONTEXT.md) · [Phase 3 decisions](PHASE3.md)
2. **Independent review tied to a revision.** A handoff gave Claude a defined diff and test results. Codex could resolve a finding and return the new revision for review. Snapshot experiments added checks for stale or incomplete review inputs. [Review workflow](CLAUDE_WORKFLOW.md) · [Snapshot handoff](AGENT_LOOP_SNAPSHOT_HANDOFF.md)
3. **Bounded correction rounds.** The public loop core calls implementation, tests, then review after tests pass. A test failure or actionable review finding can feed the next round, up to a maximum of three. An approval, human decision request, missing test result, invalid output, or tool error exits the loop. [Loop implementation](../agent_loop/core.py)
4. **Supervised execution experiments.** The fictional CLI demo introduced explicit operator gates. The organization-cache experiment used a Docker test worker and fixed acceptance tests, with approval scoped to a specific candidate source hash. The integration handoff records focused acceptance and broader regression runs separately, including checks run under different environment conditions. [Supervised demo](AGENT_LOOP_DEMO.md) · [Organization-cache integration](AGENT_LOOP_PRODUCT.md#approved-product-integration-2026-11-04)

## Harness engineering and test evidence

The original email harness in [src/harness_runner.py](../src/harness_runner.py) uses local fixtures and a fake provider to exercise detection and path planning without Gmail. It can write placeholder files only when explicitly run without dry-run. Unit and integration tests use synthetic PDFs, mocked Gmail responses, temporary directories, and deterministic dates to cover extraction, ownership, checkpoint recovery, report layout, duplicate policy, and Windows coordination. The development dependency file includes pytest and fpdf2 for these tests.

Synthetic inputs cover cases such as a failed download, an ambiguous receipt ID, an interrupted workbook replacement, a new account with no coverage, or a stale Section 46 response. Compare candidate and baseline behavior with the same fixtures where practical. Record scope, environment, failures, and skips so a reviewer can distinguish a regression from an environment change. Test evidence applies to the revision and environment recorded in the handoff. Human acceptance evaluates the operational outcome separately.

From a clean development checkout, install development dependencies:

~~~powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -c requirements-dev-lock.txt
~~~

For a focused change, choose relevant tests rather than a broad run by default. When a full suite is warranted, use a fresh pytest base directory because pytest may clean it:

~~~powershell
$testParent = Join-Path (Get-Location) ('tmp/pytest-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testParent -ErrorAction Stop | Out-Null
.\.venv\Scripts\python.exe -m pytest -q --basetemp (Join-Path $testParent 'run')
~~~

Report checks as **passed**, **failed**, or **not run**, with the command and environment limits. Follow current source behavior and project rules where historical guidance differs. [Testing guidance](skills/testing-policy.md) · [Project rules](RULES.md)

### Portfolio demonstration

The demonstration uses the application publisher in an isolated fixture environment. It processed seven generated PDFs through the PRIMARY and MANUAL flows with mocked Gmail and Section 46 responses, then produced the COMBINED workbook. Six receipts appear in March and one in April. The links were checked against the generated PDFs in the fixture environment. [Publication tests](../tests/test_phase3c_publication.py) · [Coordination tests](../tests/test_product_coordination.py)

Microsoft Excel displayed the March worksheet read-only. Zoom and column widths were adjusted for legibility. The capture shows the worksheet grid with the correct right-to-left orientation and visible PDF and source-list links. The workbook was closed without saving. The PNG contains only the captured grid, excluding Excel account controls and link target tooltips. [Synthetic fixture screenshot](assets/synthetic-combined-excel.png)

## Agent Loop: verified and experimental parts

| Scope | What the repository and records establish |
| --- | --- |
| Public tooling | The default Agent Loop command exercises the Mock adapters. The repository includes the loop core, tests, and handoffs. |
| Bounded experiments | The fictional CLI demo has fixed tasks and explicit START and RUN gates. The organization-cache worker experiment used fixed acceptance tests and human approval for candidate execution. The approved integration applies to the recorded source hash. |
| Private working infrastructure | Claudex's broader working arrangement and operating records are maintained separately. The published workflow records describe the roles and evidence needed for handoffs. |
| General Live adapters | The isolation gate remains closed. The Windows guest and permission checks described in the isolation record still require verification. |

The scoped controls include review snapshot verification, restricted CLI invocation, environment filtering, candidate source approval, and the Docker test worker for its fixed task. Each control applies to the documented invocation and environment. General Live isolation requires verified guest access controls, Git index controls, runtime path controls, and effective permissions. [Mock entry point](AGENT_LOOP.md) · [Live adapters](AGENT_LOOP_LIVE.md) · [Isolation record](AGENT_LOOP_ISOLATION.md)

## Why the guardrails exist

| Control | Problem it addresses | Boundary |
| --- | --- | --- |
| Written task and fixed acceptance criteria | Scope drift and ambiguous “done” | Human acceptance still decides consequential behavior. |
| Synthetic harness and local tests | Private or destructive test inputs | They do not exercise real Gmail authorization or every document layout. |
| Defined diff and independent Claude review | Self-review blind spots and stale context | Reviewer findings are assessed against the exact version; material fixes need another review. |
| Bounded correction rounds and human gates | Unchecked automated iteration | Mock and demos are separate from product operation. |
| Sandbox and execution isolation work | Model or generated code reaching credentials and host files | General Live isolation remains unverified and gated. |
| Per-user runtime locks and source hashes | Concurrent or stale publication | Backups and operator recovery remain necessary. |
| Git Guard and ignore rules | Accidental publication of private material | They are not encryption or a substitute for reviewing staged content and history. |

[Git Guard](../src/private_git_guard.py) checks forbidden private paths and secret patterns, and can audit history. [Hook installation](../scripts/install_private_hooks.py) is explicit, while [CI](../.github/workflows/private-data.yml) checks published changes. Local ignore rules hide account, receipt, report, runtime, token, backup, and log directories. The public source manifest controls launcher integrity, while an installed Production manifest is a separate operator-managed artifact. Review the exact diff and staging area before any authorized publication; keep real donor text out of prompts and reviews.

## Receipt and duplicate review follow-ups

- Preserve PDF page boundaries for invoice filtering and verify how the broader receipt-number scan feeds historical source matching. Add targeted fixtures for donor and short-tax identifier collisions, wrapped full approval labels, competing multipage identifiers, one-digit serials, and numbers that differ only in leading zeros. Strengthen the filename fallback regression to exercise the boundary with text evidence.
- Make duplicate-resolution option conflicts and integrity errors explicit. Add focused checks for stale evidence, missing review copies on repeat intake, excluded or ambiguous publication owners, wrong report years, already-published copies, and lock contention.
- Clarify the difference between repeat-submission counts and outstanding review, and surface the workbook refresh step in the resolution output. Evaluate handling for older stored identity metadata, compatible multi-source publications, and an audited reversal before expanding resolution policy.

## Documentation status and source hierarchy

For operation, use [Getting started](GETTING_STARTED.md), [Operations](OPERATIONS.md), and [Architecture](ARCHITECTURE.md). [README](../README.md) is the entry point. [RUNBOOK](RUNBOOK.md) now indexes the current guides; its previous single-account text is retained in Git history. [PROJECT_CONTEXT](PROJECT_CONTEXT.md) is marked as an early project brief. [Phase 3](PHASE3.md), [product policy](PRODUCT-POLICY.md), and Agent Loop handoffs preserve specifications and version-specific evidence; some describe proposed work or old acceptance states. Resolve any conflict against the current published source and explicit current product policy.
