import { useState } from "react";
import { Link } from "react-router-dom";
import { Download } from "lucide-react";
import { download, label, money } from "./api";
import type { Summary } from "./types";
import { Panel, Empty, ErrorBox } from "./components";
export default function DashboardReports({
  summary,
  dateFrom,
  dateTo,
}: {
  summary: Summary;
  dateFrom: string;
  dateTo: string;
}) {
  const [error, setError] = useState("");
  const params = new URLSearchParams({
    date_from: dateFrom,
    date_to: dateTo,
  }).toString();
  async function exportReport() {
    try {
      await download(
        "/reports/vendors.csv?" + params,
        "freightpay-vendors.csv",
      );
    } catch (e) {
      setError(String(e));
    }
  }
  return (
    <>
      <div className="overview-grid">
        <Panel
          title="Exceptions by reason"
          subtitle="An invoice can have multiple failed controls."
          action={
            <Link className="text-link" to="/invoices?decision=NEEDS_REVIEW">
              Open review queue
            </Link>
          }
        >
          {summary.exception_breakdown?.length ? (
            <div className="table-scroll">
              <table className="report-table">
                <thead>
                  <tr>
                    <th>Reason</th>
                    <th>Invoices</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.exception_breakdown.map((r) => (
                    <tr key={r.reason}>
                      <td>
                        <Link
                          className="strong-link"
                          to={"/invoices?exception=" + r.reason}
                        >
                          {label(r.reason)}
                        </Link>
                      </td>
                      <td>{r.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Empty title="No active financial exceptions">
              Technical failures are tracked separately in workflow history.
            </Empty>
          )}
        </Panel>
        <Panel
          title="Workspace measures"
          subtitle="Actual records in the selected date range"
        >
          <div className="control-metrics">
            <div>
              <strong>{summary.submissions}</strong>
              <small>PDF submissions</small>
            </div>
            <div>
              <strong>{summary.unique_invoices}</strong>
              <small>Unique obligations</small>
            </div>
            <div>
              <strong>{summary.decisions.BLOCKED}</strong>
              <small>Currently blocked</small>
            </div>
          </div>
          <div className="report-definitions">
            <p>
              Approved value is recorded approval, not payment. Blocked
              duplicate amounts are submission exposure, not realized savings.
            </p>
            <p>
              Opening synthetic approvals are included where their dates match.
            </p>
            <Link className="text-link" to="/invoices?decision=NEEDS_REVIEW">
              Resolve invoices requiring attention
            </Link>
          </div>
        </Panel>
      </div>
      <Panel
        title="Supplier activity & exposure"
        subtitle="Invoice counts and exact approved/pending values, grouped by supplier."
        action={
          <button
            className="button secondary"
            onClick={() => void exportReport()}
          >
            <Download size={15} />
            Export vendor CSV
          </button>
        }
      >
        <ErrorBox error={error} />
        {summary.vendors?.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Supplier</th>
                  <th>Invoices received</th>
                  <th>Approved value</th>
                  <th>Pending value</th>
                  <th>Exceptions</th>
                  <th>Duplicates</th>
                </tr>
              </thead>
              <tbody>
                {summary.vendors.map((v) => (
                  <tr key={v.vendor_id || v.vendor_name}>
                    <td>
                      <Link
                        className="strong-link"
                        to={"/invoices?q=" + encodeURIComponent(v.vendor_name)}
                      >
                        {v.vendor_name}
                      </Link>
                    </td>
                    <td>{v.total_invoices}</td>
                    <td>{money(v.approved_minor)}</td>
                    <td>{money(v.pending_minor)}</td>
                    <td>{v.exceptions}</td>
                    <td>{v.duplicates}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No supplier records in this range" />
        )}
        <details className="raw">
          <summary>Metric definitions</summary>
          <div className="report-definitions">
            {Object.entries(summary.metric_definitions || {}).map(
              ([key, value]) => (
                <p key={key}>
                  <strong>{label(key)}:</strong> {value}
                </p>
              ),
            )}
          </div>
        </details>
      </Panel>
    </>
  );
}
