import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { AlertTriangle, ChevronLeft, ChevronRight, Loader2, X, CheckCircle2, Info } from "lucide-react";

/* ---------------------------------------------------------------- primitives */
export function Card({
  title,
  subtitle,
  actions,
  children,
  className = "",
  padded = true,
}: {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  padded?: boolean;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-head">
          <div>
            {title && <h2 className="card-title">{title}</h2>}
            {subtitle && <p className="card-subtitle">{subtitle}</p>}
          </div>
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      <div className={padded ? "card-body" : ""}>{children}</div>
    </section>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "default",
  icon,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  tone?: "default" | "green" | "amber" | "red" | "blue" | "violet";
  icon?: React.ReactNode;
}) {
  return (
    <div className={`stat stat-${tone}`}>
      <div className="stat-top">
        <span className="stat-label">{label}</span>
        {icon && <span className="stat-icon">{icon}</span>}
      </div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export function Badge({ status, children, className }: { status?: string | null; children?: React.ReactNode; className?: string }) {
  const cls =
    className ||
    (status
      ? statusClass(status)
      : "badge badge-grey");
  return <span className={cls}>{children ?? titleCase(status)}</span>;
}

export function Button({
  children,
  variant = "default",
  size = "md",
  loading,
  icon,
  className = "",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "primary" | "success" | "danger" | "ghost" | "warning";
  size?: "sm" | "md";
  loading?: boolean;
  icon?: React.ReactNode;
}) {
  return (
    <button
      {...props}
      disabled={props.disabled || loading}
      className={`btn btn-${variant} btn-${size} ${className}`}
    >
      {loading ? <Loader2 size={15} className="spin" /> : icon}
      {children}
    </button>
  );
}

export function IconButton({
  title,
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { title: string }) {
  return (
    <button {...props} title={title} className={`icon-btn ${props.className || ""}`}>
      {children}
    </button>
  );
}

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`input ${props.className || ""}`} />;
}

export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={`input textarea ${props.className || ""}`} />;
}

export function Select({
  children,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`input select ${props.className || ""}`}>{children}</select>;
}

export function Field({
  label,
  hint,
  children,
  className = "",
}: {
  label: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <label className={`field ${className}`}>
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  hint?: string;
  disabled?: boolean;
}) {
  return (
    <div className="toggle-row">
      <div>
        <div className="toggle-label">{label}</div>
        {hint && <div className="field-hint">{hint}</div>}
      </div>
      <button
        type="button"
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`toggle ${checked ? "on" : ""}`}
        aria-pressed={checked}
      >
        <span className="toggle-knob" />
      </button>
    </div>
  );
}

export function Progress({ value, tone = "blue", label }: { value: number; tone?: string; label?: string }) {
  return (
    <div className="progress-wrap">
      <div className="progress">
        <div className={`progress-fill tone-${tone}`} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
      </div>
      {label && <span className="progress-label">{label}</span>}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="spinner">
      <Loader2 className="spin" size={22} />
      {label && <span>{label}</span>}
    </div>
  );
}

export function EmptyState({
  title,
  message,
  action,
  icon,
}: {
  title: string;
  message?: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon || <Info size={22} />}</div>
      <h3>{title}</h3>
      {message && <p>{message}</p>}
      {action}
    </div>
  );
}

export function ErrorBox({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="error-box">
      <AlertTriangle size={18} />
      <div>
        <strong>Something went wrong</strong>
        <p>{message}</p>
      </div>
      {retry && <Button size="sm" onClick={retry}>Retry</Button>}
    </div>
  );
}

/* --------------------------------------------------------------------- table */
export interface Column<T> {
  key: string;
  header: React.ReactNode;
  width?: string;
  align?: "left" | "right" | "center";
  render?: (row: T) => React.ReactNode;
  className?: string;
}

