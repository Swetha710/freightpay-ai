# Batch uploads and saved-run audit

Implemented 2026-11-15. No live Gemini calls, financial approvals, policy changes or main-database resets were made during automated verification.

## Saved runs inspected

The local database contained 26 runs. The latest saved result for each named source invoice was compared with the requested table, including the actual PDF text for 07, 08, 18 and 19. Amounts and invoice types in those four extractions match their PDFs.

| Source PDF | Saved result at inspection | Finding |
| --- | --- | --- |
| happy-path.pdf | READY_FOR_APPROVAL | Matches |
| scanned-missing-po.pdf | NEEDS_REVIEW | Matches; explicit PO confirmation with a note is still required |
| business-duplicate.pdf | BLOCKED | Matches; approved invoice identity protected |
| partial-over-balance.pdf | NEEDS_REVIEW | Matches; balance and category capacity exceeded |
| unauthorized-charge.pdf | NEEDS_REVIEW | Matches; tolerance passes, unauthorized category and balance fail |
| non-po-emergency-repair.pdf | NEEDS_REVIEW | Matches; attach work order as supporting evidence, obtain manager authorization, then AP approval |
| 07-valid-partial.pdf | NEEDS_REVIEW | False review caused solely by an optional quantity/unit-price note; narrowly corrected in the warning control |
| 08-second-partial.pdf | READY_FOR_APPROVAL | Correct before 07 approval: the saved run saw $4,000 remaining; reprocess after approving 07 to obtain the expected balance exception |
| 09-vendor-alias.pdf | READY_FOR_APPROVAL | Matches on fresh state |
| 10-unknown-vendor.pdf | NEEDS_REVIEW | Matches |
| 11-suspended-vendor.pdf | BLOCKED | Matches |
| 12-wrong-po-vendor.pdf | NEEDS_REVIEW | Matches |
| 13-nonexistent-po.pdf | NEEDS_REVIEW | Matches |
| 14-currency-mismatch.pdf | NEEDS_REVIEW | Matches |
| 15-arithmetic-error.pdf | NEEDS_REVIEW | Matches |
| 16-partial-not-allowed.pdf | NEEDS_REVIEW | Matches |
| 17-category-over-limit.pdf | NEEDS_REVIEW | Matches |
| 18-final-under-tolerance.pdf | READY_FOR_APPROVAL | Saved policy version 2 allows 4% AND $100; $100 / $3,000 passes. Expected review assumes original policy 1 (2% AND $50). No extraction error. |
| 19-final-within-tolerance.pdf | READY_FOR_APPROVAL | Matches; $25 under $3,000 passes either policy |

An uploaded `repair-work-order.pdf` was also processed as an invoice and correctly required review. This document belongs in the repair invoice's supporting-evidence panel.

Historical run results remain immutable snapshots. Deploy/restart the updated backend, then use the existing reprocess action on 07 to apply the corrected warning handling to its preserved extraction. No model call is needed when source extraction already exists. Original warnings remain recorded in original extraction and check evidence. The exact complete optional-field note is informational only when all lines contain an amount and have null quantity and unit price; mixed/uncertain notes remain exceptions. Arithmetic, category and PO controls still apply.

Do not relax policies to force expected results. Test 18 against policy 1 in an isolated seeded database, or deliberately choose equivalent limits through the normal versioned policy workflow with a reason. Existing version 2 is retained. Approval revalidates the latest financial state even when a historical run was ready.

## Architecture and changed files

- `backend/app/main.py`: extracted shared `ingest`; single upload and new `POST /api/invoices/batch` use identical validation, document storage, exact-hash lookup, logical identity, run creation and audit behavior. Multipart field `files` accepts 1–10 items. Response `items` retains input order, each containing `filename` and either `submission` or `error`. Each file owns a separate session/transaction. Invalid PDFs, page/size violations and unexpected ingestion failures are isolated.
- `backend/app/services/workflow.py`, `backend/app/config.py`, `.env.example`: shared execution capacity gate, `INVOICE_PROCESSING_CONCURRENCY=2` (1–10). Applies to batches, single uploads, reprocessing and retries; no DB session is held while waiting. Each active workflow continues to open its own sessions. Queued runs stay Pending. Batch workers reuse the same workflow and Gemini retry/timeout logic.
- `frontend/src/BatchUpload.tsx`: selects/drops up to ten PDFs; shows sizes, removal, Process All Invoices, run polling, progress, verdict summary, existing review/execution links and individual retry. Single-file upload still opens its execution directly. Transport errors can be retried through normal hash/identity checks. Status retrieval errors offer Refresh status. Valid results remain in existing invoice/run history after leaving the batch page; file selection and batch summary are page-local.
- `backend/app/services/ai_extraction.py`, `extraction_warnings.py`: optional-field prompt clarification and narrowly scoped informational-note handling; no inferred amounts or canned extraction results.
- `backend/tests/test_batch_upload.py`, `frontend/tests/smoke.spec.ts`: real PDF ingestion, isolated SQLite, mocked Gemini, concurrency and UI regressions.

