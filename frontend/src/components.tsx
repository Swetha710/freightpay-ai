import ExceptionExplanation from "./ExceptionExplanation";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  FileText,
  AlertTriangle,
  ArrowUpRight,
  Check,
  CheckCircle2,
  Clock3,
  ChevronDown,
  Loader2,
  XCircle,
} from "lucide-react";
import { api, pdf, money, date, label } from "./api";
import type { Invoice, Run, Check as Control } from "./types";
export function Badge({ value }: { value: string | null | undefined }) {
  return (
    <span className={"badge " + (value || "PENDING").toLowerCase()}>
      <span />
      {label(value)}
    </span>
  );
}
export function ErrorBox({ error }: { error: unknown }) {
  return error ? (
    <div role="alert" className="error">
      <AlertTriangle size={17} />
      {error instanceof Error ? error.message : String(error)}
    </div>
  ) : null;
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <FileText size={30} />
      <h3>{title}</h3>
      <p>
        {children ||
          "Records will appear here as your team processes invoices."}
      </p>
    </div>
  );
}
export function Loading() {
  return (
    <div className="loading" aria-label="Loading">
      <div />
      <div />
      <div />
    </div>
  );
}
export function Heading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        <div className="eyebrow">{eyebrow || "FINANCIAL OPERATIONS"}</div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {action}
    </div>
  );
}
export function Panel({
  title,
  subtitle,
  children,
  action,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <section className={"panel " + className}>
      {title && (
        <div className="panel-heading">
          <div>
            <h2>{title}</h2>
            {subtitle && <p>{subtitle}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}
export function DownloadButton({
  path,
  name = "invoice.pdf",
  children,
}: {
  path: string;
  name?: string;
  children: ReactNode;
}) {
  const [error, setError] = useState("");
  return (
    <>
      <button
        className="button secondary"
        onClick={async () => {
          try {
            const blob = await pdf(path);
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = name;
            a.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
          } catch (e) {
            setError(String(e));
          }
        }}
      >
        {children}
      </button>
      <ErrorBox error={error} />
    </>
  );
}
export function InvoiceTable({
  items,
  selected,
  onToggle,
}: {
  items: Invoice[];
  selected?: Set<string>;
  onToggle?: (id: string) => void;
}) {
  return !items.length ? (
    <Empty title="Your queue is clear">
      Process an invoice or explore the five scenarios in the demo center.
    </Empty>
  ) : (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {onToggle && <th>Select</th>}
            <th>Invoice / supplier</th>
            <th>Purchase order</th>
            <th>Amount</th>
            <th>Decision</th>
            <th>Lifecycle</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((i) => (
            <tr key={i.id}>
              {onToggle && (
                <td>
                  <input
                    type="checkbox"
                    aria-label={"Select " + (i.number || i.id)}
                    disabled={!i.document_id}
                    checked={selected?.has(i.id) || false}
                    onChange={() => onToggle(i.id)}
                  />
                </td>
              )}
              <td>
                <Link className="strong-link" to={"/invoices/" + i.id}>
                  {i.number || "Awaiting extraction"}
                </Link>
                <small>
                  {i.vendor_name ||
                    i.effective_data?.vendor_name ||
                    i.vendor_id ||
                    "Supplier not identified"}
                </small>
              </td>
              <td>{i.po_id || "—"}</td>
              <td className="numeric">
                {money(i.total_minor, i.currency || "USD")}
              </td>
              <td>
                <Badge value={i.decision} />
                {i.latest_run?.status === "FAILED" && (
                  <small className="red-text">Technical failure</small>
                )}
              </td>
              <td className="muted">{label(i.lifecycle)}</td>
              <td>
                <Link aria-label="Open invoice" to={"/invoices/" + i.id}>
                  <ArrowUpRight size={17} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Pagination({
  offset,
  total,
  onChange,
}: {
  offset: number;
  total: number;
  onChange: (n: number) => void;
}) {
  return (
    <div className="pagination">
      <span>
        {total ? offset + 1 : 0}–{Math.min(offset + 25, total)} of {total}
      </span>
      <button
        disabled={offset === 0}
        onClick={() => onChange(Math.max(0, offset - 25))}
      >
        Previous
      </button>
      <button
        disabled={offset + 25 >= total}
        onClick={() => onChange(offset + 25)}
      >
        Next
      </button>
    </div>
  );
}
export function Timeline({ runId }: { runId: string }) {
  const query = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api<Run>("/runs/" + runId),
    refetchInterval: (q) =>
      ["PENDING", "RUNNING"].includes(q.state.data?.status || "PENDING")
        ? 750
        : false,
  });
  const run = query.data;
  return (
    <>
      <ErrorBox error={query.error} />
      {!run ? (
        <Loading />
      ) : (
        <>
          <div className="execution-banner">
            <div>
              <span className="eyebrow">EXECUTION {run.id.slice(0, 8)}</span>
              <h3>
                {run.status === "RUNNING" ? run.stage : label(run.status)}
              </h3>
            </div>
            <Badge value={run.status} />
          </div>
          {run.error && <ErrorBox error={run.error} />}
          <div className="timeline">
            {run.events?.map((e) => (
              <details key={e.id} className={"event " + e.status.toLowerCase()}>
                <summary>
                  <span className="event-icon">
                    {e.status === "RUNNING" ? (
                      <Loader2 size={17} className="spin" />
                    ) : e.status === "FAILED" ? (
                      <XCircle size={17} />
                    ) : e.status === "WARNING" ? (
                      <AlertTriangle size={17} />
                    ) : (
                      <Check size={17} />
                    )}
                  </span>
                  <div>
                    <strong>{e.stage}</strong>
                    <p>{e.summary}</p>
                  </div>
                  <span className="duration">
                    {e.duration_ms == null
                      ? "In progress"
                      : e.duration_ms + " ms"}
                  </span>
                  <ChevronDown size={15} />
                </summary>
                <pre>{JSON.stringify(e.evidence, null, 2)}</pre>
              </details>
            ))}
          </div>
          <div className="panel-foot">
            Policy v{run.policy_version} &middot;{" "}
            {run.duration_ms == null
              ? "Processing"
              : (run.duration_ms / 1000).toFixed(2) + " seconds"}{" "}
            &middot; {date(run.started_at)}
          </div>
        </>
      )}
    </>
  );
}
export function Checks({ checks }: { checks: Control[] }) {
  const [failures, setFailures] = useState(false);
  return (
    <>
      <div className="checks-toolbar">
        <span>
          {checks.filter((c) => c.status === "PASS").length} passed |{" "}
          {checks.filter((c) => c.status === "FAIL").length} exceptions
        </span>
        <label>
          <input
            type="checkbox"
            checked={failures}
            onChange={(e) => setFailures(e.target.checked)}
          />
          Exceptions only
        </label>
      </div>
      <div className="checks">
        {checks
          .filter((c) => !failures || c.status === "FAIL")
          .map((c, i) =>
            c.status === "FAIL" ? (
              <ExceptionExplanation key={c.code + i} check={c} />
            ) : (
              <details className="check" key={c.code + i}>
                <summary>
                  {c.status === "PASS" ? (
                    <CheckCircle2 size={18} className="teal-text" />
                  ) : (
                    <Clock3 size={18} />
                  )}
                  <div>
                    <strong>{c.title || label(c.code)}</strong>
                    <p>{c.explanation}</p>
                  </div>
                  <Badge value={c.status} />
                </summary>
                <pre>
                  {JSON.stringify(
                    {
                      expected: c.expected,
                      actual: c.actual,
                      evidence: c.evidence,
                    },
                    null,
                    2,
                  )}
                </pre>
              </details>
            ),
          )}
      </div>
    </>
  );
}
