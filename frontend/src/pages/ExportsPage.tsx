import React, { useState } from "react";
import {
  CheckCircle2, Download, FileSpreadsheet, Loader2, RefreshCw, Sparkles,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Field, Input, Modal,
  Spinner, useToast,
} from "../components/ui";
import { api } from "../lib/api";
import { useApiGet } from "../lib/hooks";
import { bytes, dateTime, timeAgo } from "../lib/format";

const SHEETS = [
  "Sales Register", "Purchase Register", "Transaction Ledger", "Inventory Master",
  "IMEI Register", "Customer Database", "Supplier Database", "Product Catalogue",
  "Conversation Records", "Outstanding Balances", "Duplicate Records", "Discrepancy Report",
  "Reconciliation Results", "Verification Queue", "Evidence Index",
  "Processing Statistics", "Audit Trail", "Export Manifest",
];

export default function ExportsPage() {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [filename, setFilename] = useState("");
  const [busy, setBusy] = useState(false);
  const { data, loading, error, reload } = useApiGet<any>("/api/exports");
  const items = data?.items || [];

  const generate = async () => {
    setBusy(true);
    try {
      const result = await api.post("/api/exports", { filename: filename.trim() || null });
      toast.push("success", `Workbook generated: ${result.filename}`);
      setOpen(false);
      setFilename("");
      reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  const latest = items.find((item: any) => item.status === "completed");

  return (
    <div>
      <PageHeader
        eyebrow="Audit-ready output"
        title="Reports & Exports"
        subtitle="A professional 19-tab Excel workbook: the 17 required worksheets, plus a Product Catalogue and an Audit Trail."
        actions={
          <>
            <Button size="sm" icon={<RefreshCw size={14} />} onClick={reload}>Refresh</Button>
            <Button size="sm" variant="primary" icon={<FileSpreadsheet size={15} />} onClick={() => setOpen(true)}>Generate workbook</Button>
          </>
        }
      />

      <div className="grid-2">
        <Card title="Workbook contents" subtitle="Sheets generated from the local database">
          <div className="sheet-grid">
            {["Executive Dashboard", ...SHEETS].map((sheet) => (
              <div key={sheet} className="sheet-row">
                <CheckCircle2 size={14} />
                <span>{sheet}</span>
              </div>
            ))}
          </div>
          <p className="muted small">
            Long sheets are continued on numbered pages so no row is ever dropped. Monetary cells are real
            numbers with currency formatting; Proof ID cells link back to the evidence viewer.
          </p>
        </Card>

        <Card title="Export guarantees" subtitle="What the workbook does and does not claim">
          <ul className="check-list">
            <li>Each row links to at least one Proof ID or is explicitly marked auto-extracted.</li>
            <li>Verified and provisional values are in separate columns — never merged.</li>
            <li>Original OCR text stays unchanged; corrections live beside it, not over it.</li>
            <li>The manifest records row counts, sheet split pages and generation time.</li>
            <li>The audit trail sheet records every human decision in the workbook itself.</li>
            <li>No cloud service is contacted to build the workbook.</li>
          </ul>
          {latest && (
            <div className="export-latest">
              <Sparkles size={16} />
              <div>
                <strong>Latest: {latest.filename}</strong>
                <p className="muted small">{dateTime(latest.created_at)} · {bytes(latest.size_bytes)}</p>
              </div>
              <a href={latest.download_url} className="btn btn-primary btn-sm"><Download size={14} /> Download</a>
            </div>
          )}
        </Card>
      </div>

      <Card title="Export history" subtitle="Workbooks generated on this computer" padded={false}>
        {error && <div className="pad"><ErrorBox message={error} retry={reload} /></div>}
        {loading && !data ? <Spinner label="Loading exports…" /> : (
          <DataTable
            rows={items}
            rowKey={(row) => row.id}
            columns={[
              { key: "filename", header: "Workbook", render: (row) => <span className="mono">{row.filename}</span> },
              { key: "status", header: "Status", render: (row) => <Badge status={row.status === "completed" ? "completed" : row.status} /> },
              { key: "size", header: "Size", align: "right", render: (row) => bytes(row.size_bytes) },
              { key: "sheets", header: "Sheets", align: "right", render: (row) => row.sheet_counts ? Object.keys(row.sheet_counts).length : "—" },
              { key: "rows", header: "Records", align: "right", render: (row) => {
                if (!row.record_counts) return "—";
                return Object.values(row.record_counts).reduce((sum: number, value: any) => sum + Number(value || 0), 0).toLocaleString();
              } },
              { key: "created", header: "Generated", render: (row) => timeAgo(row.created_at) },
              { key: "download", header: "", width: "130px", render: (row) => row.status === "completed" ? (
                <a className="btn btn-default btn-sm" href={row.download_url}><Download size={14} /> Download</a>
              ) : row.status === "failed" ? (
                <span className="danger-text small">{row.error}</span>
              ) : (
                <Loader2 size={15} className="spin muted" />
              ) },
            ]}
            empty={
              <EmptyState
                icon={<FileSpreadsheet size={22} />}
                title="No workbooks yet"
                message="Generate the first workbook after importing and verifying evidence."
                action={<Button variant="primary" icon={<FileSpreadsheet size={15} />} onClick={() => setOpen(true)}>Generate workbook</Button>}
              />
            }
          />
        )}
      </Card>

      <Modal open={open} onClose={() => setOpen(false)} title="Generate Excel workbook" width={560}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" loading={busy} icon={<FileSpreadsheet size={15} />} onClick={generate}>Generate</Button>
          </>
        }>
        <p className="muted">
          The workbook is written locally under the exports folder. On large vaults this can take a few
          seconds; the button stays busy until every sheet is saved.
        </p>
        <Field label="Filename (optional)" hint="Leave blank for a timestamped filename.">
          <Input value={filename} onChange={(event) => setFilename(event.target.value)} placeholder="BPI_business_proofs.xlsx" />
        </Field>
        <div className="info-panel">
          <strong>19 tabs — 17 required worksheets plus two extras</strong>
          <p>Sales, purchases, transactions, inventory, IMEI, customers, suppliers, conversations, balances, duplicates, discrepancies, reconciliation, verification queue, evidence index, processing statistics, the executive dashboard and the export manifest — plus a Product Catalogue and an Audit Trail.</p>
        </div>
      </Modal>
    </div>
  );
}