export function DataTable<T extends { [key: string]: any }>({
  columns,
  rows,
  empty,
  loading,
  rowKey,
  onRowClick,
  compact,
}: {
  columns: Column<T>[];
  rows: T[];
  empty?: React.ReactNode;
  loading?: boolean;
  rowKey?: (row: T, index: number) => string | number;
  onRowClick?: (row: T) => void;
  compact?: boolean;
}) {
  if (loading && rows.length === 0) return <Spinner label="Loading records…" />;
  if (!loading && rows.length === 0) {
    return <>{empty || <EmptyState title="No records found" message="Try changing the filters or importing evidence." />}</>;
  }
  return (
    <div className="table-wrap">
      <table className={`table ${compact ? "compact" : ""}`}>
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.key}
                style={{ width: column.width, textAlign: column.align || "left" }}
                className={column.className}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={rowKey ? rowKey(row, index) : row.id ?? index}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={onRowClick ? "clickable" : ""}
            >
              {columns.map((column) => (
                <td
                  key={column.key}
                  style={{ textAlign: column.align || "left" }}
                  className={column.className}
                >
                  {column.render ? column.render(row) : row[column.key] ?? "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pagination({
  page,
  pages,
  total,
  size,
  onPage,
  onSize,
}: {
  page: number;
  pages: number;
  total: number;
  size: number;
  onPage: (page: number) => void;
  onSize?: (size: number) => void;
}) {
  return (
    <div className="pagination">
      <span className="muted">
        {total.toLocaleString()} record{total === 1 ? "" : "s"}
        {size && total > 0 ? ` · page ${page} of ${pages}` : ""}
      </span>
      <div className="pagination-controls">
        {onSize && (
          <Select value={size} onChange={(event) => onSize(Number(event.target.value))} className="size-select">
            {[25, 50, 100, 200].map((option) => (
              <option key={option} value={option}>{option} / page</option>
            ))}
          </Select>
        )}
        <Button size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)} icon={<ChevronLeft size={14} />}>
          Prev
        </Button>
        <Button size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next <ChevronRight size={14} />
        </Button>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------- overlays */
export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  width = 720,
}: {
  open: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  width?: number;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="overlay" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal" style={{ maxWidth: width }}>
        <header className="modal-head">
          <h2>{title}</h2>
          <IconButton title="Close" onClick={onClose}><X size={18} /></IconButton>
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="modal-foot">{footer}</footer>}
      </div>
    </div>
  );
}

export function Drawer({
  open,
  onClose,
  title,
  children,
  width = 620,
}: {
  open: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  children: React.ReactNode;
  width?: number;
}) {
  if (!open) return null;
  return (
    <div className="overlay" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="drawer" style={{ width }}>
        <header className="modal-head">
          <h2>{title}</h2>
          <IconButton title="Close" onClick={onClose}><X size={18} /></IconButton>
        </header>
        <div className="drawer-body">{children}</div>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------- toasts */
type Toast = { id: number; kind: "success" | "error" | "info"; message: string };
const ToastContext = createContext<{ push: (kind: Toast["kind"], message: string) => void }>({
  push: () => {},
});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((kind: Toast["kind"], message: string) => {
    const id = Date.now() + Math.random();
    setToasts((current) => [...current, { id, kind, message }]);
    window.setTimeout(() => {
      setToasts((current) => current.filter((toast) => toast.id !== id));
    }, 4600);
  }, []);
  return (
    <ToastContext.Provider value={{ push }}>
      {children}
      <div className="toasts">
        {toasts.map((toast) => (
          <div key={toast.id} className={`toast toast-${toast.kind}`}>
            {toast.kind === "success" ? <CheckCircle2 size={16} /> : toast.kind === "error" ? <AlertTriangle size={16} /> : <Info size={16} />}
            <span>{toast.message}</span>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}

/* --------------------------------------------------------------------- misc */
export function Tabs({
  tabs,
  value,
  onChange,
}: {
  tabs: { key: string; label: React.ReactNode; count?: number }[];
  value: string;
  onChange: (key: string) => void;
}) {
  return (
    <div className="tabs">
      {tabs.map((tab) => (
        <button
          key={tab.key}
          className={`tab ${value === tab.key ? "active" : ""}`}
          onClick={() => onChange(tab.key)}
        >
          {tab.label}
          {tab.count !== undefined && <span className="tab-count">{tab.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function DefinitionList({ items }: { items: { label: string; value: React.ReactNode }[] }) {
  return (
    <dl className="def-list">
      {items.map((item) => (
        <div key={item.label} className="def-row">
          <dt>{item.label}</dt>
          <dd>{item.value ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

export function CodeBlock({ children }: { children: React.ReactNode }) {
  return <pre className="code-block">{children}</pre>;
}

function statusClass(status: string) {
  switch (status.toLowerCase()) {
    case "verified":
    case "completed":
    case "processed":
    case "resolved":
    case "approved":
    case "done":
      return "badge badge-green";
    case "unverified":
    case "pending":
    case "proposed":
    case "queued":
    case "importing":
    case "processing":
      return "badge badge-amber";
    case "disputed":
    case "open":
      return "badge badge-orange";
    case "rejected":
    case "failed":
    case "corrupted":
    case "unsupported":
      return "badge badge-red";
    default:
      return "badge badge-grey";
  }
}

function titleCase(value: string) {
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
