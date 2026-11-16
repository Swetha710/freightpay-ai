# Verification record

Executed on November 14, 2026, in the provided Windows workspace. Results are recorded, not inferred.

| Check | Actual result |
|---|---|
| Python environment | Python 3.11.2; isolated .venv installed |
| Synthetic initialization | Database initialized, four CSV exports and five real PDFs generated |
| Scanned PDF | Integration test confirms no machine-readable text and an embedded page image |
| API smoke | Health and policy endpoints returned 200; OpenAPI exposes business routes |
| Final backend suite | **51 passed**, one third-party Starlette/httpx deprecation warning; final run 15.17 seconds |
| Python static checks | Ruff F checks passed; Python files formatted |
| Frontend production build | Passed before final accessibility/punctuation/chunk-splitting edits; TypeScript compilation included |
| Frontend lint | Passed before those final edits |
| Frontend runtime dependency audit | 0 vulnerabilities |
| Full development dependency audit | 7 moderate advisories through typescript-eslint/minimatch; compatible npm audit fix did not resolve them |
| Headless Edge smoke | **3 passed, 1 failed** on the initial browser run |
| Browser failure | Exact Demo center locator did not match accessible name Demo center 5; explicit aria-label and aria-hidden count fix written |
| Final frontend/browser rerun | Not executed: the final verification command was declined. Do not report all browser tests passed |
| Real OpenAI smoke | Not executed: no configured OPENAI_API_KEY |
| Docker build/runtime | Not executed: Docker unavailable |
| Public deployment | Not performed |

The backend tests cover exact Decimal arithmetic, required fields, reconciliation, vendor alias/ambiguity/status, currency, category/quantity/price authorization, percentage and absolute boundaries, partial balance, zero balance, duplicate identity across documents/vendors, exclusion of self and duplicate children on reprocessing, revised amounts, source evidence, real PDF validation, scanned path, persistent events/history, PO confirmation/corrections, immutable policies, model failure/retry, bounded invalid-response retries, idempotent approval, simultaneous competing approvals, stale PO state, review/rejection actions, authentication and guarded reset. Tests inject a fake extraction provider only at the provider boundary. They do not evaluate real AI factual accuracy.

Browser passes covered PO detail and opening allocations, an actual PDF upload yielding a clear missing-key failure with persisted skipped stages and document preview, and a 390-pixel mobile viewport without page overflow. The navigation test successfully traversed the other pages before its demo-link locator timed out. No browser API responses were mocked. Tests use an isolated ui-smoke database, not the main demonstration database.

The current compiled frontend in frontend/dist predates final source-only UI fixes; rebuild before single-service demonstration or deployment. Vite development serves current source. To complete frontend verification, stop any local service on port 8000, then run from the repository root:

```powershell
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
npm --prefix frontend run test:ui
```

Playwright uses an installed Edge browser on Windows and starts an isolated backend. For real AI verification configure OPENAI_API_KEY in root .env, start the normal application, reset a separate synthetic workspace and run scripts/real_ai_smoke.py. Its JSON output contains actual responses. Repeated sample submissions correctly affect duplicate results. For container validation install Docker and follow docs/deployment.md.


## Follow-up: OpenAI quota diagnosis

A minimal live provider request returned HTTP 429 with code `credit_balance_exhausted` and type `insufficient_quota`. No invoice extraction succeeded in that diagnostic. The organization associated with the configured key needs API credits before real processing can continue.

Implemented immediate, actionable errors for exhausted credits, unavailable quota, spend/usage limits, invalid credentials and model access problems. Billing/quota failures do not retry. Temporary rate limits retain bounded retries and honor numeric Retry-After delays within the worker budget; longer/date delays require a later manual retry. Failed workflow evidence stores safe provider code and retryability, not raw responses or keys. Existing historical runs remain unchanged.

Validation: **58 backend tests passed**, one third-party Starlette/httpx deprecation warning. Added coverage for credit/quota/spend/usage failures without retries, transient rate-limit delay handling and safe persisted UI errors. Backend restarted with reload enabled. Live happy-path extraction remains blocked until credits are added.


