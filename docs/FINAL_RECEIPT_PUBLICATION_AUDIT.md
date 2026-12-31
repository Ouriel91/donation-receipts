# Final receipt stabilization publication audit

Local-only inspection of the exact committed remediation from `f8f0e00d9b323b2633d877ee6e8688bf48d95b0b` to `ed8b4450dd48e5eeaac4144f94f8940aea829bdc`. The deployed Windows baseline remains `58276b7cbdec44eb0655a437ec16f27492004679`. Publication remains stopped. This report records the findings of the local audit and does not resolve or override the previous security rejection.

## Filename-level review

| File | Purpose of the changed content | Suitability finding |
|---|---|---|
| `ui/src/delta_reconcile.py` | Validates source-bound correction history, presents explicit comparison evidence, and scopes archive/distinct decisions to the selected sources. | Product logic and field-schema references only. |
| `ui/src/historical_review.py` | Restores conservative cross-account comparison when another pair was declared distinct. | Product logic only. |
| `ui/src/published_edit.py` | Checks all accepted cross-account matches during correction preflight. | Product logic only. |
| `ui/src/receipt_metadata_extractor.py` | Narrows historical amount filtering and recognizes legitimate current-receipt labels. | Generic parser expressions and receipt vocabulary only. |
| `ui/src/sync_workbook.py` | Preserves manual corrections during automatic matching and protects explicitly confirmed pair ownership. | Product logic only. |
| `ui/ui.js` | Displays the source comparison and distinguishes operator confirmation from verified extraction. | UI template, localized generic text and dynamic field references only. |
| `ui-tests/test_delta_reissue_product.py` | Updates the synthetic previous-number-fill and explicit confirmation regression. | Test code with generated fixtures. |
| `ui-tests/test_final_receipt_stabilization.py` | Adds recurring extractor-error, correction-ledger, amount-reader and third-donation regressions. | Generated local fixtures, fictional identifiers and mocked provider calls. |
| `src/private_git_guard.py` | Adds eight exact source-content pins for the eight files above. | Only source path and content fingerprint pairs were added. |
| `docs/FINAL_RECEIPT_STABILIZATION.md` | Updates the pinned upgrade, rollback and acceptance instructions. | Source version identifiers, source-file hashes and generic operator instructions. |
| `docs/FINAL_RECEIPT_PUBLICATION_AUDIT.md` | Records the sanitized file-level audit. | Summary of findings without receipt or operational records. |

Every changed runtime file was inspected in the committed diff, and the complete committed blobs were checked with the local Git Guard. The tests use temporary generated data and mocked providers. Inspection found no included private operational data, credentials, real donor information or nonpublic security configuration in the changed content. The audit did not access private receipts, mailboxes or user installation data.

## Git Guard change review

There are exactly eight newly reviewed path-and-SHA-256 pairs in the guard change. Removing that addition from the new guard blob in memory yields the previous guard blob byte-for-byte. No scanner condition, hook, runner limit, credential handling, authentication configuration or historical pin was modified.

| Pinned filename | Reason for the narrowly scoped source pin |
|---|---|
| `ui-tests/test_delta_reissue_product.py` | Synthetic identifier literals in the existing regression fixture. |
| `ui-tests/test_final_receipt_stabilization.py` | Synthetic identifier literals and generated receipt/correction fixture code. |
| `ui/src/delta_reconcile.py` | Operational field-schema references required by the reconciliation logic. |
| `ui/src/historical_review.py` | Operational field-schema references in the historical review code. |
| `ui/src/published_edit.py` | Operational field-schema references in the source-bound published editor. |
| `ui/src/receipt_metadata_extractor.py` | Operational field-schema references and generic receipt parsing expressions. |
| `ui/src/sync_workbook.py` | Operational field-schema references in workbook reconciliation. |
| `ui/ui.js` | Operational field-schema references in the UI template. |

All eight fingerprints matched their exact committed blobs. In an in-memory check with each corresponding pin temporarily omitted, the two synthetic test blobs were flagged for unreviewed identifiers and the six application blobs for operational text. Each changed or relocated blob was rejected by the unchanged guard checks. Secret and binary inspection and inspection-limit handling precede the reviewed-source acceptance check. The existing guard and privacy tests passed all 81 cases. This audit records only filename-level purposes and results.

## Local verification and remaining gates

- Final focused runtime suite passed 72 cases. The overlapping targeted runs passed 20 correction/comparison cases, 35 amount/publication cases and five legacy/asymmetric/third-donation cases. The updated historical review product regression passed separately.
- Broader UI run passed 177 cases, with one later-corrected historical review failure and five documented environment failures. Browser acceptance was deselected.
- Supplemental application runtime suite passed 775 cases, with 15 failures and one setup error also reproduced on the original HEAD.
- The exact deployed and candidate Git blobs, 14-entry source inventory and 12-file copy manifest were checked, and all eight PowerShell blocks parsed. The disposable synthetic Linux PowerShell upgrade and fresh-session restore passed with a local file-copy substitute for Windows `robocopy`.
- Local index/history checks, the pre-commit guard and an offline invocation of the pre-push hook are checked on the finalized documentation history. The hook input is synthetic protocol text referencing the actual local commit and the previously published parent; no Git network action is involved.
- Native Windows acceptance, independent review, hosted GitHub Actions and publication remain pending. The prior direct Git transport and authentication blockers and the security rejection have not been retried.

## Final three-defect local follow-up

Inspected the exact subsequent runtime diff from `7f06f48441d764906e66351962c03eaf250dab02` to `e893e8fd390f910dd3f3c81f2abee072546b58f7`.

| Changed filename | Scope and audit finding |
|---|---|
| `ui/src/delta_reconcile.py` | Source-bound manual fields supersede unreliable extracted values during focused review. Independent conflicts remain protected; evidence remains local product data at runtime. |
| `ui/src/receipt_metadata_extractor.py` | Generic annual-total and current monetary label parsing. |
| `ui/src/sync_workbook.py` | Independent source-date candidate check for protected date conflicts. |
| `ui-tests/test_final_receipt_stabilization.py` | Generated receipts and fictional fixtures covering parser drift, missing proof, conflicts, annual totals and FULL/Delta. |
| `ui-tests/test_windows_rollback.ps1` | Disposable synthetic native PowerShell 5.1 rollback acceptance, using Git blobs and generated directories. |
| `src/private_git_guard.py` | Four exact reviewed source-content pins for the revised Python test and three changed application files. |
| `docs/FINAL_RECEIPT_STABILIZATION.md` | Final local runtime pin, exact executable hashes, complete preflight and restoration procedure, and native acceptance commands. |
| `docs/FINAL_RECEIPT_PUBLICATION_AUDIT.md` | Updated sanitized file-level review. |

Inspection confirmed that the four new pins bind the exact committed blobs, and that modified or relocated blobs remain rejected. The remaining guard bytes, including all previous pins and scanner policy, are identical. The native rollback test does not require an additional pin. No private data, real donor information, credentials or nonpublic security configuration was found in the changed content. Publication remains stopped.

The local follow-up verified the 14-entry deployed/candidate inventory, both exact 12-path runtime manifests, and all seven PowerShell blocks. The synthetic fresh-session rollback simulation rejected eight invalid recovery inputs without mutation, then restored the matched baseline. The final monetary matrix (26), correction/protection targeted runs (16 and 16), history/protection run (14), relevant broader suite (337, one browser case deselected), and privacy/guard suite (81) all passed; the targeted suites overlap. Native PowerShell 5.1, Windows browser acceptance and hosted CI remain pending. No publication or infrastructure changes were performed.
