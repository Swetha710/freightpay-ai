# FreightPay AI

**Intelligent invoice processing. Trusted financial decisions.**

A full-stack, production-inspired Accounts Payable case study for a fictional US logistics enterprise. Upload a real PDF, inspect AI-extracted fields and evidence, follow deterministic financial checks, resolve exceptions and approve an eligible invoice. Approval allocates a purchase order; it never sends a payment.

## Architecture

React + TypeScript + Vite + Tailwind, Lucide, React Router, TanStack Query and Recharts communicate with FastAPI. SQLAlchemy persists documents, logical invoice identities, submission attempts, invoice/PO lines, policy versions, runs, stage events, audits and allocations in SQLite. PyMuPDF reads text and renders scanned/mixed pages; the official google-genai SDK performs real structured extraction. Decimal and integer cents implement financial decisions. No queues, agents, RAG or vector database are required for this explicit workflow.

See [architecture](docs/architecture.md), [rules](docs/business_rules.md), [assumptions](docs/assumptions.md), [demo guide](docs/demo_guide.md), [interview preparation](docs/interview_preparation.md), [deployment](docs/deployment.md), and [verification](docs/verification.md).

## Local setup (PowerShell, from this repository root)

Requires Python 3.11+, Node 22+ and an Google Gemini API key for actual AI processing. The workspace includes a prepared `.venv` and installed frontend dependencies after implementation; a new developer runs:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock.txt
Copy-Item .env.example .env
npm --prefix frontend ci
.\.venv\Scripts\python.exe scripts/seed_database.py
.\.venv\Scripts\python.exe scripts/generate_sample_invoices.py
```

Edit `.env` and set `GEMINI_API_KEY`. Do not put it in frontend variables or source files. The configured default model is `gemini-3.1-flash-lite`; `GEMINI_MODEL` can select another available model that supports images and structured outputs. The integration follows the official [structured outputs documentation](https://ai.google.dev/gemini-api/docs/structured-output).

Start the backend from the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
npm --prefix frontend run dev
```

Open **http://localhost:5173**. API docs: **http://127.0.0.1:8000/docs**. Vite proxies `/api` to the backend. Run the backend from the root so `.env`, SQLite and storage resolve consistently. On macOS/Linux use `.venv/bin/python` instead of the Windows interpreter path.

For a single local service, build before starting/restarting the backend:

```powershell
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Then visit **http://127.0.0.1:8000**. FastAPI serves the compiled React app; unknown `/api` routes remain JSON 404s.

## Configuration

| Variable | Default / purpose |
|---|---|
| `GEMINI_API_KEY` | Required for real extraction; missing key produces a visible failed run |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite`; structured outputs and vision required |
| `AI_TIMEOUT_SECONDS` | 60 per attempt; at most 3 attempts with transient retry/backoff |
| `DATABASE_URL` | `sqlite:///./storage/freightpay.db` |
| `STORAGE_DIR` | `storage`; immutable uploaded PDFs |
| `CORS_ORIGINS` | `http://localhost:5173`; comma-separated exact origins |
| `ACCESS_TOKEN` | Optional locally; set a strong secret for a hosted demo |
| `DEMO_RESET_ENABLED` | `false`; enable only on a synthetic local demo |
| `MAX_UPLOAD_MB` / `MAX_PAGES` | 10 / 3 |

The protected UI asks for `ACCESS_TOKEN`, stores it in session storage and sends Bearer authentication. The backend checks every business API, including documents and samples. Health is deliberately public and contains configuration flags, never secrets. The analyst identity is a clearly labeled demo identity, not real authentication/RBAC.

## Initialization and persistence

Startup creates missing tables and seeds an empty database. `scripts/seed_database.py` also exports synthetic CSV snapshots to `data/`. Opening allocations are $6,000 on PO-1002 and $2,000 on PO-1099. The happy-path invoice is independent of the seeded duplicate. Sample PDFs use real text except the genuine image-only scanned fixture. No model result is hardcoded into the application. Test-only fake extraction lives in `backend/tests`.

Database creation uses `Base.metadata.create_all`, not an incremental schema migrator. If changing the schema after initialization, introduce Alembic migrations; do not delete a database containing history. Uploaded files and SQLite persist under `storage/` and are ignored by Git.

## Workflow and business controls

The server records PDF ingestion, text/vision understanding, structured extraction, validation, vendor matching, duplicates, PO matching, policy evaluation, source evidence and final decision. The UI polls live runs every 750 ms. There are no artificial stage delays. Reprocessing retains original extraction and appends source-backed corrections to a new execution; it reruns dependent deterministic checks without unnecessary AI cost. Failed extraction retries the actual provider.

