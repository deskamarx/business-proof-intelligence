import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Download, Filter, Plus, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { PageHeader } from "../components/Layout";
import RecordDrawer from "../components/RecordDrawer";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Input, Pagination, Select, Spinner,
} from "../components/ui";
import { buildQuery, useApiGet, useDebounced } from "../lib/hooks";
import { date, money, percent, truncate } from "../lib/format";
import { RECORD_CONFIGS } from "../lib/records";
import type { Column } from "../components/ui";

function ProofCell({ proofs }: { proofs: any[] }) {
  if (!proofs || proofs.length === 0) return <span className="muted">—</span>;
  return (
    <Link to={`/evidence/${proofs[0].evidence_id}`} className="proof-link" onClick={(event) => event.stopPropagation()}>
      {proofs[0].proof_id}
      {proofs.length > 1 && <span className="proof-count">+{proofs.length - 1}</span>}
    </Link>
  );
}

export default function RecordsPage({ type }: { type: string }) {
  const config = RECORD_CONFIGS[type];
  const [q, setQ] = useState("");
  const debouncedQ = useDebounced(q, 350);
  const [status, setStatus] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [amountMin, setAmountMin] = useState("");
  const [amountMax, setAmountMax] = useState("");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(50);
  const [selected, setSelected] = useState<number | null>(null);
  const [showFilters, setShowFilters] = useState(false);

  const path = useMemo(
    () =>
      `/api/records/${type}` +
      buildQuery({
        q: debouncedQ, verification_status: status, date_from: dateFrom, date_to: dateTo,
        amount_min: amountMin, amount_max: amountMax, page, size,
      }),
    [type, debouncedQ, status, dateFrom, dateTo, amountMin, amountMax, page, size],
  );
  const { data, loading, error, reload } = useApiGet<any>(path);

  const rows = data?.items || [];
  const hasDate = !!["sales", "purchases", "transactions", "inventory", "conversations"].includes(type);
  const hasAmount = !!["sales", "purchases", "transactions"].includes(type);

  const columns: Column<any>[] = useMemo(() => {
    const common: Column<any>[] = [
      { key: "code", header: "Record", width: "130px", render: (row) => <span className="mono">{row.code}</span> },
    ];
    if (type === "sales") {
      return [
        ...common,
        { key: "date", header: "Date", render: (row) => date(row.date), width: "105px" },
        { key: "invoice", header: "Invoice", render: (row) => row.invoice_number || "—" },
        { key: "customer", header: "Customer", render: (row) => truncate(row.customer_name, 26) },
        { key: "product", header: "Product", render: (row) => truncate(row.product || row.model, 28) },
        { key: "total", header: "Total", align: "right", render: (row) => <strong>{money(row.total_minor, row.currency)}</strong> },
        { key: "payment", header: "Payment", render: (row) => <Badge status={row.payment_status} /> },
        { key: "verification", header: "Verification", render: (row) => <Badge status={row.verification_status} /> },
        { key: "confidence", header: "Conf.", align: "right", render: (row) => percent(row.confidence, 0) },
        { key: "proof", header: "Proof", render: (row) => <ProofCell proofs={row.proofs} /> },
      ];
    }
    if (type === "purchases") {
      return [
        ...common,
        { key: "date", header: "Date", render: (row) => date(row.date), width: "105px" },
        { key: "invoice", header: "Invoice", render: (row) => row.invoice_number || "—" },
        { key: "supplier", header: "Supplier", render: (row) => truncate(row.supplier_name, 26) },
        { key: "product", header: "Product", render: (row) => truncate(row.product || row.model, 28) },
        { key: "qty", header: "Qty", align: "right", render: (row) => row.quantity ?? "—" },
        { key: "total", header: "Total", align: "right", render: (row) => <strong>{money(row.total_minor, row.currency)}</strong> },
        { key: "verification", header: "Verification", render: (row) => <Badge status={row.verification_status} /> },
        { key: "proof", header: "Proof", render: (row) => <ProofCell proofs={row.proofs} /> },
      ];
    }
    if (type === "transactions") {
      return [
        ...common,
        { key: "date", header: "Date", render: (row) => date(row.date), width: "105px" },
        { key: "parties", header: "Sender → Receiver", render: (row) => <span>{truncate(row.sender, 18)} → {truncate(row.receiver, 18)}</span> },
        { key: "method", header: "Method", render: (row) => row.method || "—" },
        { key: "reference", header: "Reference", render: (row) => <span className="mono small">{row.reference_number || "—"}</span> },
        { key: "amount", header: "Amount", align: "right", render: (row) => <strong>{money(row.amount_minor, row.currency)}</strong> },
        { key: "direction", header: "Direction", render: (row) => <Badge status={row.direction === "in" ? "verified" : row.direction === "out" ? "proposed" : undefined}>{row.direction}</Badge> },
        { key: "verification", header: "Verification", render: (row) => <Badge status={row.verification_status} /> },
        { key: "proof", header: "Proof", render: (row) => <ProofCell proofs={row.proofs} /> },
      ];
    }
    if (type === "inventory") {
      return [
        ...common,
        { key: "product", header: "Product", render: (row) => truncate(row.product || row.model, 30) },
        { key: "qty", header: "Qty", align: "right", render: (row) => row.quantity ?? "—" },
        { key: "movement", header: "Movement", render: (row) => <Badge status={row.movement_type === "in" ? "verified" : row.movement_type === "out" ? "proposed" : undefined}>{row.movement_type}</Badge> },
        { key: "date", header: "Date", render: (row) => date(row.date) },
        { key: "location", header: "Location", render: (row) => row.stock_location || "—" },
        { key: "verification", header: "Verification", render: (row) => <Badge status={row.verification_status} /> },
        { key: "proof", header: "Proof", render: (row) => <ProofCell proofs={row.proofs} /> },
      ];
    }
    if (type === "imei") {
      return [
        ...common,
        { key: "imei1", header: "IMEI 1", render: (row) => <span className="mono">{row.imei1 || "—"}</span> },
        { key: "imei2", header: "IMEI 2", render: (row) => <span className="mono">{row.imei2 || "—"}</span> },
        { key: "serial", header: "Serial", render: (row) => row.serial_number || "—" },
        { key: "model", header: "Model", render: (row) => row.product_model || "—" },
        { key: "checksum", header: "Checksum", render: (row) => (
          <Badge status={row.checksum_valid === true ? "verified" : row.checksum_valid === false ? "failed" : "unverified"}>
            {row.checksum_valid === true ? "Valid" : row.checksum_valid === false ? "Invalid" : "Not checked"}
          </Badge>
        ) },
        { key: "verification", header: "Verification", render: (row) => <Badge status={row.verification_status} /> },
        { key: "proof", header: "Proof", render: (row) => <ProofCell proofs={row.proofs} /> },
      ];
    }
    if (type === "customers" || type === "suppliers") {
      return [
        ...common,
        { key: "name", header: "Name", render: (row) => <strong>{row.name}</strong> },
        { key: "phone", header: "Phone", render: (row) => <span className="mono">{row.phone || "—"}</span> },
        { key: "address", header: "Address", render: (row) => truncate(row.address, 36) },
        { key: "business", header: "Business ID", render: (row) => row.business_identifier || "—" },
        { key: "verification", header: "Verification", render: (row) => <Badge status={row.verification_status} /> },
        { key: "created", header: "Created", render: (row) => date(row.created_at) },
      ];
    }
    if (type === "conversations") {
      return [
        ...common,
        { key: "platform", header: "Platform", render: (row) => <Badge className="badge badge-blue">{row.platform}</Badge> },
        { key: "started", header: "Started", render: (row) => date(row.started_at) },
        { key: "participants", header: "Participants", render: (row) => truncate((row.participants || []).join(", "), 40) },
        { key: "confidence", header: "Confidence", align: "right", render: (row) => percent(row.confidence, 0) },
        { key: "verification", header: "Verification", render: (row) => <Badge status={row.verification_status} /> },
        { key: "proof", header: "Proof", render: (row) => <ProofCell proofs={row.proofs} /> },
      ];
    }
    return common;
  }, [type]);

  const resetFilters = () => {
    setQ(""); setStatus(""); setDateFrom(""); setDateTo(""); setAmountMin(""); setAmountMax(""); setPage(1);
  };

  return (
    <div>
      <PageHeader
        title={config.title}
        subtitle={config.description}
        actions={
          <>
            <Button icon={<RefreshCw size={15} />} onClick={reload} size="sm">Refresh</Button>
            <Link to="/exports"><Button size="sm" variant="primary" icon={<Download size={15} />}>Excel export</Button></Link>
          </>
        }
      />

      <Card padded={false}>
        <div className="toolbar">
          <div className="search-field">
            <Search size={16} />
            <Input
              value={q}
              onChange={(event) => { setQ(event.target.value); setPage(1); }}
              placeholder={`Search ${config.title.toLowerCase()}…`}
            />
          </div>
          <Select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }} className="filter-select">
            <option value="">All verification states</option>
            <option value="unverified">Unverified</option>
            <option value="verified">Verified</option>
            <option value="disputed">Disputed</option>
            <option value="rejected">Rejected</option>
          </Select>
          {(hasDate || hasAmount) && (
            <Button size="sm" variant={showFilters ? "primary" : "default"} icon={<Filter size={14} />} onClick={() => setShowFilters(!showFilters)}>
              More filters
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={resetFilters}>Clear</Button>
        </div>

        {showFilters && (
          <div className="filter-panel">
            {hasDate && (
              <>
                <label className="field"><span className="field-label">From date</span>
                  <Input type="date" value={dateFrom} onChange={(event) => { setDateFrom(event.target.value); setPage(1); }} />
                </label>
                <label className="field"><span className="field-label">To date</span>
                  <Input type="date" value={dateTo} onChange={(event) => { setDateTo(event.target.value); setPage(1); }} />
                </label>
              </>
            )}
            {hasAmount && (
              <>
                <label className="field"><span className="field-label">Amount min (BDT)</span>
                  <Input type="number" value={amountMin} onChange={(event) => { setAmountMin(event.target.value); setPage(1); }} placeholder="0" />
                </label>
                <label className="field"><span className="field-label">Amount max (BDT)</span>
                  <Input type="number" value={amountMax} onChange={(event) => { setAmountMax(event.target.value); setPage(1); }} placeholder="Any" />
                </label>
              </>
            )}
          </div>
        )}

        {error && <div className="pad"><ErrorBox message={error} retry={reload} /></div>}
        {loading && rows.length === 0 ? (
          <Spinner label="Loading records…" />
        ) : (
          <DataTable
            columns={columns}
            rows={rows}
            onRowClick={(row) => setSelected(row.id)}
            rowKey={(row) => row.id}
            empty={
              <EmptyState
                icon={<ShieldCheck size={22} />}
                title={`No ${config.title.toLowerCase()} yet`}
                message="Import evidence ZIPs, run OCR, and verified records will appear here. Every row links back to its source proof."
                action={<Link to="/imports"><Button variant="primary" icon={<Plus size={15} />}>Import evidence</Button></Link>}
              />
            }
          />
        )}
        <Pagination
          page={data?.page || page}
          pages={data?.pages || 1}
          total={data?.total || 0}
          size={size}
          onPage={setPage}
          onSize={(value) => { setSize(value); setPage(1); }}
        />
      </Card>

      <RecordDrawer
        type={type}
        id={selected}
        open={selected !== null}
        onClose={() => setSelected(null)}
        onChanged={reload}
      />
    </div>
  );
}
