# Fictional financial policies

These are synthetic customer-specific policies, not universal accounting advice. One buying entity (`US-LOGISTICS`), USD, two-way invoice-to-PO matching, tax-inclusive PO authorization. Subtotal plus separately stated nonnegative tax reconciles to total; unsupported structures require review. All financial arithmetic uses Decimal/integer cents.

| Control / condition | Outcome on failure |
|---|---|
| Missing vendor, invoice number/date, currency or total | Review |
| Invalid date, nonpositive total or non-cent money | Review |
| Line sum / quantity * unit price / subtotal + tax mismatch beyond arithmetic tolerance | Review |
| Unsupported currency, credit note, unknown invoice type or extraction warning | Review |
| Unknown, ambiguous or fuzzy-only vendor match | Review |
| Suspended / inactive matched supplier | Blocked |
| Exact document duplicate of an existing obligation | Blocked |
| Same business identity, approved obligation, same amount | Blocked |
| Same business identity after technical failure | Resume original identity after extraction |
| Same business identity, ready/review, same amount | Link to original identity and result |
| Same business identity while processing | Stop incoming financial execution |
| Same identity with different amount / rejected or failed original | Review, linked revision / retry |
| Exact PDF match to failed technical attempt | Resume existing invoice with a new run; retain failed history |
| Exact PDF match while processing | HTTP 409; return existing invoice/run IDs |
| Exact PDF match to ready/review invoice | Link to existing result; no new payable obligation |
| Exact PDF match to approved/allocated invoice | Block the duplicate submission |
| Exact PDF match to rejected attempt | Review; rejection is not bypassed |
| Missing or nonexistent PO | Review, show ranked candidates when possible |
| PO closed/cancelled, wrong vendor/entity/currency | Review |
| Missing PO candidate confirmation | Review; no automatic assignment |
| Final amount variance exceeds either configured limit | Review |
| Requested allocation exceeds current remaining balance | Review regardless of tolerance |
| Partial invoicing disallowed | Review |
| Unauthorized charge category or cumulative category budget exceeded | Review |
| Cumulative quantity / unit price exceeds authorization | Review |
| Source identifier/total cannot be found in text | Review |
| All applicable controls pass | Ready for human approval |
| Technical extraction/worker failure | FAILED execution, null business decision |

Blocking controls take precedence over review controls. A run can complete successfully with a blocked business outcome.

## Defaults and formula

Version 1: percentage tolerance 2%, absolute tolerance 5,000 cents ($50), arithmetic tolerance 1 cent. Policies are append-only versions; each run stores the version used. Current policy is rechecked at approval and recorded in its audit.

```
remaining = authorized - sum(active approved allocations)
variance = requested - remaining
allowed_variance = min(remaining * percentage / 100, absolute_cents)
final_tolerance_pass = remaining > 0 and abs(variance) <= allowed_variance
allocation_pass = 0 < requested <= remaining
```

The percentage and absolute conditions must both pass, including negative variance. Zero balance safely fails. Partial invoices skip final-total variance; they require permission, sufficient remaining balance, authorized cumulative category charges and applicable quantities/prices. Category budgets are hard authorization limits, independent of total tolerance. Therefore a positive variance may pass amount tolerance yet still require review for hard authorization.

Candidate ranking filters open POs by exact vendor, entity and currency; score adds 100 for sufficient balance and 10 for each overlapping charge category. Ties sort by distance to remaining balance then PO number. Reasons are exposed. An analyst must confirm; two equally plausible candidates never auto-match.

Vendor matching strips non-alphanumeric characters/case from legal names/known aliases. Multiple exact normalized matches are ambiguous. Fuzzy scores only suggest master records. Invoice numbers normalize case and surrounding whitespace only, preserving punctuation and leading zeroes. Business keys include buying entity and vendor. Reprocessing excludes itself and duplicate children of the canonical invoice. Submission records preserve the previous status, amount, original invoice ID and timestamps as evidence.

Approval requires the latest run to be completed and ready, a canonical business identity, current passing financial controls and an unchanged eligible lifecycle. It is idempotent by lifecycle and unique invoice allocation. No generic override can bypass duplicate, vendor or balance controls. Corrections are header-only, reasoned, audited and revalidated. Rejection and awaiting-supplier/procurement actions do not allocate funds. There is no payment execution or allocation reversal.

Failed execution alone never confirms a financial duplicate. Active allocations always take precedence over a misleading FAILED lifecycle. Changed-amount revisions retain their own document/amount and review outcome. Reprocessing excludes current logical identity, including linked submissions.


## Fictional emergency Non-PO policy

A missing reference does not automatically mean Non-PO. Supported categories are emergency repair, roadside maintenance and towing; allowed charge categories are MAINTENANCE for repair/maintenance and MAINTENANCE or OTHER for towing. Ordinary freight/fuel and unknown charges do not pass this path. An explicit PO reference must be resolved, not bypassed.

An analyst confirms no existing PO applies, supplies a 20+ character justification and 3+ character asset/shipment/work-order reference, and attaches at least one supporting PDF belonging to that invoice. A separate simulated manager must authorize exactly the current positive invoice total. This is independent of final AP approval. Authorization stores an SHA-256 fingerprint of all effective structured fields/lines; any applied correction makes it stale and requires resubmission. Other vendor, duplicate, currency, arithmetic, source and final-invoice controls still apply. Supporting evidence is human-reviewed, not automatically authenticated.

Non-PO approval inserts an invoice-unique expense approval ledger entry in the same transaction as lifecycle/audit changes. It never creates a PO or a PO allocation. Both allocation types are considered by duplicate detection, so even a misleading FAILED lifecycle cannot bypass an existing approved obligation. Idempotent repeated approval remains protected. The role header is only an explicit demo simulation, not production access control.


A model note that only states a missing PO reference is resolved after an explicit audited PO confirmation or current manager-authorized Non-PO review. The classifier matches a complete missing-reference statement, not a substring inside a money/tax warning. Original notes stay preserved and the rule evidence records which note/action resolved the issue. Unreadable PO references, mixed financial ambiguity, tax/currency issues and all unrelated warnings remain review exceptions. There is no generic warning waiver or financial override.
