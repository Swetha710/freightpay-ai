import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ShieldCheck,
  Check,
  Download,
  Play,
  Loader2,
  RotateCcw,
} from "lucide-react";
import { api, pdf, money, date, label, decimalCents } from "../api";
import type { PO, Policy, Sample, Health, Submission } from "../types";
import {
  Badge,
  Heading,
  Panel,
  ErrorBox,
  Loading,
  InvoiceTable,
  Empty,
  DownloadButton,
} from "../components";
export function PurchaseOrders() {
  const { id } = useParams();
  const query = useQuery({
    queryKey: ["pos"],
    queryFn: () => api<PO[]>("/purchase-orders"),
  });
  const detail = useQuery({
    queryKey: ["po", id],
    queryFn: () => api<PO>("/purchase-orders/" + id),
    enabled: !!id,
  });
  const p = detail.data;
  return (
    <>
      <Heading
        title={id || "Purchase orders"}
        description="Track authorization, approved allocations and the balance available to invoice."
      />
      <ErrorBox error={query.error || detail.error} />
      {id ? (
        p ? (
          <>
            <div className="stats-grid three">
              <div className="stat">
                <span>Authorized</span>
                <strong>{money(p.authorized_minor)}</strong>
              </div>
              <div className="stat">
                <span>Allocated</span>
                <strong>{money(p.authorized_minor - p.remaining_minor)}</strong>
              </div>
              <div className="stat">
                <span>Remaining</span>
                <strong>{money(p.remaining_minor)}</strong>
              </div>
            </div>
            <Panel title="Authorization utilization">
              <div className="balance-track">
                <span
                  style={{
                    width: `${Math.min(100, ((p.authorized_minor - p.remaining_minor) / p.authorized_minor) * 100)}%`,
                  }}
                />
              </div>
              <p className="panel-foot">
                {label(p.status)} &middot;{" "}
                {p.partial
                  ? "Partial invoicing permitted"
                  : "Final invoices only"}{" "}
                &middot; Tax-inclusive authorization
              </p>
            </Panel>
            <Panel title="Authorized charges">
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Category</th>
                      <th>Authorized amount</th>
                      <th>Quantity</th>
                      <th>Unit price</th>
                    </tr>
                  </thead>
                  <tbody>
                    {p.lines?.map((l) => (
                      <tr key={l.id}>
                        <td>{label(l.category)}</td>
                        <td>{money(l.amount_minor)}</td>
                        <td>{l.quantity || "—"}</td>
                        <td>{l.unit_price || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
            <Panel title="Allocation history">
              {p.allocations?.length ? (
                p.allocations.map((a) => (
                  <div className="allocation" key={a.id}>
                    <Link to={"/invoices/" + a.invoice_id}>{a.invoice_id}</Link>
                    <strong>{money(a.amount_minor)}</strong>
                    <span>{date(a.created_at)}</span>
                  </div>
                ))
              ) : (
                <Empty title="No allocations yet">
                  Balance is consumed only when an eligible invoice is approved.
                </Empty>
              )}
            </Panel>
            <Panel title="Associated invoices">
              <InvoiceTable items={p.invoices || []} />
            </Panel>
          </>
        ) : (
          <Loading />
        )
      ) : (
        <Panel>
          {query.data ? (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Purchase order / supplier</th>
                    <th>Authorized</th>
                    <th>Allocated</th>
                    <th>Remaining</th>
                    <th>Utilization</th>
                    <th>Partial</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {query.data.map((p) => (
                    <tr key={p.id}>
                      <td>
                        <Link
                          className="strong-link"
                          to={"/purchase-orders/" + p.id}
                        >
                          {p.id}
                        </Link>
                        <small>{p.vendor_name}</small>
                      </td>
                      <td>{money(p.authorized_minor)}</td>
                      <td>{money(p.allocated_minor)}</td>
                      <td className="numeric">{money(p.remaining_minor)}</td>
                      <td>
                        <div className="balance-track compact">
                          <span
                            style={{
                              width: `${(p.allocated_minor / p.authorized_minor) * 100}%`,
                            }}
                          />
                        </div>
                      </td>
                      <td>{p.partial ? "Allowed" : "No"}</td>
                      <td>
                        <Badge value={p.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <Loading />
          )}
        </Panel>
      )}
    </>
  );
}
export function Policies() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["policies"],
    queryFn: () => api<Policy[]>("/policies"),
  });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const current = query.data?.[0];
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      await api("/policies", {
        method: "PUT",
        body: JSON.stringify({
          percentage: data.get("percentage"),
          absolute_minor: decimalCents(String(data.get("absolute"))),
          arithmetic_minor: Number(data.get("arithmetic")),
        }),
      });
      await client.invalidateQueries();
      setSaved(true);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Heading
        title="Clear rules. Consistent decisions."
        description="Fictional customer-specific policies for this synthetic enterprise demo."
      />
      <ErrorBox error={error || query.error} />
      <div className="process-grid">
        <Panel
          title="Amount & arithmetic tolerances"
          subtitle={
            current ? "Active policy v" + current.version : "Loading policy"
          }
        >
          {current ? (
            <form className="policy-form" key={current.version} onSubmit={save}>
              <label>
                Percentage variance tolerance (%)
                <input
                  name="percentage"
                  type="number"
                  step="0.01"
                  min="0"
                  max="100"
                  defaultValue={current.percentage}
                  required
                />
              </label>
              <label>
                Absolute variance tolerance (USD)
                <input
                  name="absolute"
                  type="number"
                  step="0.01"
                  min="0"
                  max="100000"
                  defaultValue={current.absolute_minor / 100}
                  required
                />
              </label>
              <label>
                Arithmetic rounding tolerance (cents)
                <input
                  name="arithmetic"
                  type="number"
                  step="1"
                  min="0"
                  max="100"
                  defaultValue={current.arithmetic_minor}
                  required
                />
              </label>
              <p>
                Both amount tolerance conditions must pass. A new version is
                created for every saved change. Historical runs retain their
                original version.
              </p>
              <button className="button" disabled={busy}>
                <Check size={16} />
                Save new policy version
              </button>
              {saved && (
                <span className="teal-text" role="status">
                  New version saved.
                </span>
              )}
            </form>
          ) : (
            <Loading />
          )}
        </Panel>
        <div className="stack">
          <Panel title="Controls that always apply">
            <div className="fixed-rules">
              {[
                "Confirmed duplicates and suspended suppliers are blocked.",
                "Every invoice requires an approved vendor and an open matching PO.",
                "Unauthorized charge categories require review.",
                "Allocation cannot exceed the current PO balance.",
                "Only human approval consumes PO authorization.",
              ].map((t) => (
                <div key={t}>
                  <ShieldCheck size={18} />
                  <p>{t}</p>
                </div>
              ))}
            </div>
          </Panel>
          <Panel title="Version history">
            {query.data?.map((p) => (
              <div className="version" key={p.version}>
                <strong>v{p.version}</strong>
                <span>
                  {p.percentage}% &middot; {money(p.absolute_minor)} maximum
                </span>
                <small>{date(p.created_at)}</small>
              </div>
            ))}
          </Panel>
        </div>
      </div>
    </>
  );
}
export function Demo() {
  const query = useQuery({
    queryKey: ["samples"],
    queryFn: () => api<Sample[]>("/demo/sample-invoices"),
  });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/health"),
  });
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [confirmation, setConfirmation] = useState("");
  const navigate = useNavigate();
  const client = useQueryClient();
  async function process(id: string) {
    setBusy(id);
    setError("");
    try {
      const blob = await pdf("/demo/sample-invoices/" + id);
      const form = new FormData();
      form.append("file", blob, id + ".pdf");
      const res = await api<Submission>("/invoices/upload", {
        method: "POST",
        body: form,
      });
      navigate("/runs/" + res.run_id);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy("");
    }
  }
  return (
    <>
      <Heading
        eyebrow="SYNTHETIC DEMO WORKSPACE"
        title="Six invoices. Real operational decisions."
        description="Real PDFs, the same upload pipeline, and a supported Non-PO expense scenario."
      />
      <div className="callout">
        <ShieldCheck size={19} />
        <p>
          These are expected outcomes on a fresh database, not precomputed
          results. Processing invokes the configured AI model and financial
          controls.
        </p>
      </div>
      <ErrorBox error={error || query.error} />
      <div className="callout">
        <div>
          <strong>Non-PO evidence for the sixth scenario</strong>
          <p>
            Process the RoadLink emergency repair invoice. Attach this synthetic
            work order in its review panel, submit as analyst, then authorize as
            the simulated manager.
          </p>
          <DownloadButton
            path="/demo/supporting-evidence/repair-work-order"
            name="repair-work-order.pdf"
          >
            Download repair work order
          </DownloadButton>
        </div>
      </div>
      <div className="demo-grid">
        {query.data?.map((s, i) => (
          <Panel key={s.id}>
            <div className="demo-top">
              <span className="scenario-number">0{i + 1}</span>
              <Badge value={s.expected} />
            </div>
            <div className="demo-body">
              <h2>{s.name}</h2>
              <p>{s.description}</p>
              <small>EXPECTED OUTCOME &middot; FRESH DATABASE</small>
            </div>
            <div className="demo-actions">
              <DownloadButton
                path={"/demo/sample-invoices/" + s.id}
                name={s.id + ".pdf"}
              >
                <Download size={15} />
                PDF
              </DownloadButton>
              <button
                className="button"
                disabled={!!busy}
                onClick={() => process(s.id)}
              >
                {busy === s.id ? (
                  <Loader2 className="spin" size={16} />
                ) : (
                  <Play size={15} />
                )}
                Process sample
              </button>
            </div>
          </Panel>
        ))}
      </div>
      {!query.data && !query.error && <Loading />}
      <Panel
        title="Restore the demo workspace"
        subtitle="Reset synthetic records and opening allocations before a fresh rehearsal."
      >
        <div className="reset">
          <p>
            Available only when DEMO_RESET_ENABLED=true. Uploaded documents
            remain on disk. All database history in this demo workspace is
            removed.
          </p>
          {!confirm ? (
            <button
              className="button secondary"
              disabled={!health.data?.demo_reset_enabled}
              onClick={() => setConfirm(true)}
            >
              <RotateCcw size={16} />
              Reset demo
            </button>
          ) : (
            <div className="reset-confirm">
              <label>
                Type RESET SYNTHETIC DATA
                <input
                  value={confirmation}
                  onChange={(e) => setConfirmation(e.target.value)}
                />
              </label>
              <button
                className="button danger"
                disabled={confirmation !== "RESET SYNTHETIC DATA"}
                onClick={async () => {
                  try {
                    await api("/demo/reset", {
                      method: "POST",
                      body: JSON.stringify({ confirmation }),
                    });
                    setConfirm(false);
                    setConfirmation("");
                    await client.invalidateQueries();
                  } catch (e) {
                    setError(String(e));
                  }
                }}
              >
                Confirm reset
              </button>
              <button
                className="button secondary"
                onClick={() => setConfirm(false)}
              >
                Cancel
              </button>
            </div>
          )}
        </div>
      </Panel>
    </>
  );
}
