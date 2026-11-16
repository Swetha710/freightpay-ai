# Architecture

## Data flow

```mermaid
flowchart LR
  PDF[Real PDF] --> Ingest[PDF validation + SHA-256 + immutable storage]
  Ingest --> Run[Persist run, return ID]
  Run --> Worker[FastAPI BackgroundTasks]
  Worker --> Text[PyMuPDF text / page images]
  Text --> AI[Google Gemini structured extraction]
  AI --> Rules[Decimal financial controls]
  Rules --> Decision[Ready / Review / Blocked]
  Decision --> Analyst[Human review + corrections]
  Analyst --> Approval[Atomic approval + allocation]
  Approval --> PO[Remaining PO balance]
  Worker --> Events[Persistent stage events]
  Events --> UI[React polling]
```

`app/main.py` validates HTTP requests and orchestrates analyst transactions. `schemas.py` is the model boundary. `services/document_extraction.py` validates actual PDF bytes, page count and page-level text/image extraction. Image-bearing pages use vision to avoid ignoring embedded information. Rendering is bounded by maximum image dimension. `ai_extraction.py` handles only document understanding through a provider protocol. `controls.py` contains pure financial functions. `decision_engine.py` resolves master records and composes rule results. `workflow.py` drives and persists actual stage transitions. `models.py` and `database.py` own persistence. The UI uses typed services, reusable components and page modules.

## Relationships

A document has an immutable random storage name and content hash. A submission has an invoice record; its canonical key is unique only for a logical invoice obligation. Duplicate/revision submission records have a null canonical key and a link to their original. Invoice lines hold current effective line data. Original extraction and correction overlays are separate JSON fields. An invoice has many workflow attempts and audits. Each run pins an immutable policy version and records its own result. POs belong to vendors/entities, have authorization lines, and have allocations. Allocation invoice ID is unique. Money columns contain integer minor units, never floating point. Quantities and unit prices use decimal strings. Foreign keys are enabled in SQLite.

## Explicit execution

This is a predictable pipeline, so direct Python calls are easier to test and explain than an agent framework. There is no retrieval problem requiring RAG. AI cannot call financial functions or approve an invoice. Document content is untrusted user data; a separate system instruction requests supported facts only. Structured responses constrain shape, not truth. Critical text identifiers and totals are compared to source text; image evidence is explicitly labeled as visual/model-derived. No chain-of-thought is requested or exposed.

FastAPI schedules a synchronous worker after returning the response. Stage RUNNING events are committed before corresponding work; result events persist actual checks, durations and timestamps. Frontend polling stops at a terminal status. Financial controls can finish faster than a polling interval; persisted history still shows all stages. AI calls are bounded to three attempts; only transient/schema problems are retried with backoff. Technical failures set FAILED and no business outcome. Startup marks interrupted active runs failed so an analyst can retry. A retry creates a new execution on the same invoice. Reprocessing a successful extraction retains the original provider result and reapplies recorded corrections.

## Transactions and approvals

Uploads do not reserve balance. Approval runs within a SQLite `BEGIN IMMEDIATE` transaction, rechecks current controls and commits lifecycle, unique allocation and audit together. Competing writers serialize before reading current availability. Canonical identity claims during duplicate checks also serialize. Duplicate attempts cannot acquire a second canonical obligation. Readiness may become stale when another invoice consumes balance; approval then returns a conflict and requires a new validation run. PostgreSQL code already requests a PO row lock on approval, but full migration still requires a driver, migrations and concurrency validation. In production lock the canonical payable identity and PO rows or use conditional atomic balance updates, consistent lock ordering and unique constraints.

## Runtime and scaling limits

The in-process background worker is intentionally single-instance and non-durable. A process crash can lose scheduled work; startup exposes interruptions rather than silently resuming. There is no durable retry queue or distributed scheduler. SQLite is appropriate for a local synthetic demo. Production requires a durable queue, independent workers, PostgreSQL, object storage, idempotency keys, SSO/RBAC, tenant boundaries, operational monitoring and migrations. Database model types mostly map directly to PostgreSQL; driver/configuration alone is not a completed migration. Deployment is one service with a built React SPA and carefully excluded API fallback routes.