Distinct invoices get separate document/invoice/run records and the existing validation/history. Duplicate copies intentionally share an existing logical obligation: an active exact duplicate links to its current run; completed ready/review copies link to existing review; technical failures retry the same identity with a new run; approved copies run the blocking duplicate controls. A different layout with the same business key still cannot create two payable obligations. Summaries count selected files, so linked files may refer to the same run.

Processing does not reserve balances or approve invoices. Several invoices can initially be ready against one PO. Existing approval transactions serialize and revalidate the current balance, category allocations and identity before writing the unique allocation. Non-PO evidence/manager/AP controls are unchanged.

Run exactly **one Uvicorn worker/instance**, as required by the existing SQLite/in-process architecture. The concurrency cap is global within that process. Restart recovery retains interrupted runs as failed for explicit retry. A durable distributed queue/lease is outside this change.

## Manual verification

1. Configure the billing-disabled Gemini free-tier key and `INVOICE_PROCESSING_CONCURRENCY=2` in `.env`. Restart the backend with `.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`. Start Vite with `npm --prefix frontend run dev`, or build the frontend and use the backend's UI.
2. Open **Process invoice**. Drop/select 2–10 PDFs, check filename/KB and remove a file. Eleven files must show the selection-limit error. Click **Process All Invoices**.
3. Observe Pending/Processing then the individual verdicts, X of Y processed and summary. Open invoice to inspect actual source, extraction, checks and history. Use the existing human review/approval actions only after verification.
4. Mix a valid PDF with a text file named `.pdf`, a PDF over 10 MB or over three pages. Errors must remain specific to each item; valid invoices continue.
5. Include two identical PDFs. The second links to the first active run; it does not execute concurrently. An already-approved identical invoice must be Blocked. Different-layout business duplicates still use normal identity controls.
6. On a provider failure, use **Retry <filename>** for that row. Only failed execution retries, using the same logical invoice and a new run; successful rows are not resubmitted. Invalid file contents require replacing the file in a new selection. Existing history stays available after navigation; the batch summary itself is page-local.
7. For 07/08, use fresh seeded state (PO-1002 remaining $4,000): process both; approve 07 after reviewing it ($2,000 remaining); reprocess 08 and expect PO_BALANCE_EXCEEDED. If both were ready beforehand, approving both concurrently must allow only one when their total exceeds the remaining authorization. Never reset a database containing records you need.
8. Test alias/other final invoices against fresh authorized capacity; repeated approved invoices correctly become duplicates. For the exact expected 18/19 comparison use original 2% / $50 policy in an isolated test database.

## Automated verification

From the repository root run `.\.venv\Scripts\python.exe -m pytest -q`. From `frontend` run `npm run build`, `npm run lint`, `npm run typecheck`, and `npm run test:ui`. Browser tests use an isolated database on port 8011 and a guarded fixture provider; normal runtime still calls the real configured Gemini SDK.

New backend coverage includes ten independent invoices across simultaneous batch/single requests, configured capacity 1 and 2, invalid/page/oversized PDF isolation, max count, exact and business duplicates, approved duplicates, per-invoice provider failure and identity-preserving retry, competing same-PO approvals, 07/08 ordering and policy-dependent 18/19 outcomes. Browser tests cover selection/removal/drop, progress and every verdict, failure retry without successful re-upload, real mixed ingestion, single upload and existing review workflows.

Verification result (2026-11-15): **126 backend tests passed, 9 browser tests passed**. Frontend production build, typecheck, lint and Python Ruff checks passed. Backend suite reports one existing Starlette/httpx deprecation warning. No live Gemini requests were made. The main database retained 27 invoices, 26 runs, 28 documents, 2 allocations, 2 policies and 3 audit records; no active runs were interrupted. The updated local backend was started on port 8000.
