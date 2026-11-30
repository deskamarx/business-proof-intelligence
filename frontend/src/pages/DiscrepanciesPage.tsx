import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, EyeOff, Filter, RefreshCw, ShieldAlert, XCircle,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Field, Modal, Pagination,
  Select, Spinner, Textarea, useToast,
} from "../components/ui";
import { api } from "../lib/api";
import { buildQuery, useApiGet } from "../lib/hooks";
import { dateTime } from "../lib/format";

const SEVERITY_TONE: Record<string, string> = {
  critical: "badge badge-red",
  high: "badge badge-red",
  medium: "badge badge-orange",
  low: "badge badge-grey",
};

export default function DiscrepanciesPage() {
  const toast = useToast();
  const [status, setStatus] = useState("open");
  const [severity, setSeverity] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<any>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const path = useMemo(
    () => "/api/verification/discrepancies" + buildQuery({ status, severity, page, size: 50 }),
    [status, severity, page],
  );
  const { data, loading, error, reload } = useApiGet<any>(path, [status, severity, page]);

  const resolve = async (nextStatus: "resolved" | "ignored") => {
    if (!selected) return;
    setBusy(true);
    try {
      await api.patch(`/api/verification/discrepancies/${selected.id}`, {
        status: nextStatus,
        notes: note || null,
      });
      toast.push("success", nextStatus === "resolved" ? "Discrepancy resolved" : "Discrepancy ignored");
      setSelected(null);
      setNote("");
      reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Discrepancies"
        eyebrow="Nothing reconciled by assumption"
        subtitle="Duplicate payments, IMEI conflicts, checksum failures and extraction anomalies. Every flag is reviewable."
        actions={<Button size="sm" icon={<RefreshCw size={14} />} onClick={reload}>Refresh</Button>}
      />

      <Card padded={false}>
        <div className="toolbar">
          <div className="toolbar-title"><ShieldAlert size={16} /> Discrepancy queue</div>
          <Select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
            <option value="open">Open</option>
            <option value="resolved">Resolved</option>
            <option value="ignored">Ignored</option>
            <option value="all">All statuses</option>
          </Select>
          <Select value={severity} onChange={(event) => { setSeverity(event.target.value); setPage(1); }}>
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </Select>
        </div>

        {error && <div className="pad"><ErrorBox message={error} retry={reload} /></div>}
        {loading && !data ? <Spinner label="Loading discrepancies…" /> : (
          <DataTable
            rows={data?.items || []}
            onRowClick={(row) => { setSelected(row); setNote(row.details?.resolution_note || ""); }}
            columns={[
              { key: "code", header: "Flag", width: "150px", render: (row) => <span className="mono">{row.code}</span> },
              { key: "severity", header: "Severity", width: "100px", render: (row) => (
                <span className={SEVERITY_TONE[row.severity] || "badge badge-grey"}>{row.severity}</span>
              ) },
              { key: "type", header: "Type", render: (row) => <span className="badge badge-blue">{row.type.replace(/_/g, " ")}</span> },
              { key: "description", header: "Description", render: (row) => <span title={row.description}>{row.description}</span> },
              { key: "evidence", header: "Evidence", render: (row) => row.evidence ? (
                <Link to={`/evidence/${row.evidence.id}`} className="proof-link" onClick={(event) => event.stopPropagation()}>
                  {row.evidence.proof_id}
                </Link>
              ) : <span className="muted">—</span> },
              { key: "status", header: "Status", render: (row) => <Badge status={row.status} /> },
              { key: "created", header: "Detected", render: (row) => dateTime(row.created_at) },
            ]}
            empty={
              <EmptyState
                icon={<CheckCircle2 size={22} />}
                title="No discrepancies"
                message="Run reconciliation after processing evidence. Duplicate payments, checksum failures and IMEI conflicts will appear here."
              />
            }
          />
        )}
        <Pagination page={data?.page || 1} pages={data?.pages || 1} total={data?.total || 0} size={50} onPage={setPage} />
      </Card>

      <Modal open={selected !== null} onClose={() => setSelected(null)} width={640}
        title={selected ? `${selected.code} · ${selected.type.replace(/_/g, " ")}` : "Discrepancy"}
        footer={selected?.status === "open" ? (
          <>
            <Button variant="ghost" onClick={() => setSelected(null)}>Cancel</Button>
            <Button variant="default" loading={busy} icon={<EyeOff size={14} />} onClick={() => resolve("ignored")}>Ignore</Button>
            <Button variant="success" loading={busy} icon={<CheckCircle2 size={14} />} onClick={() => resolve("resolved")}>Resolve</Button>
          </>
        ) : <Button variant="ghost" onClick={() => setSelected(null)}>Close</Button>}>
        {selected && (
          <div className="stack">
            <div className="detail-callout">
              <AlertTriangle size={18} />
              <div>
                <strong>{selected.severity.toUpperCase()} severity</strong>
                <p>{selected.description}</p>
              </div>
            </div>
            <div className="kv-chips">
              <span className="chip"><b>Status</b> {selected.status}</span>
              <span className="chip"><b>Detected</b> {dateTime(selected.created_at)}</span>
              {selected.record_type && <span className="chip"><b>Record</b> {selected.record_type} #{selected.record_id}</span>}
              {selected.evidence && <span className="chip"><b>Proof</b> {selected.evidence.proof_id}</span>}
            </div>
            {selected.details && Object.keys(selected.details).length > 0 && (
              <div>
                <h4 className="section-title">Details</h4>
                <pre className="code-block">{JSON.stringify(selected.details, null, 2)}</pre>
              </div>
            )}
            {selected.status === "open" && (
              <Field label="Resolution note (saved to the audit log)">
                <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)}
                  placeholder="Explain what you checked and why this flag is resolved or ignored." />
              </Field>
            )}
            {selected.evidence && (
              <Link to={`/evidence/${selected.evidence.id}`} className="text-link" onClick={() => setSelected(null)}>
                Open source evidence {selected.evidence.proof_id} →
              </Link>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}
