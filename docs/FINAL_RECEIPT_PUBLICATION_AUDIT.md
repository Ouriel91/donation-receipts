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
