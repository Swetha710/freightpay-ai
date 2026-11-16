# Enterprise enhancement plan

## Gap assessment
Implemented: Gemini text/vision extraction, Decimal and PO/category controls, vendor matching, lifecycle-aware duplicate handling, live stages, immutable original extraction, audited header corrections and PO confirmation, allocations, responsive navigation and core pages.
Partial: invoice workspace has PDF and actions but fields are hidden in tabs; checks have expected/actual/evidence only in raw details; queue supports invoice/vendor-ID and decision only; dashboard metrics lack reason/vendor/date reports; reprocessing works without another AI call but unfinished review forms are not persisted.
Missing: persistent drafts, genuine Non-PO evidence + separate manager authorization, richer queue filters/sort/export, vendor analytics and multi-upload/ZIP tools.

## Incremental implementation
1. Add deterministic explanations and control evidence; persist review drafts and Non-PO authorization in additive tables. Preserve all existing PO rules. Test Non-PO and correction safety before UI work.
2. Improve invoice workspace: source PDF alongside editable fields, exception resolution cards, original/corrected values, draft resume, context actions and clearly simulated analyst/manager roles. No generic override.
3. Add shared server-side search/filter/sort queries, date/reason/vendor reports, CSV export; add independent multi-upload and selected PDF ZIP where practical.
4. Verify existing controls and new flows with isolated tests, frontend typecheck/build/lint and browser smoke. No paid services or fabricated extraction.
5. Document feature/pain-point mapping, fictional Non-PO policy, honest research limits, demo and deployment caveats.

## Financial invariants
Never pay automatically or approve duplicates/suspended suppliers. PO invoices retain current transactional allocation controls. Non-PO invoices require evidence, justification, asset/shipment/work-order reference, analyst submission, a separate demo-manager authorization tied to the exact invoice contents and an authorized amount cap. Changed contents invalidate prior authorization. Non-PO approval consumes that recorded authorization once and never invents a PO. Approved invoices remain immutable.

All planned enhancement phases completed. See docs/enhancement_verification.md for actual validation, file inventory and remaining production limitations.
