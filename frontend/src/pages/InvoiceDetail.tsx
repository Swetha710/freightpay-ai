import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api, pdf, money, date, label } from "../api";
import type { Invoice, PO } from "../types";
import {
  Badge,
  Heading,
  Panel,
  ErrorBox,
  Loading,
  Empty,
  DownloadButton,
  Checks,
  Timeline,
} from "../components";
import InvoiceReview from "../InvoiceReview";
import ExceptionExplanation from "../ExceptionExplanation";
function PdfViewer({ invoiceId }: { invoiceId: string }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let created = "";
    pdf("/invoices/" + invoiceId + "/document")
      .then((blob) => {
        created = URL.createObjectURL(blob);
        if (active) setUrl(created);
        else URL.revokeObjectURL(created);
      })
      .catch((e) => {
        if (active) setError(String(e));
      });
    return () => {
      active = false;
      if (created) URL.revokeObjectURL(created);
    };
  }, [invoiceId]);
  return (
    <>
      <ErrorBox error={error} />
      {url ? (
        <iframe className="pdf-viewer" title="Original invoice PDF" src={url} />
      ) : (
        !error && <Loading />
      )}
    </>
  );
}
export default function InvoiceDetail() {
  const { id = "" } = useParams();
  const [tab, setTab] = useState("Summary");
  const query = useQuery({
    queryKey: ["invoice", id],
    queryFn: () => api<Invoice>("/invoices/" + id),
    refetchInterval: (q) =>
      q.state.data?.runs?.some((r) => ["PENDING", "RUNNING"].includes(r.status))
        ? 750
        : false,
  });
  const inv = query.data;
  const po = useQuery({
    queryKey: ["po", inv?.po_id],
    queryFn: () => api<PO>("/purchase-orders/" + inv?.po_id),
    enabled: !!inv?.po_id,
  });
  if (!inv)
    return (
      <>
        <ErrorBox error={query.error} />
        <Loading />
      </>
    );
  const run = inv.runs?.[0];
  const result = run?.result;
  const failures = result?.checks.filter((c) => c.status === "FAIL") || [];
  return (
    <>
      <Link className="back-link" to="/invoices">
        Back to invoice queue
      </Link>
      <Heading
        eyebrow="EXCEPTION RESOLUTION WORKSPACE"
        title={inv.number || "Invoice processing"}
        description={`${inv.effective_data?.vendor_name || inv.vendor_id || "Supplier pending"} | ${inv.document?.filename || "Historical seed record"}`}
        action={<Badge value={inv.decision} />}
      />
      <div className="invoice-facts">
        <div>
          <small>INVOICE TOTAL</small>
          <strong>{money(inv.total_minor, inv.currency || "USD")}</strong>
        </div>
        <div>
          <small>AUTHORIZATION</small>
          <strong>
            {inv.non_po ? (
              "Non-PO expense"
            ) : inv.po_id ? (
              <Link to={"/purchase-orders/" + inv.po_id}>{inv.po_id}</Link>
            ) : (
              "PO needs confirmation"
            )}
          </strong>
        </div>
        <div>
          <small>LIFECYCLE</small>
          <Badge value={inv.lifecycle} />
        </div>
        <div>
          <small>EXECUTION</small>
          <Badge value={run?.status || "SEEDED"} />
        </div>
      </div>
      <div className="tabs" role="tablist">
        {[
          "Summary",
          "Extracted fields",
          "Validation checks",
          "Workflow execution",
          "Audit history",
        ].map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            className={tab === t ? "active" : ""}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </div>
      <ErrorBox error={query.error} />
      {tab === "Summary" && (
        <div className="invoice-workspace">
          <div className="stack">
            <Panel
              title={
                failures.length
                  ? `${failures.length} controls need attention`
                  : "Decision & next action"
              }
              subtitle={
                result?.next_action || run?.error || "Historical invoice record"
              }
            >
              <div className="exception-list">
                {failures.length ? (
                  failures.map((check, index) => (
                    <ExceptionExplanation
                      key={check.code + index}
                      check={check}
                    />
                  ))
                ) : (
                  <div className="decision-copy">
                    <Badge value={inv.decision} />
                    <p>
                      {run?.error ||
                        "Inspect the source and applicable controls before recording an approval."}
                    </p>
                  </div>
                )}
                {inv.original_invoice_id && (
                  <Link
                    className="text-link"
                    to={"/invoices/" + inv.original_invoice_id}
                  >
                    Open linked original invoice
                  </Link>
                )}
              </div>
            </Panel>
            {po.data && (
              <Panel
                title="Current PO position"
                subtitle="Current approved allocations; the rule results retain the values used at execution."
              >
                <div className="amount-comparison">
                  <div>
                    <span>Authorized</span>
                    <strong>{money(po.data.authorized_minor)}</strong>
                  </div>
                  <div>
                    <span>Remaining</span>
                    <strong>{money(po.data.remaining_minor)}</strong>
                  </div>
                  <div>
                    <span>Requested</span>
                    <strong>{money(inv.total_minor)}</strong>
                  </div>
                </div>
                {po.data.allocations?.map((a) => (
                  <div className="allocation" key={a.id}>
                    <Link to={"/invoices/" + a.invoice_id}>
                      {a.invoice_id.slice(0, 12)}
                    </Link>
                    <strong>{money(a.amount_minor)}</strong>
                    <span>{date(a.created_at)}</span>
                  </div>
                ))}
                {!po.data.allocations?.length && (
                  <p className="panel-foot">
                    No approved allocations have consumed this PO.
                  </p>
                )}
              </Panel>
            )}
            <InvoiceReview
              key={inv.id + ":" + (run?.id || "seed")}
              invoice={inv}
            />
          </div>
          <div className="document-column">
            <Panel
              title="Original document"
              subtitle="Immutable PDF. Compare it directly with the editable fields."
              action={
                inv.document && (
                  <DownloadButton path={"/invoices/" + id + "/document"}>
                    <Download size={15} />
                  </DownloadButton>
                )
              }
            >
              {inv.document ? (
                <PdfViewer invoiceId={id} />
              ) : (
                <Empty title="Historical seed record">
                  This record establishes opening allocations and has no
                  uploaded PDF.
                </Empty>
              )}
            </Panel>
          </div>
        </div>
      )}
      {tab === "Extracted fields" && (
        <Panel
          title="Original extraction and effective values"
          subtitle="Original model output is preserved. Subsequent corrections remain in the audit history."
        >
          <div className="comparison-grid">
            <div>
              <h3>Original AI extraction</h3>
              <pre>{JSON.stringify(inv.original_extraction, null, 2)}</pre>
            </div>
            <div>
              <h3>Current effective data</h3>
              <pre>{JSON.stringify(inv.effective_data, null, 2)}</pre>
            </div>
          </div>
          <details className="raw">
            <summary>Provider, source method and token usage</summary>
            <pre>{JSON.stringify(run?.extraction_metadata, null, 2)}</pre>
          </details>
        </Panel>
      )}
      {tab === "Validation checks" && (
        <Panel title="Deterministic financial checks">
          {result ? (
            <Checks checks={result.checks} />
          ) : (
            <Empty title="No completed validation" />
          )}
        </Panel>
      )}
      {tab === "Workflow execution" && (
        <div className="stack">
          {inv.runs?.length ? (
            inv.runs.map((r) => (
              <Panel key={r.id} title={"Execution " + r.id.slice(0, 8)}>
                <Timeline runId={r.id} />
              </Panel>
            ))
          ) : (
            <Empty title="Historical seed record" />
          )}
        </div>
      )}
      {tab === "Audit history" && (
        <Panel title="Review, correction and authorization history">
          {inv.audit?.length ? (
            inv.audit.map((a) => (
              <div className="audit" key={a.id}>
                <div>
                  <strong>{label(a.action)}</strong>
                  <span>{date(a.created_at)}</span>
                </div>
                <p>{a.reason}</p>
                <small>
                  {a.actor} | Run {a.run_id?.slice(0, 8) || "Historical"}
                </small>
                <pre>
                  {JSON.stringify(
                    { previous: a.previous, new_value: a.value },
                    null,
                    2,
                  )}
                </pre>
              </div>
            ))
          ) : (
            <Empty title="No human actions recorded" />
          )}
        </Panel>
      )}
    </>
  );
}
