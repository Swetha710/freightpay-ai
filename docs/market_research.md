# Research-informed enterprise improvements

## Evidence and scope

The starting research input is the user's qualitative brief describing operational pain points encountered when evaluating SAP Concur, Coupa, Tipalti and BILL. No customer-review dataset, interview transcripts, review counts, time-saved measurement or independent survey was supplied. The pain-point themes below are therefore design hypotheses from that brief, not verified prevalence estimates or claims about all customers of a named product.

Official product material confirms that invoice automation is an established category: [SAP Concur Invoice](https://www.concur.com/products/concur-invoice) describes invoice capture and management; [Tipalti Accounts Payable](https://tipalti.com/accounts-payable-software/) includes invoice processing and PO matching; [BILL Accounts Payable](https://www.bill.com/product/accounts-payable) describes capture and approval routing. These sources establish product context; they do not prove the reported usability complaints. Coupa's product page could not be retrieved in this research session (HTTP 403), so no unsupported feature comparison is inferred. Coupa remains part of the user's qualitative research context.

Competing products may already support these workflows, depending on configuration, integrations, tier and deployment. FreightPay AI is a focused logistics case study, not evidence that these established products lack invoice correction, approvals, reporting or exception handling. No customer quotations, accuracy statistics, comparative scores or return-on-investment claims are invented here.

## Gap assessment before enhancement

Already implemented: real Gemini text/vision extraction, structured schemas, exact money arithmetic, vendor/duplicate/PO controls, candidate ranking, live workflow stages, immutable source documents, audited header correction, approval allocations and policy versions.

Partially implemented: a responsive UI whose source/field/check details were separated by tabs; raw expected/actual data without complete resolution guidance; basic invoice/vendor-ID search; aggregate dashboard counts without flexible vendor/reason/date views. Correction was persistent only after submission; unsent work was not retained.

Missing: direct line editing, review drafts, genuine Non-PO evidence and separate manager authorization, extended filters, vendor reports, multi-upload and PDF/CSV batch tools.

## Pain-point to implementation map

| Brief's operational hypothesis | Implemented response | How to demonstrate | Boundary |
|---|---|---|---|
| Too many screens/clicks to investigate one exception | Summary workspace places actual failures, current PO allocations, primary actions, editable fields/lines and sticky source PDF together | Open unauthorized detention scenario | Technical history remains in optional tabs |
| Misread identifiers, dates, totals or categories | Source/effective/original comparison, highlighted missing fields, direct edits with reason, deterministic revalidation | Correct a date or charge category | No calibrated confidence probability; human must verify source |
| Cryptic validation codes | Reusable deterministic exception cards: what happened, expected/actual, why, next action, evidence | PO-1002 shows requested $5,000 versus remaining $4,000 | Explanation templates use recorded inputs, never hidden model reasoning |
| Ambiguous PO and rigid review | Ranked candidates with reasons, explicit confirmation, clarification states | Confirm PO on scanned sample | No ambiguous auto-assignment or generic financial override |
| Emergency repair/towing has no applicable PO | Separate Non-PO request with reference, evidence and independent manager authorization tied to invoice fingerprint | RoadLink emergency repair scenario and work order | Fictional limited emergency categories; ordinary freight still needs PO |
| Work lost during an incomplete review | Local recovery copy plus server autosaved header/line drafts and review notes; optimistic revision conflicts | Edit a field/note, wait for saved state, reload | Unsubmitted Non-PO form details are browser-local until submitted |
| Difficult large-queue retrieval | Supplier/PO/number/amount search, range/status/reason/date filters, sorting and pagination | Search PO-1003 and export matching CSV | Date filters use UTC receipt/record creation dates |
| Repetitive invoice intake/export | Up to ten independent normal uploads; per-run status; selected PDF ZIP and filtered CSV | Batch one valid and one invalid file | No bulk approval; ZIP capped at 50 MB, CSV at 10,000 rows |
| Poor operational visibility | Date-range metrics, active reason counts, supplier approved/pending totals and CSV | Overview supplier report and definitions | Recorded approvals are not payments; duplicate amounts are not realized savings |
| Confusing technical failures and duplicates | Existing lifecycle-aware retry logic preserved, old failed runs retained, active collisions guarded | Retry original failed invoice | Non-durable single-instance worker remains |

## Fictional Non-PO policy

The demo accepts emergency repair, roadside maintenance or towing only, with category-consistent charges. An analyst confirms that no existing PO applies, adds at least a 20-character justification, supplies an asset/shipment/work-order reference and attaches a real supporting PDF belonging to that invoice. An explicit source PO cannot be bypassed. A separately identified simulated manager authorizes exactly the current positive USD invoice total. The authorization is bound to the effective structured invoice contents; changed values invalidate it and require resubmission. All other vendor, duplicate, currency, arithmetic and source controls remain applicable. A final analyst approval creates a unique Non-PO expense approval ledger entry, not a fictional PO allocation and not a payment.

Manager/analyst choices are explicitly simulated roles carried in a demo header. They are not production authentication, SSO or enforceable organizational segregation of duties. Supporting PDFs are stored and available for visual review, not automatically authenticated as truthful work records. Audit records retain evidence attachment, request, manager authorization/decline, correction, invalidation and final approval actions.

## Deferred capabilities and why

- Real SSO/RBAC and organizational authorization: required for production, beyond the interview deadline; a role selector is not security.
- Multi-level routing, delegation, notifications and supplier messaging: clarification actions persist internal status/notes; no email or procurement-system task is sent.
- Approved-invoice revisions, reversal and PO amendments: existing approved data is locked; a controlled ledger reversal workflow needs ERP/accounting semantics beyond this MVP.
- Full Non-PO expense taxonomy and budgets: emergency logistics categories demonstrate the required exception without broadly bypassing PO controls.
- Automated evidence authenticity, goods receipt or proof-of-delivery matching: remains two-way matching plus human evidence review.
- Durable workers, PostgreSQL production validation, object storage, antivirus scanning, retention and tenant isolation: production requirements, not claimed here.
- Warehouse-scale analytics: the paginated queue uses SQL filters and batch joins/indexes; reporting aggregates selected invoice records in process and is suitable for the synthetic MVP, not millions of records.
- Mobile apps, virtual cards, actual payments and full ERP integration: explicitly outside scope.

## Evaluation limits

Automated tests validate workflow/control behavior with test-only provider injection. Browser tests use the same production API and financial controls in an isolated test database; only document interpretation is replaced by a guarded test fixture entrypoint. Real Gemini smoke tests are separately recorded and do not establish a population accuracy or time-saving claim. Usability improvement is a design hypothesis demonstrated by task consolidation; a controlled analyst study would be needed to claim measured reduction in clicks, resolution time or errors.


A model note that only states a missing PO reference is resolved after an explicit audited PO confirmation or current manager-authorized Non-PO review. The classifier matches a complete missing-reference statement, not a substring inside a money/tax warning. Original notes stay preserved and the rule evidence records which note/action resolved the issue. Unreadable PO references, mixed financial ambiguity, tax/currency issues and all unrelated warnings remain review exceptions. There is no generic warning waiver or financial override.