## Gemini migration and real extraction verification

The extraction integration now uses the official `google-genai` SDK (2.34.0), `GEMINI_API_KEY` and configurable `GEMINI_MODEL` defaulting to `gemini-3.1-flash-lite`. The OpenAI SDK dependency and provider were removed. Operational setup docs, the frontend configuration banner, the health endpoint, smoke scripts and provider tests were updated. Historical executions remain intact. Deterministic financial rules, vendor/duplicate/PO matching, policy aggregation and approval allocation logic were not changed.

The user confirmed that the configured Gemini key belongs to a billing-disabled free-tier project. No paid provider, billing upgrade, grounding tools, Vertex AI or alternate-model fallback was used. SDK retries are disabled; the app bounds rate-limit, timeout, network and invalid JSON retries to three attempts with safe error messages.

Executed `scripts/gemini_sample_test.py` through actual PDF upload, real Gemini extraction, Pydantic validation and all financial controls in an isolated temporary database:

| Real sample | Extraction | Actual execution | Actual business outcome | Input tokens | Output tokens | Total |
|---|---|---|---|---:|---:|---:|
| happy-path.pdf | text | COMPLETED | READY_FOR_APPROVAL | 405 | 534 | 939 |
| scanned-missing-po.pdf | vision | COMPLETED | NEEDS_REVIEW | 1,301 | 462 | 1,763 |

Both provider requests returned HTTP 200. Vision usage includes image tokens. Raw actual extraction metadata and run results are saved in `storage/gemini_sample_results.json` (ignored local runtime data). The main invoice history and PO allocations were not modified. Offline suite: **68 passed**, one third-party Starlette/httpx deprecation warning. This is evidence for these two samples, not an accuracy benchmark.

Final Gemini frontend verification: TypeScript typecheck, production build and ESLint all passed. Python dependency consistency check passed. The running backend health endpoint reports gemini-3.1-flash-lite and a configured Gemini key.


## Duplicate lifecycle correction

Implemented lifecycle-aware exact-hash ingestion and business-identity resolution. Exact failed submissions reuse the original invoice with a new run; ready/review copies link to the existing result; active duplicates cannot create overlapping execution; approved/allocated copies remain blocked. Business-key claims are serialized before financial checks; changed-layout failures resume the original identity and revised amounts remain separate review submissions. Failed runs/events are preserved without resets. Run-specific source documents are retained. No Gemini calls are required by the automated regressions.

The regression suite includes failed/null-amount reuploads, multiple legacy failed hashes, active first-upload races, changed-layout active conflicts, approved duplicates across layouts, late technical failure recovery, self-exclusion, immutable failed history, stale FAILED lifecycle with an active allocation, and revised amounts. An earlier pass completed 83 tests; the final revised-amount test is tracked in the following entry.

Final duplicate lifecycle validation: **84 backend tests passed**, including all new retry, approval, concurrency, reprocessing and revision scenarios. Ruff static checks passed. The only warning is the existing third-party Starlette/httpx deprecation. Existing data and allocations were not reset; the backend was restarted to load the fix.


## Enterprise exception-first enhancements

Completed gap assessment and ENHANCEMENT_PLAN.md. Implemented deterministic exception cards; editable header/line workspace beside the original PDF; persisted optimistic-version review drafts; genuine Non-PO evidence, request, independent simulated manager authorization, fingerprint invalidation and unique expense approval; richer SQL filters/sort/pagination; vendor/reason/date reporting; CSV/ZIP downloads; independent batch uploads; and a sixth real repair invoice/work-order demo. Gemini and all existing financial/duplicate/PO allocation controls remain in use. Tables/indexes are additive; no existing history has been reset.

Initial phase: 91 backend tests passed. Full new backend integration: 101 tests passed; Python F checks passed after declaring the browser ASGI export. Frontend typecheck/build/lint passed. Initial enhanced browser run: 6 of 7 passed, including complete Non-PO authorization and approval; the field-correction case exposed a note-entry timing window during revalidation. Action-time field locking has been implemented and the full browser rerun is in progress. Real Gemini smoke verification is tracked separately.


