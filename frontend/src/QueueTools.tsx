import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Download, Plus, Search } from "lucide-react";
import { api, download, label } from "./api";
import type { Invoice, Page } from "./types";
import {
  Heading,
  Panel,
  ErrorBox,
  Loading,
  InvoiceTable,
  Pagination,
} from "./components";
const initial = {
  q: "",
  decision: "",
  lifecycle: "",
  exception: "",
  date_from: "",
  date_to: "",
  min_amount: "",
  max_amount: "",
  sort: "date",
  order: "desc",
};
export default function QueueTools() {
  const [search] = useSearchParams();
  const defaults = {
    ...initial,
    q: search.get("q") || "",
    decision: search.get("decision") || "",
    exception: search.get("exception") || "",
  };
  const [filters, setFilters] = useState(defaults);
  const [applied, setApplied] = useState(defaults);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [error, setError] = useState("");
  const params = new URLSearchParams(
    Object.entries(applied).filter(([, v]) => v),
  ).toString();
  const query = useQuery({
    queryKey: ["invoice-queue", applied, offset],
    queryFn: () =>
      api<Page<Invoice>>("/invoices?" + params + "&offset=" + offset),
  });
  const update = (key: keyof typeof initial, value: string) =>
    setFilters((f) => ({ ...f, [key]: value }));
  const toggle = (id: string) =>
    setSelected((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  async function exportFile(path: string, name: string, body?: unknown) {
    setError("");
    try {
      await download(
        path,
        name,
        body ? { method: "POST", body: JSON.stringify(body) } : {},
      );
    } catch (e) {
      setError(String(e));
    }
  }
  return (
    <>
      <Heading
        title="Invoice queue"
        description="Find the right invoice, prioritize exceptions and keep each approval under control."
        action={
          <Link className="button" to="/process">
            <Plus size={17} />
            Process invoice
          </Link>
        }
      />
      <Panel>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setApplied({ ...filters });
            setOffset(0);
            setSelected(new Set());
          }}
        >
          <div className="toolbar">
            <div className="search">
              <Search size={17} />
              <input
                aria-label="Search invoices"
                value={filters.q}
                placeholder="Invoice, supplier, PO or amount..."
                onChange={(e) => update("q", e.target.value)}
              />
            </div>
            <button className="button" type="submit">
              Apply filters
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={() =>
                exportFile(
                  "/reports/invoices.csv?" + params,
                  "freightpay-invoices.csv",
                )
              }
            >
              <Download size={15} />
              Export filtered CSV
            </button>
          </div>
          <div className="queue-filters">
            <label>
              Decision
              <select
                aria-label="Decision filter"
                value={filters.decision}
                onChange={(e) => update("decision", e.target.value)}
              >
                <option value="">All decisions</option>
                {["READY_FOR_APPROVAL", "NEEDS_REVIEW", "BLOCKED"].map((v) => (
                  <option key={v} value={v}>
                    {label(v)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Lifecycle
              <select
                value={filters.lifecycle}
                onChange={(e) => update("lifecycle", e.target.value)}
              >
                <option value="">All lifecycle states</option>
                {[
                  "PENDING",
                  "PROCESSED",
                  "FAILED",
                  "AWAITING_SUPPLIER",
                  "AWAITING_PROCUREMENT",
                  "APPROVED",
                  "REJECTED",
                  "LINKED",
                ].map((v) => (
                  <option key={v} value={v}>
                    {label(v)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Exception
              <select
                value={filters.exception}
                onChange={(e) => update("exception", e.target.value)}
              >
                <option value="">All exception types</option>
                {[
                  "PO_REFERENCE_MISSING",
                  "PO_BALANCE_EXCEEDED",
                  "UNAUTHORIZED_CHARGE",
                  "DUPLICATE_INVOICE",
                  "EXACT_DOCUMENT_DUPLICATE",
                  "POSSIBLE_INVOICE_REVISION",
                  "VENDOR_STATUS",
                  "NON_PO_MANAGER_AUTHORIZATION",
                  "NON_PO_AUTHORIZATION_CURRENT",
                  "TOTAL_ARITHMETIC",
                  "SUPPORTED_CURRENCY",
                ].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
            <label>
              From
              <input
                type="date"
                aria-label="Invoice date from"
                value={filters.date_from}
                onChange={(e) => update("date_from", e.target.value)}
              />
            </label>
            <label>
              To
              <input
                type="date"
                aria-label="Invoice date to"
                min={filters.date_from}
                value={filters.date_to}
                onChange={(e) => update("date_to", e.target.value)}
              />
            </label>
            <label>
              Minimum USD
              <input
                inputMode="decimal"
                aria-label="Minimum invoice amount"
                value={filters.min_amount}
                placeholder="0.00"
                onChange={(e) => update("min_amount", e.target.value)}
              />
            </label>
            <label>
              Maximum USD
              <input
                inputMode="decimal"
                aria-label="Maximum invoice amount"
                value={filters.max_amount}
                placeholder="Any amount"
                onChange={(e) => update("max_amount", e.target.value)}
              />
            </label>
            <label>
              Sort
              <select
                value={filters.sort}
                onChange={(e) => update("sort", e.target.value)}
              >
                {["date", "amount", "status", "supplier"].map((v) => (
                  <option key={v} value={v}>
                    {label(v)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Order
              <select
                value={filters.order}
                onChange={(e) => update("order", e.target.value)}
              >
                <option value="desc">Descending</option>
                <option value="asc">Ascending</option>
              </select>
            </label>
          </div>
        </form>
        <ErrorBox error={error || query.error} />
        {query.data ? (
          <>
            <div className="batch-table-select">
              <label>
                <input
                  type="checkbox"
                  aria-label="Select current page PDFs"
                  checked={
                    query.data.items.some((i) => i.document_id) &&
                    query.data.items
                      .filter((i) => i.document_id)
                      .every((i) => selected.has(i.id))
                  }
                  onChange={(e) => {
                    const checked = e.target.checked;
                    setSelected((old) => {
                      const next = new Set(old);
                      query.data?.items
                        .filter((i) => i.document_id)
                        .forEach((i) =>
                          checked ? next.add(i.id) : next.delete(i.id),
                        );
                      return next;
                    });
                  }}
                />
                Select page PDFs ({selected.size} selected)
              </label>
              <button
                className="button secondary"
                disabled={!selected.size || selected.size > 50}
                onClick={() =>
                  exportFile("/documents/zip", "freightpay-invoices.zip", {
                    invoice_ids: [...selected],
                  })
                }
              >
                <Download size={15} />
                Download selected ZIP
              </button>
            </div>
            <InvoiceTable
              items={query.data.items}
              selected={selected}
              onToggle={toggle}
            />
            <Pagination
              offset={offset}
              total={query.data.total}
              onChange={setOffset}
            />
          </>
        ) : (
          <Loading />
        )}
      </Panel>
    </>
  );
}