- `READY_FOR_APPROVAL`: eligible for human review/approval; not paid.
- `NEEDS_REVIEW`: missing/ambiguous data, unmatched PO, unsupported currency/tax/type, balance or line exceptions.
- `BLOCKED`: confirmed duplicates or suspended/inactive vendors.
- Technical failures have `FAILED` execution and **no business decision**.

Money is exact integer cents and Decimal. Final amount variance must pass **both** 2% and $50 limits. A separate hard allocation limit always applies. Category budgets and cumulative quantity/unit-price constraints are checked independently. Partial invoices do not fail just for being smaller than a PO. Unknown vendors and fuzzy-only matches never auto-approve. Business identity preserves punctuation and leading zeroes while normalizing surrounding whitespace/case. Duplicate submissions link to an original record; only canonical identities can be allocated.

Approval obtains a SQLite immediate write transaction, checks the most recent eligible run, revalidates against current policy/vendor/PO/duplicate/balance data, then atomically creates a unique allocation and marks approval. Repeated approval is idempotent. Concurrent eligible invoices compete for current remaining authorization; the loser must reprocess.

## Demo

Open **Demo center**, process each scenario through the same upload endpoint, and inspect its live run and invoice detail:

1. Clean NorthStar invoice / PO-1001 / $5,000 -> ready. Add a review note, approve, and inspect the PO's $0 remaining balance.
2. Scanned BlueRiver invoice / missing PO -> review. Inspect two plausible candidates, add a reason, confirm PO-2001 and inspect the new ready run.
3. Changed-layout NorthStar archival invoice -> blocked by seeded business duplicate, independently of scenario 1.
4. Partial $5,000 / PO-1002 with $4,000 remaining -> review.
5. $5,030 invoice / unauthorized detention -> amount tolerance passes; unauthorized charge and hard allocation limit fail -> review.