## Final enterprise enhancement verification

# Enterprise enhancement verification (November 14, 2026)

- Final full backend suite: **112 passed**, one existing third-party Starlette/httpx deprecation warning, 29.79 seconds.
- Python Ruff F static checks: passed.
- Frontend TypeScript typecheck, production build and ESLint: passed.
- Headless Edge browser suite: **7 passed**, 39.6 seconds. It covers navigation/reports, opening PO allocations, autosaved draft reload + correction + approval, evidence and independent manager authorization + Non-PO approval, queue filters and CSV download, mixed valid/invalid batch intake, and mobile overflow.
- Browser tests use the actual API/database/rules with a guarded test-only provider fixture on port 8011 and a separate database. They do not measure real model accuracy.
- Real Gemini text invoice: COMPLETED / READY_FOR_APPROVAL (962 tokens reported).
- Real Gemini scanned invoice: vision path / COMPLETED / NEEDS_REVIEW (1,764 tokens reported); recovered from one actual provider 503 through bounded retry.
- Real Gemini emergency-repair invoice: extracted with the real provider, attached an actual synthetic work-order PDF, submitted analyst review, authorized as the separately simulated manager, revalidated READY_FOR_APPROVAL and approved into the unique expense ledger. Revalidations reused original extraction. Final successful extraction reported 868 tokens. All smoke transactions used isolated temporary databases.
- Initial real Non-PO checks uncovered redundant missing-PO model notes. The fix resolves only complete missing-reference statements after explicit PO confirmation or current Non-PO authorization. Original notes remain and unrelated/mixed tax/money/unreadable-reference warnings remain review failures; dedicated tests cover these boundaries.
- Actual extraction/run artifacts: storage/gemini_sample_results.json and storage/non_po_gemini_results.json (ignored local runtime files).
- Main database counts before/after additive startup matched exactly: 8 invoices, 7 runs, 7 documents, 2 PO allocations, 1 audit record, 2 policy versions. There were no active runs at restart. Existing records were not reset. A synthetic RoadLink vendor and new review/evidence/expense tables and indexes are additive.
- No actual payments, external clarification messages, paid fallback services, public deployment or Docker execution are claimed.

## Remaining limitations

Simulated manager/analyst role selection is not SSO/RBAC. Human review of evidence is not proof of authenticity. Non-PO categories are limited to fictional emergency repair/roadside/towing policies; ordinary freight remains PO-controlled. No approved-invoice reversal, PO amendment UI, external email/ERP notification, production queue, object storage, tenant isolation or warehouse-scale reporting is implemented. Draft autosave has optimistic conflicts; a conflicting save requires operator resolution rather than silently overwriting another draft. Unsubmitted Non-PO form fields are browser-local; submitted requests and review drafts are server-persistent. CSV exports cap at 10,000 rows and ZIP at 50 MB / 50 selections. The worker remains single-instance and non-durable.

## Files changed

- Backend: app/models.py, api_support.py, schemas.py, main.py, seed.py; api/enterprise.py; services/non_po.py, explanations.py, extraction_warnings.py, reporting.py; existing controls/orchestration/duplicate hooks in decision_engine.py, workflow.py, duplicate_detection.py; Gemini prompt guidance in ai_extraction.py. Existing PO financial calculations are preserved.
- Frontend: InvoiceReview.tsx, ExceptionExplanation.tsx, QueueTools.tsx, DashboardReports.tsx, BatchUpload.tsx; pages/InvoiceDetail.tsx, operations.tsx, workspace.tsx; App.tsx, components.tsx, api.ts, types.ts and styles.css.
- Verification: tests/test_enterprise_review.py, test_enterprise_reports.py, ui_test_app.py; frontend/playwright.config.ts and tests/smoke.spec.ts; scripts/gemini_sample_test.py and generate_sample_invoices.py.
- Artifacts/docs: sixth invoice and work-order PDFs, screenshots, ENHANCEMENT_PLAN.md, README.md, PROGRESS.md, market_research.md, demo_guide.md, business_rules.md, assumptions.md, interview_preparation.md and verification.md.
