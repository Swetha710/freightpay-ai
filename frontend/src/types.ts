export interface Check {
  code: string;
  status: string;
  explanation: string;
  expected: unknown;
  actual: unknown;
  evidence: Record<string, unknown>;
  blocking: boolean;
  title?: string;
  what_went_wrong?: string;
  why_it_matters?: string;
  recommended_action?: string;
  expected_display?: string;
  actual_display?: string;
}
export interface Candidate {
  po_id: string;
  score: number;
  remaining_minor: number;
  reasons: string[];
}
export interface Result {
  checks: Check[];
  decision: string;
  vendor: { id: string; name: string; status: string } | null;
  po_id: string | null;
  remaining_minor: number | null;
  requested_minor: number | null;
  candidates: Candidate[];
  reason_codes: string[];
  next_action: string;
  authorization_type?: "PO" | "NON_PO";
}
export interface WorkflowEvent {
  id: string;
  stage: string;
  status: string;
  summary: string;
  evidence: Record<string, unknown>;
  duration_ms: number | null;
  started_at: string;
}
export interface Run {
  id: string;
  invoice_id: string;
  status: string;
  stage: string;
  decision: string | null;
  error: string | null;
  policy_version: number;
  started_at: string;
  duration_ms: number | null;
  result: Result | null;
  events?: WorkflowEvent[];
  extraction_metadata: Record<string, unknown> | null;
}
export interface ExtractedLine {
  description: string;
  category: string;
  quantity: string | null;
  unit_price: string | null;
  amount: string | null;
  source_page: number;
  source_text: string | null;
}
export interface Extraction {
  vendor_name: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  po_number: string | null;
  currency: string | null;
  subtotal: string | null;
  tax: string | null;
  total: string | null;
  invoice_type: string;
  lines: ExtractedLine[];
  evidence: Record<string, string>;
  warnings: string[];
}
export interface Audit {
  id: string;
  actor: string;
  action: string;
  previous: Record<string, unknown>;
  value: Record<string, unknown>;
  reason: string;
  created_at: string;
  run_id: string | null;
}
export interface Invoice {
  id: string;
  document_id: string | null;
  vendor_id: string | null;
  vendor_name?: string;
  number: string | null;
  date: string | null;
  po_id: string | null;
  currency: string | null;
  total_minor: number | null;
  decision: string | null;
  lifecycle: string;
  created_at: string;
  original_invoice_id: string | null;
  latest_run?: Run | null;
  runs?: Run[];
  effective_data: Extraction | null;
  original_extraction: Extraction | null;
  audit?: Audit[];
  draft?: ReviewDraft | null;
  non_po?: NonPOReview | null;
  evidence_files?: EvidenceFile[];
  expense_approval?: { amount_minor: number } | null;
  document?: { filename: string; sha256: string; pages: number } | null;
}
export interface PO {
  id: string;
  vendor_id: string;
  vendor_name: string;
  currency: string;
  authorized_minor: number;
  remaining_minor: number;
  allocated_minor: number;
  status: string;
  partial: boolean;
  lines?: {
    id: string;
    description: string;
    category: string;
    amount_minor: number;
    quantity: string | null;
    unit_price: string | null;
  }[];
  allocations?: {
    id: string;
    invoice_id: string;
    amount_minor: number;
    created_at: string;
  }[];
  invoices?: Invoice[];
}
export interface Policy {
  version: number;
  percentage: string;
  absolute_minor: number;
  arithmetic_minor: number;
  created_at: string;
}
export interface Health {
  status: string;
  ai_configured: boolean;
  model: string;
  protected: boolean;
  demo_reset_enabled: boolean;
}
export interface Summary {
  submissions: number;
  unique_invoices: number;
  decisions: Record<string, number>;
  approved: number;
  approved_minor: number;
  duplicate_submission_minor: number;
  average_duration_ms: number;
  exception_rate: string;
  failed_runs: number;
  policy_version: number;
  exception_breakdown?: { reason: string; count: number }[];
  vendors?: VendorSummary[];
  metric_definitions?: Record<string, string>;
}
export interface Page<T> {
  items: T[];
  total: number;
}
export interface Sample {
  id: string;
  name: string;
  description: string;
  expected: string;
}
export interface Submission {
  invoice_id: string;
  run_id: string;
  document_id?: string;
  disposition?: string;
}

export type CorrectionValues = Record<string, string | null | ExtractedLine[]>;
export interface ReviewDraft {
  values: CorrectionValues;
  note: string;
  revision: number;
  updated_at: string | null;
}
export interface EvidenceFile {
  id: string;
  filename: string;
  sha256: string;
  size: number;
  created_at: string;
}
export interface NonPOReview {
  status: string;
  category: string;
  justification: string;
  reference: string;
  evidence_ids: string[];
  requested_by: string;
  authorized_by: string | null;
  authorized_minor: number | null;
  manager_note: string | null;
}
export interface VendorSummary {
  vendor_id: string | null;
  vendor_name: string;
  total_invoices: number;
  approved_minor: number;
  pending_minor: number;
  exceptions: number;
  duplicates: number;
}
