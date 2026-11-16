# Interview preparation grounded in this code

**Why this problem?** Freight invoices combine unstructured documents and precise, auditable authorization. The demo makes the boundary between AI interpretation and deterministic controls concrete.

**Why React/FastAPI/SQLite?** React supplies a responsive analyst workflow, FastAPI supplies typed HTTP boundaries/OpenAPI and Python document/AI tooling, and SQLite provides persistent transactional state with simple setup. SQLAlchemy reduces a future PostgreSQL migration's model rewrite. It does not eliminate migration/driver/concurrency work.

**Why explicit orchestration rather than agents/RAG?** Every invoice follows predictable stages. Direct calls in `workflow.py` make failures, checks and policy versions observable. There is no external retrieval corpus or open-ended autonomous task.

**OCR versus vision?** PyMuPDF reads the existing text layer. Pages lacking usable text or containing images are rendered for a vision-capable model. This avoids a separate OCR service, but adds API cost and visual factual uncertainty. A production evaluation could compare OCR-plus-layout models with vision on labeled data.

**Structured outputs?** Pydantic `Extraction`, `Line` and `SourceEvidence` define the response shape. Google Gemini parsing enforces structure. It does not prove the vendor, total or PO is correct. Missing values remain null, identifiers/currency are preserved and money arrives as decimal strings.

**Hallucination prevention?** Explicit extraction-only instructions, nulls for absent facts, schema validation, text token/identifier evidence checks, deterministic reconciliation and human review reduce exposure. No calibrated accuracy is claimed without a labeled evaluation. Image evidence should be visually verified.

**Prompt injection?** Invoice content is untrusted data in a user message; the system instruction prohibits following document instructions or taking financial actions. No tools or approval API are available to the model. Even an incorrect extracted field must pass independent business controls. This is defense in depth, not a guarantee of perfect model interpretation.

**Why Decimal/integer cents?** Binary floats cannot exactly represent common decimal amounts. `minor` rejects sub-cent money; rules calculate using Decimal; SQL columns store integer minor units. Frontend number formatting is display-only. Arithmetic tolerance is explicit and versioned.

**What does tolerance mean?** Final variance must satisfy both percentage and absolute limits. PO allocation and category/quantity authorization are independent hard limits. A $30 variance on a $5,000 PO passes amount tolerance but cannot silently extend authorization.

**Why not compare a partial invoice to the full PO?** Remaining authorization equals original authorization minus active approved allocations. A smaller partial invoice is valid if permitted and within remaining cumulative authorization. Final-total variance is skipped for partials.

**Duplicate identity?** SHA-256 detects identical bytes. Entity, exact matched vendor ID and case/whitespace-normalized invoice number detect business duplicates across layouts. Punctuation and leading zeroes are retained. Amount differences are revisions requiring review. Duplicate records link to originals and do not acquire canonical keys.

**Idempotency?** Approval checks APPROVED first and allocations have a unique invoice ID. Repeating approval cannot consume PO funds twice. Retry creates a new run under the same invoice ID. A unique canonical business key prevents distinct payable identities for the same business invoice. There is no general HTTP idempotency-key service in this MVP.

**Concurrent allocation?** SQLite BEGIN IMMEDIATE acquires the writer transaction before rereading the PO balance; approval/allocation/audit commit together. Tests submit two eligible partial approvals concurrently against insufficient combined balance and assert only one succeeds. PostgreSQL needs PO row locks or conditional atomic updates and a consistent locking strategy. The code requests a PO row lock but full production migration is unverified.

**Human oversight?** Header corrections record prior/new values, reason, fixed demo actor, timestamp and run. Original extraction remains separate. Confirming a missing PO revalidates it; no override bypasses duplicate/vendor/balance checks. Rejection and awaiting clarification are audited. Approvals/rejections are terminal in this MVP.

**Frontend state?** TanStack Query caches server state; route IDs drive detail queries and live polling. Terminal runs stop polling. Successful analyst actions invalidate relevant queries. Form values are local React state. There is no duplicate financial logic in the UI.

**Retry behavior?** Provider transient/schema failures get at most three attempts with exponential backoff. Credentials and other nontransient errors do not incur broad automatic retries. Extraction failures yield FAILED with null business decision. A successful extraction is preserved for correction reprocessing, reducing unnecessary model calls.

**Error handling?** Actual stage events expose safe summaries and exception class, not keys or stack traces. Dependent stages become skipped. Startup marks unfinished jobs failed. An in-process worker cannot guarantee job delivery; a durable queue is the next reliability step.

**AI evaluation?** Automated tests inject a fake only at the provider boundary, exercising production parsing contracts and deterministic rules. They do not validate real extraction accuracy. The optional real smoke script calls the live pipeline and saves actual responses. A production benchmark needs independently labeled field/evidence data, scan/layout strata, financial critical-field error rates and latency/cost observations.

**Business metrics?** Dashboard counts submissions separately from canonical invoices, decisions separately from execution status, and approval value from persisted approved records. Opening seeded approvals are labeled. Duplicate submission amounts are exposure associated with prevented submissions, not verified realized savings. Exception rate covers submitted records with review/blocked decisions; failed execution counts are separate.

**Security?** Byte/page/size validation, safe random storage names, protected APIs via optional shared token, exact CORS, environment secrets and untrusted-document instructions are implemented. It is not enterprise security. Add SSO, roles, tenant enforcement, encryption, retention and access auditing before production.

**Scaling?** One instance and local persistent disk are deliberate MVP limits. Move to PostgreSQL, object storage, durable jobs, separate workers, idempotent delivery, monitoring and bounded model concurrency. Keep financial authorization transactional.

**ERP integration?** Add vendor/PO synchronization, approval posting with stable idempotency keys, receipt import and reconciliation. Do not grant the extraction model ERP mutation permissions. Handle external-system failures through an outbox/reconciliation process rather than claiming local approval means external posting succeeded.

**Two-way versus three-way?** This code checks invoice against PO authorization only. Three-way matching also verifies receipt of goods/services, such as freight proof of delivery, with its own matching and exception controls.

**What is intentionally limited?** No real SSO/RBAC for simulated manager roles, no PO amendment UI, no reversal, category-aggregated line authorization, no durable worker, no incremental migrations, shared demo identity, SQLite single instance and no claimed public deployment. Study `docs/verification.md` before reporting tests or real-model performance.


**How are new exceptions explained?** `services/explanations.py` derives what/expected/actual/why/next action from persisted rule results. Historical responses are enriched without rewriting original rule inputs. No LLM decides or explains away a failed control.

**How does Non-PO differ from a missing PO?** A missing reference prompts ranked matching. A genuine supported emergency expense requires an analyst's no-applicable-PO finding, reference, evidence and independent manager authorization for the exact current contents/amount. It does not invent procurement records. Ordinary freight categories cannot pass the emergency policy.

**How is progress retained?** Header/line drafts and notes are autosaved with optimistic revision checks and immediate local recovery. Drafts do not mutate effective financial fields. Applying corrections persists originals and audit reasons, invalidates stale manager authority, and reruns existing controls without calling Gemini again. Action-time field locking prevents losing edits during a run transition.

**Why separate expense approval from PO allocations?** A Non-PO expense has an explicit manager authorization rather than a PO balance. Its unique approval ledger prevents double consumption; duplicate detection considers both PO allocations and expense approvals. All other vendor/identity/currency/arithmetic controls still apply.
