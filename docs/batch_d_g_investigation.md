# Batch D / G: reproduction, evidence and fixes

## Findings from the actual workspace

The running API on port 8000 was checked against invoice `ecb57625a1dc49eba657e16eb151aa88`; it matched the inspected `storage/freightpay.db`. No local records, policies, approvals or allocations were reset or changed during this investigation. Automated requests use isolated test databases and mocked Gemini. No live extraction calls were made.

The complete selected extracted JSON, SHA-256 hashes, canonical keys, run-to-invoice mappings, allocations, identity audit records and actual SQLite DDL/indexes are in [batch_d_g_evidence.json](batch_d_g_evidence.json). It excludes unrelated uploaded documents.

### Batch D

| Actual record | Value at inspection |
| --- | --- |
| PO-1002 authorization | $10,000 |
| ACTIVE allocation, invoice `seed-partial-002` | $6,000 |
| Invoice A `ecb57625a1dc49eba657e16eb151aa88` | `QA-2026-07`, $2,000, PROCESSED / READY_FOR_APPROVAL |
| Invoice B `90fdafc0b1c242a0b6290d3dc1f8ed8e` | `QA-2026-08`, $2,500, PROCESSED / READY_FOR_APPROVAL |
| A run `f363ffd3246d47d7b2c2f400ef12578a` | Recorded $4,000 remaining |
| B run `66ed6e0606454a47b7c3d790f2602cc1` | Recorded $4,000 remaining |
| New allocations for A/B | None |
| Approval audit actions for A/B | None |

**A committed overspend was not reproduced.** The actual records show two initially eligible invoices, with neither approved. Before any fixes, the new sequential and concurrent tests already rejected the second competing approval with HTTP 409 and preserved the PO cap. `balance()` sums all committed ACTIVE allocations. `approve()` acquires SQLite `BEGIN IMMEDIATE`, reads invoice/latest run/current policy, re-evaluates controls, inserts one allocation, marks approved and commits under that same transaction. Allocation insertion is real, not a UI-only operation.

**The reproduced defect was stale eligibility/error handling.** On the existing rejection branch, the result was rolled back, leaving the current invoice READY_FOR_APPROVAL after its eligibility became stale. The response message omitted the requested and remaining amounts even though detailed checks contained them. The frontend displayed that generic error but retained the approve action and did not refresh queries after failure. It did not falsely mark a rejected invoice APPROVED, but it continued to present stale approval eligibility.

The rejection now commits only the updated current verdict and an APPROVAL_REJECTED audit with fresh checks; it creates no allocation and never marks the invoice approved. The immutable processing run remains the original snapshot. A failed balance check returns HTTP 409 with `requested_minor`, `available_minor`, `revalidation_required: true` and an explanation such as:

> Approval rejected: requested $2,500.00; available PO balance $2,000.00. Revalidate current controls before approval.

The UI invalidates queries after 409, removes approval, shows the explanation and offers **Revalidate current controls**. Reload retains the revoked eligibility. Successful approval still requires fresh validation inside the same allocation transaction. Processing introduces no reservation.

### Batch G

| Actual record | Value at inspection |
| --- | --- |
| Original invoice `33906cee3a9a49b5aab0d59d57594ca3` | NorthStar Freight LLC / INV-2026-001 / USD 5,000 |
| Original hash | `ffb022983b013887ff44bc4b36afacc190a2fa04b95cbe0f87aaef2fd268d5e9` |
| Changed-layout submission `bf644d5b72244eb3adbb2aca48de3a43` | Same supplier, number and amount; lifecycle LINKED; canonical_key null |
| Changed-layout hash | `3b60bc493369dff900b1bce5bc291d07d51436cda82021855ebc1a9ecd212f20` |
| Canonical key | `US-LOGISTICS\|V-001\|INV-2026-001` on the original only |
| Linked run `151b1bcf5f6e4f03ae977f12bb88b91f` | invoice_id points to original; metadata linked_existing_invoice points to original |
| SQLite constraint | `UNIQUE(canonical_key)` exists in the actual table; `sqlite_autoindex_invoices_2` is unique |

**Independent approvable duplicates were not reproduced in these current records.** The stored extracted supplier/number/amount agree. The app uses its configured single legal entity `US-LOGISTICS`; it does not infer a new buying entity from each PDF. Existing business lookup includes ready/review states, and identity lookup/claim is serialized before financial processing. New sequential/concurrent reproductions with three distinct hashes already produced one canonical root and at most one allocation before the fixes. Technical retries and different-amount revisions remain subject to the existing policies.

**The reproduced UI defect was that linked completed runs displayed READY_FOR_APPROVAL as if each row were a separate payable.** Polling was resolving the correct canonical invoice IDs, but the submission relationship was hidden. Linked rows now display **Linked**, explain that no additional payable exists and continue to open the canonical review page. Progress counts selected files. Linked submissions are counted separately in the summary and excluded from ready/review counts, so the same obligation is not presented as two payable successes.

**An additional legacy-data defect was reproduced in an isolated test:** business lookup previously matched only canonical_key, so a root with populated normalized identity but a null key was missed. This was not present in the inspected G records. Lookup now also checks entity/vendor/normalized number on root records, avoiding linked aliases. A final independent approval identity check also refuses another live/allocated root; an unallocated technical failure remains retry history. No revisions or failures are automatically promoted to separate approved obligations.

## Before and after tests

All reproductions were added and run before production fixes:

- New backend D/G group before: **6 passed, 2 failed**. Existing PO locking/allocation and current-schema sequential/concurrent business protection passed. Amount-specific/revalidation rejection contract and legacy null-key linking failed.
- New linked-row browser reproduction before: **failed**, showing two Ready badges instead of one Ready and one Linked.
- New real-endpoint D browser reproduction before: **failed**, because the rejection omitted amounts and retained stale approval eligibility.
- After: the D/G plus migration tests pass, including the additional independent approval-guard test. Full regression totals are recorded at the end after verification.

Tests verify $8,000 committed allocations and $2,000 remaining after A; HTTP 409 and no B allocation/APPROVED lifecycle; simultaneous approval never over $10,000; ready and review business duplicates sequentially/concurrently; distinct SHA-256 hashes; one canonical root; attempts against both provisional and polling-resolved IDs; one allocation; legacy null-key rows; schema uniqueness; and rejection persistence across browser reload. The full suite includes Batch C exact duplicates, revisions, failed technical retries, Non-PO authorization and single upload.

The copied PDFs in `data/regression_invoices` are byte-for-byte copies of the user's existing uploaded synthetic files. Their amounts/identifiers were not edited. Automated test provider responses use the same financial inputs and are confined to tests.

## Files changed

- `backend/app/main.py`: startup constraint verification, additional final approval check, amount-specific 409 contract, persisted revocation and rejection audit.
- `backend/app/services/duplicate_detection.py`: normalized-root fallback for legacy missing keys and final approval conflict query.
- `backend/app/services/schema_integrity.py`: detect real uniqueness; add a missing unique index or refuse conflicting legacy identities without deleting records.
- `frontend/src/api.ts`: preserve HTTP status and structured error detail in ApiError.
- `frontend/src/InvoiceReview.tsx`: refresh on rejected approval and require revalidation.
- `frontend/src/BatchUpload.tsx`, `frontend/src/types.ts`: visible linked submissions and preserved response disposition.
- `backend/tests/test_reported_batches.py`, `test_schema_integrity.py`, `ui_test_app.py`, `frontend/tests/smoke.spec.ts`: failure reproductions and regressions.
- `data/regression_invoices/*.pdf`: existing source PDFs preserved for repeatable manual/browser tests.
- This guide, JSON evidence, README and PROGRESS: findings and verification instructions.

## Database migration and startup

**No reset or data migration is required for the inspected database:** its canonical unique constraint already exists. Restart the backend to load the new code and refresh the frontend. Run one API worker as required by the existing SQLite/in-process scheduler.

For legacy tables that have canonical_key but lack uniqueness, startup checks the actual schema and adds `uq_invoices_canonical_identity`. It does not assume `create_all()` alters an existing table. Conflicting non-null keys cause a clear startup failure without deleting data; back up and reconcile canonical owners/aliases and any historical allocations before retrying. A missing canonical_key column also fails with a migration instruction. Null-key legacy identities are detected by the normalized-root fallback; they are not blindly backfilled or merged. Never reset a database merely to mask an identity or allocation conflict.

## Exact manual verification

1. Restart the backend from the project root:
   `.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`.
   If using Vite, keep it running; for the backend-served UI use the freshly built frontend. Refresh the browser. Existing Gemini settings remain unchanged.
2. **D:** In Process invoice select `data/regression_invoices/07-valid-partial.pdf` and `08-second-partial.pdf`, then Process All Invoices. On the current state these may link to the existing A/B reviews listed above. Confirm both have PO-1002 and source totals $2,000/$2,500, with $4,000 current remaining. Ready does not mean approved.
3. Open A, enter a review note and click **Approve eligible invoice**. Inspect PO-1002: allocations must be the historical $6,000 plus A $2,000, remaining $2,000. Open B's existing ready review (or keep it open beforehand), enter a note and attempt approval. Network response must be **409** with $2,500 requested and $2,000 available. B remains unapproved, total allocations remain $8,000, and the approval action disappears. Use **Revalidate current controls**; the new run must have PO_BALANCE_EXCEEDED. Original ready run remains in history.
4. The automated simultaneous-request D test is the reliable race reproduction. For a manual two-tab race, begin from the same opening state in a separate synthetic test workspace: submit approval requests for A/B together. Only one may succeed; total committed allocations must never exceed $10,000. Do not repeat this against already-consumed state and expect the original opening balances.
5. **G:** On unused PO-1001 capacity, upload `data/sample_invoices/happy-path.pdf` and `data/regression_invoices/happy-path-layout-b.pdf`. They have the different hashes above and identical business identity. Repeat sequentially and in a batch. Inspect each extraction/identity event and Open invoice link: one canonical root, other submissions visibly Linked or blocked from concurrent execution. The canonical invoice may already exist in this workspace; this is expected.
6. Approve that canonical happy-path invoice once after reviewing it. PO-1001 must have one new $5,000 allocation and zero remaining. A repeated approval request to the same canonical ID can return HTTP 200 with `idempotent: true`; this creates no second allocation. A provisional linked submission cannot be independently approved. An approved duplicate uploaded afterward must be Blocked. No test requires automatically approving a duplicate or relaxing policies.

## Final verification

**137 backend tests passed, 11 browser tests passed.** Frontend build/typecheck/lint and Python Ruff checks passed. The backend suite includes the existing Batch C duplicate tests and all earlier retry, revision, allocation and Non-PO regressions. The sole warning is the existing Starlette/httpx test-client deprecation. The final browser pass includes the corrected linked-summary count assertion and actual D rejection across reload. No live Gemini requests were made.

The main database was rechecked after tests: only the seeded $6,000 PO-1002 and $2,000 PO-1099 allocations remained; the actual A/B invoices were still PROCESSED / READY_FOR_APPROVAL. All approval experiments and migration simulations ran against isolated databases. Restart the running backend before manual verification; no reset is necessary.
