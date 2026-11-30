import React, { useEffect, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, ArrowLeftRight, BadgeCheck, BookOpen, Boxes, Building2, CircleDollarSign,
  FileSpreadsheet, Images, LayoutDashboard, Menu, MessagesSquare, PackageSearch,
  Search, Settings as SettingsIcon, ShieldCheck, Smartphone, Truck, UploadCloud, Users, X, BellRing,
} from "lucide-react";
import { useApiGet, usePolling } from "../lib/hooks";
import { Badge } from "./ui";

const NAV = [
  {
    label: "Overview",
    items: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
      { to: "/evidence", label: "Evidence Explorer", icon: Images },
      { to: "/verification", label: "Verification Workbench", icon: BadgeCheck },
    ],
  },
  {
    label: "Ingest & Process",
    items: [
      { to: "/imports", label: "Import Manager", icon: UploadCloud },
      { to: "/processing", label: "Processing Centre", icon: Activity },
    ],
  },
  {
    label: "Business Records",
    items: [
      { to: "/sales", label: "Sales", icon: CircleDollarSign },
      { to: "/purchases", label: "Purchases", icon: Truck },
      { to: "/transactions", label: "Transactions", icon: ArrowLeftRight },
      { to: "/inventory", label: "Inventory", icon: Boxes },
      { to: "/imei", label: "IMEI Register", icon: Smartphone },
      { to: "/customers", label: "Customers", icon: Users },
      { to: "/suppliers", label: "Suppliers", icon: Building2 },
      { to: "/products", label: "Products", icon: PackageSearch },
      { to: "/conversations", label: "Conversations", icon: MessagesSquare },
    ],
  },
  {
    label: "Trust & Reconciliation",
    items: [
      { to: "/reconciliation", label: "Reconciliation", icon: ShieldCheck },
      { to: "/discrepancies", label: "Discrepancies", icon: BellRing },
    ],
  },
  {
    label: "Output & System",
    items: [
      { to: "/exports", label: "Reports & Exports", icon: FileSpreadsheet },
      { to: "/search", label: "Global Search", icon: Search },
      { to: "/backups", label: "Backups", icon: ShieldCheck },
      { to: "/settings", label: "Settings & System", icon: SettingsIcon },
      { to: "/help", label: "How It Works", icon: BookOpen },
    ],
  },
];

export default function Layout({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const navigate = useNavigate();
  const location = useLocation();
  const { data: health } = useApiGet<any>("/api/health");
  const { data: processing, reload } = useApiGet<any>("/api/processing/status");
  usePolling(reload, 6000, true);

  useEffect(() => {
    setOpen(false);
  }, [location.pathname]);

  const worker = processing || {};
  const total = worker.evidence_total || 0;
  const processed = worker.evidence_processed || 0;

  const submitSearch = (event: React.FormEvent) => {
    event.preventDefault();
    if (term.trim()) navigate(`/search?q=${encodeURIComponent(term.trim())}`);
  };

  return (
    <div className="shell">
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">BPI</div>
          <div className="brand-text">
            <strong>Business Proof</strong>
            <span>Intelligence</span>
          </div>
          <button className="sidebar-close" onClick={() => setOpen(false)} aria-label="Close menu">
            <X size={18} />
          </button>
        </div>

        <nav className="nav">
          {NAV.map((group) => (
            <div key={group.label} className="nav-group">
              <div className="nav-label">{group.label}</div>
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
                >
                  <item.icon size={17} />
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="local-pill">
            <span className={`dot ${health?.status === "ok" ? "dot-green" : "dot-red"}`} />
            Local-first · {health?.version || "…"}
          </div>
          <div className="mini-progress">
            <span>{processed.toLocaleString()} / {total.toLocaleString()} processed</span>
            <div className="progress">
              <div className="progress-fill tone-blue" style={{ width: `${total ? (processed / total) * 100 : 0}%` }} />
            </div>
          </div>
        </div>
      </aside>

      {open && <div className="sidebar-scrim" onClick={() => setOpen(false)} />}

      <div className="main">
        <header className="topbar">
          <button className="menu-btn" onClick={() => setOpen(true)} aria-label="Open menu">
            <Menu size={20} />
          </button>
          <form className="global-search" onSubmit={submitSearch}>
            <Search size={16} />
            <input
              value={term}
              onChange={(event) => setTerm(event.target.value)}
              placeholder="Search proof IDs, invoices, IMEIs, customers, OCR text…"
            />
            <kbd>Enter</kbd>
          </form>
          <div className="topbar-right">
            <NavLink to="/verification" className="worker-pill" title="Open verification workbench">
              <span className={`dot ${worker.running ? (worker.paused ? "dot-amber" : "dot-green") : "dot-grey"}`} />
              {worker.running ? (worker.paused ? "Worker paused" : worker.current_proof_id ? `OCR ${worker.current_proof_id}` : "Worker ready") : "Worker stopped"}
            </NavLink>
            <Badge status={health?.status === "ok" ? "verified" : "failed"}>
              {health?.status === "ok" ? "System healthy" : "Checking…"}
            </Badge>
          </div>
        </header>

        <main className="content">{children}</main>
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
}: {
  title: string;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  eyebrow?: string;
}) {
  return (
    <div className="page-head">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}
