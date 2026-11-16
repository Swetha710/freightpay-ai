import { useState } from "react";
import { Link, NavLink, Routes, Route, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  LayoutDashboard,
  UploadCloud,
  FileText,
  FolderOpen,
  GitBranch,
  Settings2,
  Play,
  Truck,
  ChevronDown,
  ShieldCheck,
  LogOut,
  AlertTriangle,
  ExternalLink,
  ArrowRight,
} from "lucide-react";
import { api } from "./api";
import type { Health } from "./types";
import { ErrorBox, Empty } from "./components";
import { Overview, Process, Queue, RunPage, History } from "./pages/operations";
import { PurchaseOrders, Policies, Demo } from "./pages/workspace";
import InvoiceDetail from "./pages/InvoiceDetail";
const nav = [
  ["/", "Overview", LayoutDashboard],
  ["/process", "Process invoice", UploadCloud],
  ["/invoices", "Invoice queue", FileText],
  ["/purchase-orders", "Purchase orders", FolderOpen],
  ["/runs", "Workflow history", GitBranch],
  ["/policies", "Policies", Settings2],
  ["/demo", "Demo center", Play],
] as const;
export default function App() {
  const [demoRole, setDemoRole] = useState(
    sessionStorage.getItem("freightpay_role") || "ANALYST",
  );
  const [unlocked, setUnlocked] = useState(
    !!sessionStorage.getItem("freightpay_token"),
  );
  const [token, setToken] = useState("");
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/health"),
    staleTime: 10000,
  });
  const location = useLocation();
  const activeName =
    nav.find(([path]) =>
      path === "/"
        ? location.pathname === "/"
        : location.pathname.startsWith(path),
    )?.[1] || "Workspace";
  if (health.data?.protected && !unlocked)
    return (
      <div className="login">
        <div className="login-card">
          <div className="brand">
            <Truck size={28} />
            <span>
              FreightPay <b>AI</b>
            </span>
          </div>
          <h1>Welcome to your workspace.</h1>
          <p>Enter the access token configured by your demo administrator.</p>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              sessionStorage.setItem("freightpay_token", token);
              try {
                await api("/policies");
                setUnlocked(true);
              } catch {
                sessionStorage.removeItem("freightpay_token");
                setToken("");
              }
            }}
          >
            <label>
              Workspace access token
              <input
                type="password"
                autoComplete="current-password"
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
            </label>
            <button className="button full">
              Open workspace <ArrowRight size={16} />
            </button>
          </form>
        </div>
      </div>
    );
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link className="brand" to="/">
          <span className="brand-mark">
            <Truck size={22} />
          </span>
          <span>
            FreightPay <b>AI</b>
          </span>
        </Link>
        <div className="workspace-switch">
          <span className="workspace-avatar">US</span>
          <span>
            <strong>US Logistics</strong>
            <small>Demo workspace</small>
          </span>
          <ChevronDown size={15} />
        </div>
        <div className="nav-label">WORKSPACE</div>
        <nav>
          {nav.map(([path, name, Icon]) => (
            <NavLink to={path} aria-label={name} key={path} end={path === "/"}>
              <Icon size={18} />
              <span>{name}</span>
              {path === "/demo" && (
                <span className="nav-new" aria-hidden="true">
                  6
                </span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="trust-card">
            <ShieldCheck size={21} />
            <strong>Designed for human oversight</strong>
            <p>
              Trusted controls.
              <br />
              Traceable decisions.
            </p>
          </div>
          <div className="analyst">
            <span className="analyst-avatar">DA</span>
            <span>
              <strong>
                {demoRole === "MANAGER" ? "Demo manager" : "Demo analyst"}
              </strong>
              <small>Accounts payable</small>
            </span>
            {unlocked && (
              <button
                title="Sign out"
                onClick={() => {
                  sessionStorage.removeItem("freightpay_token");
                  setUnlocked(false);
                }}
              >
                <LogOut size={15} />
              </button>
            )}
          </div>
        </div>
      </aside>
      <main>
        <header className="topbar">
          <div className="breadcrumbs">
            Workspace <span>/</span>
            <strong>{activeName}</strong>
          </div>
          <div className="topbar-right">
            <select
              className="role-selector"
              aria-label="Demo role"
              value={demoRole}
              onChange={(e) => {
                setDemoRole(e.target.value);
                sessionStorage.setItem("freightpay_role", e.target.value);
                window.dispatchEvent(new Event("freightpay-role"));
              }}
            >
              <option value="ANALYST">Simulated analyst</option>
              <option value="MANAGER">Simulated manager</option>
            </select>
            <span className="synthetic-tag">SYNTHETIC DATA</span>
            <span className="top-divider" />
            <span className="health-status">
              <i
                className={
                  health.data?.ai_configured ? "live-dot" : "warning-dot"
                }
              />
              {health.data?.ai_configured
                ? "AI connected"
                : "AI setup required"}
            </span>
            <span className="avatar">DA</span>
          </div>
        </header>
        <div className="content">
          {health.data && !health.data.ai_configured && (
            <div className="configuration-banner">
              <AlertTriangle size={16} />
              <span>
                Set <code>GEMINI_API_KEY</code> in your server's{" "}
                <code>.env</code> to process invoices. Procurement records and
                history are available.
              </span>
              <Link to="/demo">
                Explore demo <ExternalLink size={13} />
              </Link>
            </div>
          )}
          <ErrorBox error={health.error} />
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/process" element={<Process />} />
            <Route path="/invoices" element={<Queue />} />
            <Route path="/invoices/:id" element={<InvoiceDetail />} />
            <Route path="/purchase-orders" element={<PurchaseOrders />} />
            <Route path="/purchase-orders/:id" element={<PurchaseOrders />} />
            <Route path="/runs" element={<History />} />
            <Route path="/runs/:id" element={<RunPage />} />
            <Route path="/policies" element={<Policies />} />
            <Route path="/demo" element={<Demo />} />
            <Route
              path="*"
              element={
                <Empty title="Page not found">
                  <Link to="/">Return to overview</Link>
                </Empty>
              }
            />
          </Routes>
          <footer>
            FreightPay AI{" "}
            <span>
              Intelligent invoice processing. Trusted financial decisions.
            </span>
            <span>Interview demo &middot; Synthetic data only</span>
          </footer>
        </div>
      </main>
    </div>
  );
}
