import DashboardReports from "../DashboardReports";
import BatchUpload from "../BatchUpload";
import QueueTools from "../QueueTools";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  AreaChart as ChartIcon,
  ArrowRight,
  ArrowUpRight,
  FileText,
  PackageCheck,
  AlertTriangle,
  ShieldCheck,
  Plus,
  RotateCcw,
} from "lucide-react";
import { ResponsiveContainer, PieChart, Pie, Cell, Tooltip } from "recharts";
import { api, money, date, label } from "../api";
import type { Summary, Page, Invoice, Submission, Run } from "../types";
import {
  Badge,
  Heading,
  Panel,
  ErrorBox,
  Loading,
  InvoiceTable,
  Pagination,
  Timeline,
  Empty,
} from "../components";
const colors = ["#138879", "#d39535", "#d45c62"];
export function Overview() {
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const reportParams = new URLSearchParams({
    date_from: dateFrom,
    date_to: dateTo,
  }).toString();
  const s = useQuery({
    queryKey: ["summary", dateFrom, dateTo],
    queryFn: () => api<Summary>("/dashboard/summary?" + reportParams),
  });
  const queue = useQuery({
    queryKey: ["recent", dateFrom, dateTo],
    queryFn: () => api<Page<Invoice>>("/invoices?limit=5&" + reportParams),
  });
  if (!s.data)
    return (
      <>
        <ErrorBox error={s.error} />
        <Loading />
      </>
    );
  const d = s.data;
  const dist = Object.entries(d.decisions).map(([name, value]) => ({
    name: label(name),
    value,
  }));
  return (
    <>
      <Heading
        title="A clearer view of every invoice."
        description="Your invoice operations, exceptions and financial controls in one place."
        action={
          <Link className="button" to="/process">
            <Plus size={17} />
            Process invoice
          </Link>
        }
      />
      <div className="report-filters">
        <label>
          Report from
          <input
            type="date"
            aria-label="Report date from"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
        </label>
        <label>
          Report to
          <input
            type="date"
            aria-label="Report date to"
            min={dateFrom}
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </label>
        <button
          className="button secondary"
          onClick={() => {
            setDateFrom("");
            setDateTo("");
          }}
        >
          All dates
        </button>
      </div>
      <div className="workspace-line">
        <span className="live-dot" /> Live workspace <span>&middot;</span> US
        Logistics Enterprise{" "}
        <span className="push muted">
          USD &middot; Policy v{d.policy_version}
        </span>
      </div>
      <div className="stats-grid">
        {[
          [
            "Invoice submissions",
            d.submissions,
            FileText,
            "Across all uploaded documents",
          ],
          [
            "Ready for approval",
            d.decisions.READY_FOR_APPROVAL,
            PackageCheck,
            "Passed configured controls",
          ],
          [
            "Needs your attention",
            d.decisions.NEEDS_REVIEW,
            AlertTriangle,
            "Exceptions requiring review",
          ],
          [
            "Approved value",
            money(d.approved_minor),
            ShieldCheck,
            `${d.approved} invoices · includes seeded history`,
          ],
        ].map(([name, value, Icon, caption]) => {
          const I = Icon as typeof FileText;
          return (
            <div className="stat" key={String(name)}>
              <div className="stat-top">
                <span>{String(name)}</span>
                <I size={19} />
              </div>
              <strong>{String(value)}</strong>
              <small>{String(caption)}</small>
            </div>
          );
        })}
      </div>
      <div className="overview-grid">
        <Panel
          title="Invoice decisions"
          subtitle="Outcomes from submitted documents"
          action={<ChartIcon size={19} />}
        >
          <div className="decision-chart">
            {d.submissions && dist.some((x) => x.value) ? (
              <ResponsiveContainer width="100%" height={200}>
                <PieChart>
                  <Pie
                    data={dist}
                    dataKey="value"
                    innerRadius={65}
                    outerRadius={84}
                    paddingAngle={5}
                    stroke="none"
                  >
                    {dist.map((x, i) => (
                      <Cell key={x.name} fill={colors[i]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            ) : (
              <div className="empty-ring">
                <span>
                  0<small>processed</small>
                </span>
              </div>
            )}
            <div className="legend">
              {dist.map((x, i) => (
                <div key={x.name}>
                  <i style={{ background: colors[i] }} />
                  {x.name}
                  <strong>{x.value}</strong>
                </div>
              ))}
            </div>
          </div>
        </Panel>
        <Panel
          title="Controls you can account for"
          subtitle="AI understands the document. Your policies decide."
          className="control-panel"
        >
          <div className="control-row">
            <span className="control-icon">
              <ShieldCheck size={22} />
            </span>
            <div>
              <strong>Every decision has a paper trail</strong>
              <p>
                Source evidence, deterministic checks and human actions stay
                attached to every invoice.
              </p>
            </div>
          </div>
          <div className="control-metrics">
            <div>
              <strong>{d.exception_rate}%</strong>
              <small>Exception rate</small>
            </div>
            <div>
              <strong>{(d.average_duration_ms / 1000).toFixed(1)}s</strong>
              <small>Avg. execution</small>
            </div>
            <div>
              <strong>{d.failed_runs}</strong>
              <small>Failed executions</small>
            </div>
          </div>
          <Link to="/demo" className="text-link">
            Explore the demo scenarios <ArrowRight size={15} />
          </Link>
        </Panel>
      </div>
      <Panel
        title="Recent invoice activity"
        subtitle="Latest submissions and seeded approved records"
        action={
          <Link className="text-link" to="/invoices">
            View queue <ArrowRight size={15} />
          </Link>
        }
      >
        <ErrorBox error={queue.error} />
        {queue.data ? <InvoiceTable items={queue.data.items} /> : <Loading />}
      </Panel>
      <DashboardReports summary={d} dateFrom={dateFrom} dateTo={dateTo} />
      <div className="bottom-notes">
        <span>
          <ShieldCheck size={15} />
          Human approval required. No payments are executed.
        </span>
        <span>
          {d.unique_invoices} unique invoices &middot;{" "}
          {money(d.duplicate_submission_minor)} in confirmed duplicate
          submissions
        </span>
      </div>
    </>
  );
}
export function Process() {
  return (
    <>
      <Heading
        title="From invoice to informed decision."
        description="Upload one invoice or a batch. Each PDF follows the same real Gemini and financial validation pipeline."
      />
      <div className="process-grid">
        <Panel
          title="Upload invoices"
          subtitle="Text, scanned and mixed-content PDFs, processed independently."
        >
          <BatchUpload />
        </Panel>
        <Panel title="A transparent path to approval">
          <div className="steps">
            {[
              [
                "01",
                "Read the real document",
                "Gemini extracts structured source-backed fields.",
              ],
              [
                "02",
                "Validate every control",
                "Vendor, duplicate, PO, category and remaining authorization checks.",
              ],
              [
                "03",
                "Resolve the actual exception",
                "Correct source-supported fields, confirm a PO or request authorized Non-PO review.",
              ],
            ].map(([n, t, d]) => (
              <div key={n}>
                <span>{n}</span>
                <div>
                  <strong>{t}</strong>
                  <p>{d}</p>
                </div>
              </div>
            ))}
          </div>
          <div className="callout">
            <ShieldCheck size={19} />
            <p>
              A failed upload does not stop the rest of a batch. No bulk action
              can bypass individual approval controls.
            </p>
          </div>
          <Link className="text-link" to="/demo">
            Try synthetic invoice scenarios <ArrowRight size={15} />
          </Link>
        </Panel>
      </div>
    </>
  );
}
export function Queue() {
  return <QueueTools />;
}
export function RunPage() {
  const { id = "" } = useParams();
  const query = useQuery({
    queryKey: ["run", id],
    queryFn: () => api<Run>("/runs/" + id),
    refetchInterval: (q) =>
      ["PENDING", "RUNNING"].includes(q.state.data?.status || "PENDING")
        ? 750
        : false,
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const run = query.data;
  return (
    <>
      <Heading
        title="A decision you can follow."
        description="Actual backend execution, persisted stage by stage."
        action={
          run && (
            <Link
              className="button secondary"
              to={"/invoices/" + run.invoice_id}
            >
              Open invoice <ArrowUpRight size={16} />
            </Link>
          )
        }
      />
      <ErrorBox error={error} />
      <div className="run-layout">
        <Panel title="Live workflow">
          <Timeline runId={id} />
        </Panel>
        <div className="stack">
          <Panel title="Execution details">
            <div className="run-meta">
              <small>RUN ID</small>
              <code>{id}</code>
              <small>POLICY VERSION</small>
              <strong>v{run?.policy_version || "—"}</strong>
              <small>BUSINESS DECISION</small>
              <Badge value={run?.decision} />
              <p>
                {run?.result?.next_action ||
                  "Technical execution and business outcomes are tracked separately."}
              </p>
            </div>
            {run?.status === "FAILED" && (
              <button
                className="button"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    const res = await api<Submission>(
                      "/runs/" + id + "/retry",
                      { method: "POST" },
                    );
                    navigate("/runs/" + res.run_id);
                  } catch (e) {
                    setError(String(e));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <RotateCcw size={16} />
                Retry execution
              </button>
            )}
          </Panel>
          <div className="callout">
            <ShieldCheck size={20} />
            <p>
              Only deterministic rules decide eligibility. AI never authorizes a
              payment.
            </p>
          </div>
        </div>
      </div>
    </>
  );
}
export function History() {
  const [offset, setOffset] = useState(0);
  const [status, setStatus] = useState("");
  const query = useQuery({
    queryKey: ["runs", offset, status],
    queryFn: () => api<Page<Run>>(`/runs?offset=${offset}&status=${status}`),
    refetchInterval: (q) =>
      q.state.data?.items.some((r) => ["PENDING", "RUNNING"].includes(r.status))
        ? 1000
        : false,
  });
  return (
    <>
      <Heading
        title="Workflow history"
        description="Every execution attempt, its business outcome and the policy used."
      />
      <Panel>
        <div className="toolbar">
          <strong>Execution records</strong>
          <select
            aria-label="Execution status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">All statuses</option>
            {["PENDING", "RUNNING", "COMPLETED", "FAILED"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </div>
        <ErrorBox error={query.error} />
        {query.data ? (
          query.data.items.length ? (
            <>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Run ID</th>
                      <th>Execution</th>
                      <th>Business decision</th>
                      <th>Started</th>
                      <th>Duration</th>
                      <th>Policy</th>
                    </tr>
                  </thead>
                  <tbody>
                    {query.data.items.map((r) => (
                      <tr key={r.id}>
                        <td>
                          <Link className="strong-link" to={"/runs/" + r.id}>
                            {r.id.slice(0, 12)} <ArrowUpRight size={12} />
                          </Link>
                          <small>Invoice {r.invoice_id.slice(0, 8)}</small>
                        </td>
                        <td>
                          <Badge value={r.status} />
                        </td>
                        <td>
                          <Badge value={r.decision} />
                        </td>
                        <td>{date(r.started_at)}</td>
                        <td>
                          {r.duration_ms == null
                            ? "—"
                            : (r.duration_ms / 1000).toFixed(2) + "s"}
                        </td>
                        <td>v{r.policy_version}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination
                offset={offset}
                total={query.data.total}
                onChange={setOffset}
              />
            </>
          ) : (
            <Empty title="Your first run starts here">
              <Link to="/process">Process an invoice</Link> to see its full
              execution history.
            </Empty>
          )
        ) : (
          <Loading />
        )}
      </Panel>
    </>
  );
}
