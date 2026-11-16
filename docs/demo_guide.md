# Demo rehearsal

## Prepare

1. Follow README setup and configure `GEMINI_API_KEY` in root `.env`. Start the backend from the repository root. Check `/api/health` for `ai_configured: true`; this confirms key presence, not successful API authorization.
2. Start the Vite UI at localhost:5173, or build React and restart FastAPI for port 8000.
3. For a fresh rehearsal only, set `DEMO_RESET_ENABLED=true`, restart and use Demo center -> Reset demo -> type `RESET SYNTHETIC DATA`. This deletes synthetic database history, restores opening allocations and retains old files on disk. Leave reset disabled for a hosted/shared demo.
4. Optionally run `scripts/real_ai_smoke.py` on a separate fresh demo workspace. It processes all six PDFs and writes actual responses. Reset again before presenting, because smoke submissions correctly affect duplicate detection.

## Presentation order

| Order | Sample | What to demonstrate |
|---|---|---|
| 1 | A clean match | Process PDF -> live events -> ready -> original PDF and extracted lines -> add note -> approve -> PO-1001 allocation $5,000 and balance $0 |
| 2 | The missing reference | Genuine image-only PDF -> vision path -> null PO -> two plausible candidates -> review note -> confirm PO-2001 -> new ready run and audit |
| 3 | Same invoice, new layout | New document format/hash -> business identity matches seeded INV-2026-ARCHIVE-014 -> blocked -> link to approved original |
| 4 | A balance that matters | Partial $5,000 request vs PO-1002 authorized $10,000, prior $6,000, remaining $4,000 -> PO_BALANCE_EXCEEDED |
| 5 | A small charge, a real exception | $30 unauthorized detention -> amount tolerance passes (0.6%, $30) while charge authorization and hard $5,000 cap fail |

All expected outcomes assume the untouched opening state. Repeating a PDF correctly yields duplicate exceptions; do not describe that as extraction failure. The seeded duplicate differs from the happy path, so order 1 does not interfere with order 3. Missing-PO candidates both authorize $3,000 of base freight/fuel; confirmation is a human choice, not a hidden heuristic assignment.

## Analyst correction

On an invoice, inspect source and Validation checks. Enter a reason in Analyst review, choose a header field, set a supported value, and Save & reprocess. Each correction retains prior effective values, corrected values, actor, reason, run and timestamp. Original extraction remains intact under Extracted fields. Confirm PO is the same audited correction workflow. Candidate confirmation requires the note first. Independent business controls run again; a correction never grants a financial override.

## Failure recovery

Missing key: a run becomes FAILED, has no financial decision, displays a configuration message and shows dependent stages skipped. Configure `.env`, restart the server and click Retry execution. A retry uses the same invoice ID and creates a new run. Successful extraction reprocessing reuses the preserved original response; failed extraction invokes the provider again. Timeout/schema failures retry at most three times. Revoked credentials or unavailable model errors remain technical failures. Process restarts mark unfinished attempts FAILED. Do not clear history to hide a failed run.

If approval returns a conflict after another invoice consumes balance or a policy changes, reprocess and inspect the new checks. Repeated approval of the same already-approved invoice returns an idempotent response without another allocation.

## Five-minute pitch

- **0:00?0:40:** Thousands of freight invoices contain inconsistent unstructured data; AP needs fast decisions without losing control.
- **0:40?1:40:** Upload happy path, inspect source evidence and actual stage events, approve and show PO allocation.
- **1:40?2:35:** Scan/missing PO shows why document interpretation and financial authorization are separate; confirm a candidate with an audit note.
- **2:35?3:35:** Duplicate identity survives layout changes; remaining PO balance prevents over-invoicing.
- **3:35?4:20:** Small unauthorized detention demonstrates that passing total tolerance is insufficient.
- **4:20?5:00:** Show persisted history/policy versions, explain Decimal, transaction safety and the boundary between an interview MVP and production queues/SSO/ERP.

Use rule inputs, calculations and outcomes as the explanation. Do not call the UI evidence private model reasoning, calibrated confidence, realized savings or automatic payment approval.


## Enhanced exception-first interview flow

1. Open Overview. Show active decisions, exception reason breakdown and supplier exposure. Explain UTC received-date filtering and that approved value is not paid value. Export vendor CSV.
2. Process unauthorized detention (scenario 5). Open the invoice and stay on Summary: view the original PDF next to the specific unauthorized charge, tolerance result, exact expected/actual values, next action and current PO allocations. Record procurement clarification with a reason; no generic override exists and no external message is sent.
3. On an eligible unapproved invoice, edit a source-supported field or line and enter a correction reason. Wait for **Review draft saved**, reload, and show the draft remains. Apply corrections and revalidate; original AI output and previous runs remain. The provider metadata indicates reused extraction, so no extra AI call is needed.
4. Process the scanned missing-PO invoice. Confirm a ranked candidate with a note; a genuinely missing reference is handled differently from a Non-PO expense.
5. Process **An emergency beyond the PO** (scenario 6). Download **repair-work-order.pdf** from Demo center. In Summary's Non-PO panel choose Emergency repair, justify the emergency/no applicable PO, enter **VEH-908 / WO-2026-77**, confirm the PO review and attach the work order. Submit as simulated analyst. The invoice remains Needs review until the separate manager action.
6. Select **Simulated manager** in the top bar. Inspect the attached evidence, enter a manager review note and authorize exactly **1200.00 USD**. Revalidation should become ready if all other controls pass. Switch back to **Simulated analyst**, record an AP note and approve. Show the expense approval record and manager/analyst audit entries. No PO is invented, no PO balance is consumed and no payment is sent.
7. Before final approval, optionally demonstrate changing an authorized invoice field: authorization becomes stale and the invoice returns to review until resubmitted and reauthorized. Never edit an approved invoice; its UI/API explain the controlled revision limitation.
8. In the queue, search **PO-1003** or a supplier; filter by exception and amount range, sort, export the filtered CSV and select PDFs for ZIP. Upload a valid PDF and an invalid file together to show independent failure/progress.

This flow uses six actual synthetic PDFs plus a real supporting work-order PDF. Expected initial decision on the new emergency invoice is Needs review; manager authorization is never pre-seeded or automatically granted. Do not reset the user's existing history merely to demonstrate the new controls. For a pristine rehearsal use a separate synthetic database or the existing explicitly confirmed reset mechanism.

The browser automation suite tests these flows with a provider fixture exclusively in a guarded test ASGI entrypoint on port 8011. It exercises the actual API, database and financial controls. It is separate from real Gemini smoke verification; do not present browser fixture extraction as a real model evaluation.

Real-provider rehearsal can also be run with `python scripts/gemini_sample_test.py --non-po`; it uses a temporary database and records actual results in storage/non_po_gemini_results.json. It does not alter the main workspace or send a payment.