Results above assume a fresh/reset database and correct real extraction. Repeating samples correctly produces duplicate exceptions. To reset, set `DEMO_RESET_ENABLED=true`, restart the server and use the confirmation phrase in Demo center. Reset removes all database demo history, reseeds procurement and leaves orphaned PDF files for explicit operator cleanup. Do not enable reset on a shared production deployment.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
```

Tests exercise production rule functions and real API/PDF/database execution with an explicitly injected provider in an isolated temporary database. They do not measure real model accuracy. For optional real AI verification, start the server, reset a synthetic workspace, then:

```powershell
.\.venv\Scripts\python.exe scripts/real_ai_smoke.py
```

This incurs actual API calls and stores actual run responses in `storage/real_ai_smoke_results.json`. It never invents a pass rate. See `docs/verification.md` for checks actually executed during implementation.

Browser smoke tests use Playwright and an installed Edge browser on Windows (`npm --prefix frontend run test:ui`); the config starts a guarded test-only backend serving the compiled app on port 8011; its SDK boundary uses fixture extraction while the production financial API executes normally. Build first. On another OS install Chromium and change the configured browser channel or set `PLAYWRIGHT_BROWSER_CHANNEL=chromium`.

## Docker / deployment

```powershell
docker compose up --build -d
```

Open **http://localhost:8000**. The multi-stage backend Dockerfile builds React and serves it with FastAPI in one container. A named volume persists database/documents. An optional separate nginx UI is available through `docker compose --profile separate-ui up --build -d` at port 8080. Configure `.env` before startup. Do not run multiple API workers against this in-process scheduler. See [deployment instructions](docs/deployment.md) for a persistent single-instance host.

## Limitations

This is a synthetic interview MVP, not production enterprise security or a payment system. No SSO/RBAC, tenant isolation, ERP/receipts, allocation reversal, PO amendment UI or durable jobs are implemented. Procurement updates are operator-managed. Category-level authorization aggregates PO lines; multiple independently priced lines within one category need explicit line IDs before production use. Model facts still require verification, especially images. Header and line corrections retain original output; unresolved extraction warnings intentionally require source/procurement clarification rather than a generic override. An identical upload after technical failure automatically creates a new run on the original logical invoice. Identical ready/review uploads return the existing invoice and run; active duplicates are rejected and approved duplicates remain blocked. SQLite and local storage require persistent disk and one instance. Full production requirements are in the assumptions/deployment documents. No public deployment is claimed.


## Gemini free-tier development

Create a key at https://aistudio.google.com/api-keys using a project with paid billing disabled. Put `GEMINI_API_KEY` in root `.env`; the default `GEMINI_MODEL` is `gemini-3.1-flash-lite`. Restart FastAPI after changes. The application calls only the Gemini Developer API via `google-genai`; it never falls back to OpenAI, Vertex AI, another model or paid tools. Billing tier is a project setting, not an SDK flag: a billing-disabled project is necessary to ensure calls remain free. Free-tier availability and quotas depend on Google's current model/project limits: https://ai.google.dev/gemini-api/docs/pricing.

Text PDFs send extracted page text. Image-only/mixed PDFs also send actual PNG page bytes as image parts. Gemini returns JSON constrained by the existing Pydantic schema; the server independently validates that JSON. All vendor, duplicate, PO, Decimal, policy, approval and allocation controls are unchanged. No financial decision is delegated to Gemini.

Requests have a configurable timeout (seconds converted to SDK milliseconds) and at most three application attempts; SDK retries are disabled to prevent multiplying attempts. Temporary quota/rate-limit, network, timeout and invalid-response errors surface as failed executions with safe recovery guidance. Retry-After/RetryInfo waits up to 20 seconds are respected; longer waits require a later manual retry. No paid upgrade is attempted. A successful response records provider, model, input/output/total token counts and duration; reused extractions do not call Gemini again.

For a real smoke test using a running backend and a free-tier key, run `python scripts/real_ai_smoke.py --sample happy-path`. Add `--sample scanned-missing-po` to exercise vision. The script uploads the actual PDF through the normal API and records actual results under storage; no synthetic extraction result is substituted. Do not reset existing history just to run this test.


Real Gemini verification on November 14, 2026: `python scripts/gemini_sample_test.py` processed the actual happy-path PDF (text; READY_FOR_APPROVAL) and scanned/missing-PO PDF (vision; NEEDS_REVIEW) using `gemini-3.1-flash-lite` and a user-confirmed billing-disabled free-tier project. Both Gemini calls returned HTTP 200. The test uses a temporary seeded database and never approves invoices or changes the main demo history. Actual extraction and run responses are recorded in `storage/gemini_sample_results.json`. Offline regression result: 68 tests passed. For reproducibility, install `backend/requirements.lock.txt`; `requirements.txt` declares the direct dependency intent.


## Duplicate submissions and technical retries

Exact-document lookup resolves submission links and checks persisted run/approval state before creating work. Re-uploading an identical failed PDF resumes its existing invoice ID with a new run; old FAILED runs and events remain unchanged. Concurrent identical uploads return HTTP 409 with the existing invoice/run IDs. Ready/review invoices link to the existing result without another financial obligation or model request. Approved copies remain separate blocked submission records with no canonical payable key; active allocations prevent retry from bypassing approval even if a lifecycle field is inconsistent.

Changed-layout submissions require extraction to identify the business key (buying entity, exact matched vendor, conservatively normalized invoice number). That key is claimed under the same SQLite write transaction as lookup. A matching failed identity is resumed; ready/review submissions link to the existing identity and decision, retaining the result's policy version; an active match stops the incoming financial pipeline. Different known amounts remain potential revisions requiring review. Reprocessing excludes the current identity and its submission aliases. Each run retains the document that was actually processed. No database reset or deletion of historical runs is required.

Upload responses include a `disposition`: `NEW_SUBMISSION`, `RETRY_EXISTING`, or `LINKED_EXISTING`. For business identities discovered during extraction, inspect the completed run's `invoice_id` to open the resolved invoice.


## Enterprise exception-resolution enhancements

See [research and feature mapping](docs/market_research.md) and [implementation plan](ENHANCEMENT_PLAN.md). Existing invoice records, immutable PDFs, runs, policies and allocations are preserved. Startup adds new review/evidence/Non-PO tables and missing query indexes; it does not reset existing data or call Gemini. Back up storage before any deployment update. The test-only browser server is never imported by the normal app.

The invoice Summary now includes deterministic exception cards, expected/actual values, recommendations, original-invoice links, current PO allocations, direct header/line edits, original AI values/evidence and the PDF side by side. Add a reason to apply corrections; those changes use preserved extraction and rerun controls without a new model call. A locked approved invoice explains that revision/reversal is outside the MVP. Drafts autosave after 700 ms, with immediate browser-local recovery and a server revision guard against overwriting a newer review. If a save conflicts, resolve/reload before retrying. During an action fields are disabled to prevent losing edits during a new run transition.

The sixth Demo center scenario is a real RoadLink emergency repair invoice. Download its supporting work order from Demo center, attach it in the invoice's Non-PO panel, confirm no existing PO applies, choose an emergency category, enter a justification and asset reference, and submit. Select **Simulated manager** in the top bar, inspect evidence, add a note and authorize exactly $1,200. Switch back to **Simulated analyst** for final AP approval. Required evidence and manager authorization are independent controls; changing invoice contents invalidates authorization. Final approval creates a unique expense approval entry with no PO allocation and never sends payment. These are fictional policies and simulated roles, not production RBAC. The browser-local Non-PO form becomes server-persistent when submitted.

Queue search accepts supplier, invoice number, PO or an exact USD amount. Additional controls filter lifecycle, decision, exception, UTC record-received date and amount range, with sorting and pagination. Apply filters explicitly before exporting. CSV export respects the applied filters and sanitizes spreadsheet formula-like text. Selected PDF ZIP downloads are capped at 50 MB / 50 selections; historical seed records without PDFs are omitted. Process invoice accepts up to ten files, each using its own normal upload/run; failures do not stop the other files. There is no bulk approval.

Overview includes UTC date filters, exception reasons, supplier approved/pending values and a vendor CSV export. PDF submissions count actual validated uploads, including linked/retried copies. Invoice-based measures exclude linked submission aliases and include opening synthetic approvals when in range. Pending values count canonical unpaid obligations; financial exceptions exclude terminal/technical failures. One invoice can have several exception reasons. Definitions are available in the dashboard. Approved amounts are not payments and blocked duplicate amounts are not savings.

Tests: `python -m pytest`; frontend `npm --prefix frontend run typecheck`, `run build`, `run lint`, and `run test:ui`. Browser tests run on port 8011 against a unique isolated database and a guarded provider fixture; they do not use paid services or the user's invoice database. Normal application execution always uses the configured real Gemini provider. The optional real smoke script continues to use the free-tier key and a temporary database.


A model note that only states a missing PO reference is resolved after an explicit audited PO confirmation or current manager-authorized Non-PO review. The classifier matches a complete missing-reference statement, not a substring inside a money/tax warning. Original notes stay preserved and the rule evidence records which note/action resolved the issue. Unreadable PO references, mixed financial ambiguity, tax/currency issues and all unrelated warnings remain review exceptions. There is no generic warning waiver or financial override.


Final enterprise verification: **112 backend tests and 7 browser tests passed**, along with frontend typecheck/build/lint and Python static checks. Real Gemini text, scanned and authorized Non-PO workflows were verified in isolated databases; see [enhancement verification](docs/enhancement_verification.md). Run `python scripts/gemini_sample_test.py --non-po` for the optional real-provider repair/evidence/manager/AP smoke test on a billing-disabled project. The main database was preserved.

## Batch processing and saved-run findings

Process invoice now accepts up to ten PDFs in one request, with individual results, live progress, summary counts, review links and failed-item retries. Set `INVOICE_PROCESSING_CONCURRENCY=2` (range 1–10) in `.env`; the shared limit covers batches, single uploads and retries. Run one application worker, as required by the existing in-process scheduler. Human approval and approval-time financial revalidation remain mandatory.

The saved-run audit identified an optional quantity/unit-price note holding 07 in review (fixed narrowly), 08 running before 07 was approved, and 18 passing the configured 4% / $100 policy rather than the expected original 2% / $50 limits. Historical runs and policies were preserved. See [batch architecture, audit and manual test guide](docs/batch_upload.md) for the complete comparison, API behavior, duplicate semantics and test steps.

Batch verification (2026-11-15): **126 backend tests and 9 browser tests passed**, plus production build/typecheck/lint and Python static checks. No live Gemini calls were made for this change. See [batch verification and saved-run audit](docs/batch_upload.md).

## Batch D/G investigation

Reproduced the reported scenarios before changing production code. Current PO approval locking already prevented committed overspending; the defects reproduced were stale approval eligibility after HTTP 409, generic rejection text, linked rows displayed as separate ready invoices, and a legacy null-key identity lookup gap. Rejected approvals now persist the current verdict and audit, require revalidation, and show requested/available amounts. Linked files have their own summary count; approval adds an independent business-identity safeguard. Startup verifies the actual database uniqueness constraint and safely adds a missing legacy index. No reset is needed for the inspected database.

See [actual database/extraction evidence, before-and-after results and exact manual D/G steps](docs/batch_d_g_investigation.md). The source PDFs used for repeatable checks are preserved unchanged under `data/regression_invoices`.

Final Batch D/G verification: **137 backend tests and 11 browser tests passed**, plus build/typecheck/lint and Python static checks. Main database allocations were preserved. Restart the backend and refresh the UI before manual testing; the current database already has canonical uniqueness, so no reset is required.

## Live demo deployment

The frontend is deployed at **https://freightpay-ai.vercel.app**, connected to the persistent backend at **https://freightpay-backend-production.up.railway.app**. The hosted interview demo opens directly without a login or access token; Gemini credentials remain server-side and database reset is disabled. The backend uses free Railway trial credit, which has quota and expiry limits; no paid subscription was enabled. See [deployment configuration, live verification, access and update instructions](docs/live_deployment.md).
