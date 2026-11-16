# FreightPay AI implementation plan

1. Foundation: initialize FastAPI/SQLAlchemy and React/TypeScript, seed procurement, generate real demo PDFs.
2. Core: PDF ingestion, real OpenAI structured extraction with vision fallback, deterministic controls, persisted stage events.
3. Review: corrections, retries, duplicate links, atomic approvals and PO allocations.
4. Product: dashboard, processing, invoice detail, queue, purchase orders, workflow history, policies, demo center.
5. Verification: unit and isolated integration tests, typecheck, lint, build, API smoke checks.
6. Handoff: Docker, setup, architecture, rules, interview and demo documentation.

No payment execution. Exact decimal arithmetic. Missing API credentials remain an explicit configuration error.
