# Implemented assumptions and production gaps

- All companies, procurement records, addresses and invoices are synthetic. This is a take-home interview project.
- One buying entity, `US-LOGISTICS`, and USD authorization. Other currencies remain visible but require review; no FX conversion.
- Tax-inclusive purchase order limits. Separately stated nonnegative tax plus subtotal must reconcile. Credit notes/unknown types and unsupported tax structures require review.
- Invoice-to-PO two-way matching. No goods receipts, proof of delivery or three-way matching.
- Documents are actual PDFs, limited to 10 MB and three pages by default. Password-protected, corrupt and excessive-page documents are rejected. Image-bearing pages use vision, even when a text layer also exists.
- Configured model availability depends on the user's Google Gemini project. The app does not fabricate results if credentials are absent. Structured outputs guarantee schema shape only. Source comparisons reduce, but cannot eliminate, factual extraction errors.
- Image evidence is model-derived; analysts should visually verify it. No calibrated confidence probability is claimed.
- The financial policies are fictional. Default tolerance requires both 2% and $50; category/quantity/price and remaining allocation limits remain independent hard controls.
- Purchase order line authorization is aggregated by charge category. With several differently priced PO lines in one category, the implementation checks the cumulative category quantity and maximum authorized unit price, not an ERP-grade individual-line correspondence. This is sufficient for provided fixtures; production needs stable PO-line references and per-line matching.
- Every payable invoice needs human approval. Readiness never consumes authorization. No payment execution, banking data or real ERP posting exists.
- Partial invoices are explicitly labeled and require PO permission. Approved allocations alone consume balance. There are no draft reservations or allocation reversal actions.
- Header fields and existing line items may be corrected with an audit reason. Original values are retained. PO amendments, vendor onboarding and generic overrides are not provided. Analysts seek supplier/procurement clarification for unsupported line/tax/warning issues. Rejected/approved records are terminal in this MVP.
- Aliases and normalized exact vendor matches are accepted; fuzzy similarity is advisory only. Unsupported vendor ambiguity can be resolved by a source-backed legal-name correction, not a fuzzy override.
- An exact re-upload of a failed original automatically creates a new run on the existing logical identity; changed-layout business matches resume it after extraction. Completed ready/review matches link to the existing invoice instead of creating another obligation. Changes in amount are potential revisions and require review; the app does not automatically supersede a payable.
- BackgroundTasks is single-process, single-instance and non-durable. No external worker or automatic crash recovery. Restart marks interrupted runs failed for explicit retry.
- SQLite writes serialize with immediate transactions. Models support a future PostgreSQL migration, but no PostgreSQL deployment/concurrency test is claimed.
- `create_all` initializes an empty schema. Incremental production schema migration is not implemented; add Alembic before changing a database with retained history.
- Basic optional shared-token access is implemented, with a fixed demo analyst identity. SSO, roles, authorization per action, tenant isolation and enterprise audit integrity are future requirements.
- Production additionally needs encryption at rest, object storage, secrets management, durable queues, retention/deletion rules, monitoring/alerts, ERP idempotency and integration reconciliation.
- Reset is disabled by default, requires an exact confirmation phrase and is only suitable for a synthetic workspace. Reset retains orphaned uploaded files for operator cleanup. It is not an unrestricted production maintenance endpoint.

Emergency Non-PO expenses use the fictional policies in docs/business_rules.md, independent simulated manager authorization and an invoice-unique expense approval ledger. Simulated role selection is not production RBAC. Draft review notes/structured corrections are server-persistent with local recovery; unsent Non-PO form context is browser-local until submitted.
