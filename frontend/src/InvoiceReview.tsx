import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, RotateCcw, Save, UploadCloud } from "lucide-react";
import { api, ApiError, label, money } from "./api";
import { Badge, ErrorBox, Panel, DownloadButton } from "./components";
import type {
  Invoice,
  CorrectionValues,
  ReviewDraft,
  ExtractedLine,
} from "./types";
const fields = [
  "vendor_name",
  "invoice_number",
  "invoice_date",
  "po_number",
  "currency",
  "subtotal",
  "tax",
  "total",
  "invoice_type",
] as const;
const categories = [
  "BASE_FREIGHT",
  "FUEL_SURCHARGE",
  "DETENTION",
  "WAREHOUSING",
  "MAINTENANCE",
  "CUSTOMS",
  "OTHER",
  "UNKNOWN",
];
function cached(key: string) {
  try {
    return JSON.parse(localStorage.getItem(key) || "null");
  } catch {
    return null;
  }
}
export default function InvoiceReview({ invoice: inv }: { invoice: Invoice }) {
  const client = useQueryClient();
  const id = inv.id;
  const storageKey = "freightpay.review." + id;
  const server = inv.draft || {
    values: {},
    note: "",
    revision: 0,
    updated_at: null,
  };
  const local = cached(storageKey) as ReviewDraft | null;
  const initial = local && local.revision === server.revision ? local : server;
  const [values, setValues] = useState<CorrectionValues>(initial.values);
  const [note, setNote] = useState(initial.note);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [approvalRejected, setApprovalRejected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [tick, setTick] = useState(0);
  const saveFailed = useRef(false);
  const revision = useRef(server.revision);
  const saved = useRef(
    JSON.stringify({ values: server.values, note: server.note }),
  );
  const pending = useRef<Promise<ReviewDraft> | null>(null);
  const [role, setRole] = useState(
    sessionStorage.getItem("freightpay_role") || "ANALYST",
  );
  useEffect(() => {
    const change = () =>
      setRole(sessionStorage.getItem("freightpay_role") || "ANALYST");
    window.addEventListener("freightpay-role", change);
    return () => window.removeEventListener("freightpay-role", change);
  }, []);
  const run = inv.runs?.[0];
  const locked =
    ["APPROVED", "REJECTED"].includes(inv.lifecycle) ||
    !!inv.runs?.some((r) => ["RUNNING", "PENDING"].includes(r.status));
  const editable = !locked && !busy && role === "ANALYST";
  const save = useCallback(async () => {
    if (pending.current) return pending.current;
    const payload = { values, note };
    const snapshot = JSON.stringify(payload);
    if (saved.current === snapshot) return null;
    setSaving(true);
    setStatus("Saving review draft...");
    const promise = api<ReviewDraft>("/invoices/" + id + "/draft", {
      method: "PUT",
      body: JSON.stringify({ ...payload, revision: revision.current }),
    });
    pending.current = promise;
    try {
      const result = await promise;
      revision.current = result.revision;
      saveFailed.current = false;
      saved.current = snapshot;
      localStorage.setItem(storageKey, JSON.stringify(result));
      setStatus("Review draft saved");
      return result;
    } catch (e) {
      saveFailed.current = true;
      setStatus(
        "Draft remains on this device. Resolve the error or reload the latest saved draft.",
      );
      throw e;
    } finally {
      pending.current = null;
      setSaving(false);
      setTick((t) => t + 1);
    }
  }, [id, values, note, storageKey]);
  useEffect(() => {
    localStorage.setItem(
      storageKey,
      JSON.stringify({ values, note, revision: revision.current }),
    );
    if (
      !editable ||
      busy ||
      saveFailed.current ||
      saved.current === JSON.stringify({ values, note })
    )
      return;
    const timer = setTimeout(() => {
      void save().catch((e) => setError(String(e)));
    }, 700);
    return () => clearTimeout(timer);
  }, [values, note, editable, busy, save, storageKey, tick]);
  async function act(path: string, body: unknown) {
    setBusy(true);
    setError("");
    try {
      if (pending.current) await pending.current;
      await save();
      await api("/invoices/" + id + "/" + path, {
        method: "POST",
        body: JSON.stringify(body),
      });
      if (path === "reprocess" || path === "correct")
        setApprovalRejected(false);
      if (path === "correct") {
        saved.current = JSON.stringify({ values: {}, note: "" });
        setValues({});
        setNote("");
        localStorage.removeItem(storageKey);
      }
      await client.invalidateQueries();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      if (path === "approve" && e instanceof ApiError && e.status === 409) {
        setApprovalRejected(true);
        await client.invalidateQueries();
      }
    } finally {
      setBusy(false);
    }
  }
  const blocked = run?.result?.checks.filter((c) => c.status === "FAIL") || [];
  const current = (field: (typeof fields)[number]) =>
    role === "ANALYST" && Object.hasOwn(values, field)
      ? values[field]
      : inv.effective_data?.[field];
  const lines =
    role === "ANALYST" && Array.isArray(values.lines)
      ? values.lines
      : inv.effective_data?.lines || [];
  const updateLine = (
    index: number,
    field: keyof ExtractedLine,
    value: string,
  ) =>
    setValues((v) => ({
      ...v,
      lines: lines.map((l, i) =>
        i === index ? { ...l, [field]: value || null } : l,
      ),
    }));
  const nonpoKey = "freightpay.nonpo." + id;
  const stored = cached(nonpoKey);
  const [expenseCategory, setExpenseCategory] = useState(
    inv.non_po?.category || stored?.category || "EMERGENCY_REPAIR",
  );
  const [justification, setJustification] = useState(
    inv.non_po?.justification || stored?.justification || "",
  );
  const [reference, setReference] = useState(
    inv.non_po?.reference || stored?.reference || "",
  );
  const [confirmed, setConfirmed] = useState(false);
  const [cap, setCap] = useState(
    inv.total_minor == null ? "" : (inv.total_minor / 100).toFixed(2),
  );
  useEffect(() => {
    localStorage.setItem(
      nonpoKey,
      JSON.stringify({ category: expenseCategory, justification, reference }),
    );
  }, [nonpoKey, expenseCategory, justification, reference]);
  async function attach(file: File) {
    setBusy(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      await api("/invoices/" + id + "/evidence", {
        method: "POST",
        body: form,
      });
      await client.invalidateQueries();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  const noteReady = note.trim().length >= 3;
  return (
    <div className="stack">
      <ErrorBox error={error} />
      <Panel
        title="Resolve this invoice"
        subtitle="Decisions remain subject to the same financial controls."
      >
        <div className="review-form">
          <Badge value={inv.decision} />
          {locked ? (
            <p>
              Approved and rejected invoices are locked. This MVP requires a
              future controlled revision or reversal workflow to change an
              approved invoice.
            </p>
          ) : (
            <>
              <label>
                Review note / correction reason
                <textarea
                  aria-label="Review note"
                  disabled={busy || locked}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Record the source you checked and why this action is appropriate."
                />
              </label>
              <div className="review-buttons">
                {inv.decision === "READY_FOR_APPROVAL" && !approvalRejected && (
                  <button
                    className="button"
                    disabled={
                      busy || saving || !noteReady || role !== "ANALYST"
                    }
                    onClick={() => act("approve", { reason: note })}
                  >
                    <CheckCircle2 size={16} />
                    Approve eligible invoice
                  </button>
                )}
                {run?.status === "FAILED" && (
                  <button
                    className="button"
                    disabled={busy || saving}
                    onClick={() => act("reprocess", {})}
                  >
                    <RotateCcw size={16} />
                    Retry failed execution
                  </button>
                )}
                {(approvalRejected ||
                  (inv.decision !== "READY_FOR_APPROVAL" &&
                    run?.decision === "READY_FOR_APPROVAL")) && (
                  <button
                    className="button secondary"
                    disabled={busy || saving || role !== "ANALYST"}
                    onClick={() => void act("reprocess", {})}
                  >
                    <RotateCcw size={16} /> Revalidate current controls
                  </button>
                )}
                <button
                  className="button secondary"
                  disabled={
                    busy ||
                    saving ||
                    !editable ||
                    !Object.keys(values).length ||
                    !noteReady
                  }
                  onClick={() => act("correct", { values, reason: note })}
                >
                  Apply corrections & revalidate
                </button>
                <button
                  className="button secondary"
                  disabled={busy || saving || !editable}
                  onClick={() => void save().catch((e) => setError(String(e)))}
                >
                  <Save size={15} />
                  Save draft
                </button>
              </div>
              <div className="review-buttons">
                <button
                  className="button secondary"
                  disabled={busy || saving || !noteReady || role !== "ANALYST"}
                  onClick={() =>
                    act("review-action", {
                      status: "AWAITING_PROCUREMENT",
                      reason: note,
                    })
                  }
                >
                  Request procurement clarification
                </button>
                <button
                  className="button secondary"
                  disabled={busy || saving || !noteReady || role !== "ANALYST"}
                  onClick={() =>
                    act("review-action", {
                      status: "AWAITING_SUPPLIER",
                      reason: note,
                    })
                  }
                >
                  Request supplier correction
                </button>
              </div>
              <div className="review-buttons">
                <button
                  className="button secondary"
                  disabled={busy || saving || !noteReady || role !== "ANALYST"}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Reject this invoice? Rejected invoices cannot be reopened in this MVP.",
                      )
                    )
                      void act("reject", { reason: note });
                  }}
                >
                  Reject invoice
                </button>
                <button
                  className="button secondary"
                  disabled={busy || saving || role !== "ANALYST"}
                  onClick={() => act("reprocess", {})}
                >
                  Revalidate existing data
                </button>
              </div>
            </>
          )}
          <small role="status">
            {status ||
              "Review changes stay on this device and are saved to the server automatically."}
          </small>
          <small>
            Clarification actions record an internal request and audit note.
            Approval never executes a payment.
          </small>
        </div>
      </Panel>
      <Panel
        title="Extracted invoice fields"
        subtitle="Edit beside the PDF. Original AI values and source evidence remain available."
      >
        {Object.keys(values).length > 0 && (
          <div className="callout">
            <p>
              Draft corrections are not yet effective. Apply corrections and
              revalidate before relying on these proposed values.
            </p>
          </div>
        )}
        {inv.effective_data ? (
          <>
            <div className="editable-fields">
              {fields.map((field) => {
                const value = current(field);
                const issue =
                  !value ||
                  blocked.some(
                    (c) =>
                      c.code === "REQUIRED_" + field.toUpperCase() ||
                      c.code === "SOURCE_" + field.toUpperCase(),
                  );
                const original = inv.original_extraction?.[field];
                return (
                  <label className={issue ? "field-attention" : ""} key={field}>
                    {label(field)}
                    {field === "invoice_type" ? (
                      <select
                        aria-label={"Edit " + label(field)}
                        value={typeof value === "string" ? value : ""}
                        disabled={!editable}
                        onChange={(e) =>
                          setValues((v) => ({ ...v, [field]: e.target.value }))
                        }
                      >
                        {["UNKNOWN", "FINAL", "PARTIAL", "CREDIT"].map((v) => (
                          <option key={v}>{v}</option>
                        ))}
                      </select>
                    ) : (
                      <input
                        aria-label={"Edit " + label(field)}
                        value={typeof value === "string" ? value : ""}
                        disabled={!editable}
                        placeholder="Missing - verify the source"
                        onChange={(e) =>
                          setValues((v) => ({
                            ...v,
                            [field]: e.target.value || null,
                          }))
                        }
                      />
                    )}
                    <small>Original AI: {String(original ?? "Missing")}</small>
                    {inv.effective_data?.evidence[field] && (
                      <small className="source-evidence">
                        Source: {inv.effective_data.evidence[field]}
                      </small>
                    )}
                    {issue && (
                      <small className="amber-text">
                        Verify this field against the PDF.
                      </small>
                    )}
                  </label>
                );
              })}
            </div>
            <div className="line-editor">
              {lines.map((line, index) => {
                const unauthorized = blocked.some(
                  (c) =>
                    c.code === "UNAUTHORIZED_CHARGE" &&
                    Array.isArray(c.actual) &&
                    c.actual.includes(line.category),
                );
                return (
                  <div
                    className={
                      "editable-line " + (unauthorized ? "field-attention" : "")
                    }
                    key={index}
                  >
                    <div className="line-title">
                      <strong>Line {index + 1}</strong>
                      <small>Source page {line.source_page}</small>
                      {unauthorized && <Badge value="NEEDS_REVIEW" />}
                    </div>
                    <label>
                      Description
                      <input
                        aria-label={"Line " + (index + 1) + " description"}
                        disabled={!editable}
                        value={line.description}
                        onChange={(e) =>
                          updateLine(index, "description", e.target.value)
                        }
                      />
                    </label>
                    <div className="line-fields">
                      <label>
                        Charge category
                        <select
                          aria-label={"Line " + (index + 1) + " category"}
                          disabled={!editable}
                          value={line.category}
                          onChange={(e) =>
                            updateLine(index, "category", e.target.value)
                          }
                        >
                          {categories.map((c) => (
                            <option key={c} value={c}>
                              {label(c)}
                            </option>
                          ))}
                        </select>
                      </label>
                      {(["quantity", "unit_price", "amount"] as const).map(
                        (f) => (
                          <label key={f}>
                            {label(f)}
                            <input
                              aria-label={
                                "Line " + (index + 1) + " " + label(f)
                              }
                              disabled={!editable}
                              value={line[f] || ""}
                              onChange={(e) =>
                                updateLine(index, f, e.target.value)
                              }
                            />
                          </label>
                        ),
                      )}
                    </div>
                    <small>
                      Original category:{" "}
                      {label(inv.original_extraction?.lines[index]?.category)} |
                      Original amount:{" "}
                      {inv.original_extraction?.lines[index]?.amount ??
                        "Missing"}{" "}
                      | Source:{" "}
                      {line.source_text || "Image evidence - visually verify"}
                    </small>
                  </div>
                );
              })}
            </div>
          </>
        ) : (
          <div className="decision-copy">
            <p>
              No structured data is available. Retry the failed extraction
              before correcting fields.
            </p>
          </div>
        )}
      </Panel>
      {!!run?.result?.candidates.length && (
        <Panel
          title="Confirm a purchase order"
          subtitle="Ranked candidates are suggestions, never automatic assignments."
        >
          {run.result.candidates.map((c) => (
            <div className="candidate" key={c.po_id}>
              <div>
                <strong>{c.po_id}</strong>
                <span>
                  {money(c.remaining_minor)} remaining | score {c.score}
                </span>
                <ul>
                  {c.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              </div>
              <button
                className="button secondary"
                disabled={!editable || busy || saving || !noteReady}
                onClick={() =>
                  act("confirm-po", { po_id: c.po_id, reason: note })
                }
              >
                Confirm PO
              </button>
            </div>
          ))}
        </Panel>
      )}
      {inv.effective_data && (!inv.effective_data.po_number || inv.non_po) && (
        <Panel
          title="Genuine Non-PO expense"
          subtitle="Fictional emergency-expense policy. Missing a PO reference alone is not sufficient."
        >
          <div className="review-form">
            <div>
              <Badge value={inv.non_po?.status || "NOT_SUBMITTED"} />
              {inv.non_po?.authorized_by && (
                <small>
                  Authorized by {inv.non_po.authorized_by} |{" "}
                  {money(inv.non_po.authorized_minor)}
                </small>
              )}
            </div>
            {role === "ANALYST" ? (
              <>
                <label>
                  Expense category
                  <select
                    disabled={!editable}
                    value={expenseCategory}
                    onChange={(e) => setExpenseCategory(e.target.value)}
                  >
                    {["EMERGENCY_REPAIR", "ROADSIDE_MAINTENANCE", "TOWING"].map(
                      (c) => (
                        <option key={c} value={c}>
                          {label(c)}
                        </option>
                      ),
                    )}
                  </select>
                </label>
                <label>
                  Business justification
                  <textarea
                    aria-label="Non-PO business justification"
                    disabled={!editable}
                    value={justification}
                    onChange={(e) => setJustification(e.target.value)}
                    placeholder="Explain the emergency expense and why no existing PO applies (20+ characters)."
                  />
                </label>
                <label>
                  Shipment / vehicle / work-order reference
                  <input
                    aria-label="Expense reference"
                    disabled={!editable}
                    value={reference}
                    onChange={(e) => setReference(e.target.value)}
                  />
                </label>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    disabled={!editable}
                    onChange={(e) => setConfirmed(e.target.checked)}
                  />
                  I reviewed the PO candidates and confirm no existing PO
                  applies.
                </label>
                <label className="evidence-upload">
                  <UploadCloud size={16} />
                  Attach supporting PDF (up to 5 MB / 3 pages)
                  <input
                    aria-label="Supporting evidence PDF"
                    type="file"
                    accept="application/pdf,.pdf"
                    disabled={!editable || busy}
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) void attach(file);
                    }}
                  />
                </label>
                <button
                  className="button"
                  disabled={
                    !editable ||
                    busy ||
                    saving ||
                    !confirmed ||
                    justification.trim().length < 20 ||
                    reference.trim().length < 3 ||
                    !inv.evidence_files?.length
                  }
                  onClick={() =>
                    act("non-po/submit", {
                      confirmed_no_po: true,
                      category: expenseCategory,
                      justification,
                      reference,
                      evidence_ids: inv.evidence_files?.map((e) => e.id),
                    })
                  }
                >
                  Submit for manager authorization
                </button>
              </>
            ) : (
              <>
                <p>
                  <strong>{label(inv.non_po?.category)}</strong>
                </p>
                <p>
                  {inv.non_po?.justification ||
                    "The analyst must submit a supported request first."}
                </p>
                <p>Reference: {inv.non_po?.reference || "Not provided"}</p>
                <label>
                  Authorized amount (USD)
                  <input
                    aria-label="Manager authorized amount"
                    value={cap}
                    onChange={(e) => setCap(e.target.value)}
                    disabled={locked}
                  />
                </label>
                <div className="review-buttons">
                  <button
                    className="button"
                    disabled={
                      locked ||
                      busy ||
                      saving ||
                      !noteReady ||
                      inv.non_po?.status !== "SUBMITTED"
                    }
                    onClick={() =>
                      act("non-po/authorize", {
                        authorized_amount: cap,
                        reason: note,
                      })
                    }
                  >
                    Authorize expense as manager
                  </button>
                  <button
                    className="button secondary"
                    disabled={
                      locked ||
                      busy ||
                      saving ||
                      !noteReady ||
                      inv.non_po?.status !== "SUBMITTED"
                    }
                    onClick={() => act("non-po/decline", { reason: note })}
                  >
                    Decline authorization
                  </button>
                </div>
              </>
            )}
            {inv.evidence_files?.map((e) => (
              <DownloadButton
                key={e.id}
                path={"/evidence/" + e.id}
                name={e.filename}
              >
                {e.filename}
              </DownloadButton>
            ))}
            <small>
              Manager authorization is independent of final AP approval. Changed
              fields invalidate it. Ordinary freight charges still require PO
              authorization. Roles are simulated for this case study.
            </small>
          </div>
        </Panel>
      )}
    </div>
  );
}
