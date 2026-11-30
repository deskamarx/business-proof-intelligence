import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeftRight, BadgeCheck, Landmark, Link2, RefreshCw, Scale, ShieldQuestion, Wallet,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Progress, Spinner, Stat, Tabs, useToast,
} from "../components/ui";
import { api } from "../lib/api";
import { useApiGet } from "../lib/hooks";
import { money, percent, titleCase } from "../lib/format";

export default function ReconciliationPage() {
  const toast = useToast();
  const [tab, setTab] = useState("matches");
  const [matchStatus, setMatchStatus] = useState("proposed");
  const [busy, setBusy] = useState<number | null>(null);
  const [running, setRunning] = useState(false);

  const summary = useApiGet<any>("/api/reconciliation/summary");
  const unmatched = useApiGet<any>("/api/reconciliation/unmatched");
  const customers = useApiGet<any>("/api/reconciliation/customers");
  const suppliers = useApiGet<any>("/api/reconciliation/suppliers");
  const inventory = useApiGet<any>("/api/reconciliation/inventory");
  const matches = useApiGet<any>(`/api/verification/matches?status=${matchStatus}&size=100`, [matchStatus]);

  const runMatching = async () => {
    setRunning(true);
    try {
      const result = await api.post("/api/verification/matches/run", {});
      toast.push("success", `Matching complete: ${result.proposed_matches || 0} proposed, ${result.duplicate_payment_flags || 0} duplicate flags`);
      summary.reload(); matches.reload(); unmatched.reload(); inventory.reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setRunning(false);
    }
  };

  const act = async (match: any, approve: boolean) => {
    setBusy(match.id);
    try {
      await api.post(`/api/verification/matches/${match.id}/${approve ? "approve" : "reject"}`, { notes: null });
      toast.push("success", approve ? "Match approved — payment explicitly confirmed" : "Match rejected");
      matches.reload();
      summary.reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(null);
    }
  };

  const data = summary.data || {};
  const counts = data.matches || {};
  const proposed = counts.proposed || 0;

  return (
    <div>
      <PageHeader
        title="Reconciliation Centre"
        eyebrow="Trust, but verify"
        subtitle="Matches are proposed with visible scores. Nothing is merged, and a payment is marked received only when you approve the match."
        actions={<Button size="sm" variant="primary" icon={<RefreshCw size={14} />} loading={running} onClick={runMatching}>Run matching</Button>}
      />

      <div className="stat-grid">
        <Stat label="Proposed matches" value={proposed.toLocaleString()} hint="Payment ↔ invoice candidates" tone="violet" icon={<Link2 size={18} />} />
        <Stat label="Approved" value={(counts.approved || 0).toLocaleString()} hint="Human-confirmed links" tone="green" icon={<BadgeCheck size={18} />} />
        <Stat label="Receivables confirmed" value={money(data.receivables_verified_minor)} hint={`${money(data.receivables_provisional_minor)} provisional`} tone="blue" icon={<Wallet size={18} />} />
        <Stat label="Payables confirmed" value={money(data.payables_verified_minor)} hint={`${money(data.payables_provisional_minor)} provisional`} tone="amber" icon={<Scale size={18} />} />
      </div>

      <div className="grid-2">
        <Card title="Confirmed vs provisional" subtitle="Verified money is never mixed with extracted claims">
          <div className="split-bars">
            <div>
              <div className="split-head"><span>Receivables</span><strong>{money(data.receivables_verified_minor)}</strong></div>
              <Progress value={100 * ((data.receivables_verified_minor || 0) / Math.max(1, (data.receivables_verified_minor || 0) + (data.receivables_provisional_minor || 0)))} tone="green" />
              <span className="muted small">{money(data.receivables_provisional_minor)} provisional</span>
            </div>
            <div>
              <div className="split-head"><span>Payables</span><strong>{money(data.payables_verified_minor)}</strong></div>
              <Progress value={100 * ((data.payables_verified_minor || 0) / Math.max(1, (data.payables_verified_minor || 0) + (data.payables_provisional_minor || 0)))} tone="amber" />
              <span className="muted small">{money(data.payables_provisional_minor)} provisional</span>
            </div>
          </div>
          <div className="finance-note"><Landmark size={14} /> Transactions identified: {data.transactions?.count || 0} · {money(data.transactions?.total_minor)}</div>
        </Card>
        <Card title="Unmatched summary" subtitle="Records that still need a counterpart">
          <div className="kv-grid">
            <div className="kv-box"><span>Sales without payment</span><strong>{unmatched.data?.unmatched_sales?.length ?? "—"}</strong></div>
            <div className="kv-box"><span>Purchases without payment</span><strong>{unmatched.data?.unmatched_purchases?.length ?? "—"}</strong></div>
            <div className="kv-box"><span>Unapplied transactions</span><strong>{unmatched.data?.unmatched_transactions?.length ?? "—"}</strong></div>
            <div className="kv-box"><span>Open discrepancies</span><strong>{data.open_discrepancies ?? "—"}</strong></div>
          </div>
          <Link to="/discrepancies" className="text-link">Review discrepancies →</Link>
        </Card>
      </div>

      <Card padded={false}>
        <div className="toolbar">
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { key: "matches", label: "Proposed matches", count: proposed },
              { key: "unmatched", label: "Unmatched" },
              { key: "ledger", label: "Party ledgers" },
              { key: "inventory", label: "Inventory & IMEI" },
            ]}
          />
          {tab === "matches" && (
            <select className="input select" value={matchStatus} onChange={(event) => setMatchStatus(event.target.value)}>
              <option value="proposed">Proposed</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
              <option value="all">All</option>
            </select>
          )}
        </div>

        {tab === "matches" && (
          <>
            {matches.loading && !matches.data ? <Spinner label="Loading matches…" /> : (
              <div className="match-list">
                {(matches.data?.items || []).map((match: any) => (
                  <div key={match.id} className="match-card">
                    <div className={`score-ring ${match.score >= 80 ? "high" : match.score >= 60 ? "medium" : "low"}`}>
                      <strong>{Math.round(match.score)}</strong>
                      <span>score</span>
                    </div>
                    <div className="match-body">
                      <div className="match-head">
                        <span className="mono">{match.code}</span>
                        <span className="badge badge-blue">{titleCase(match.type)}</span>
                        <Badge status={match.status} />
                      </div>
                      <div className="match-sides">
                        <div className="match-side">
                          <span className="eyebrow">Payment</span>
                          <strong>{match.left?.record?.code || `${match.left?.type} #${match.left?.id}`}</strong>
                          <span>{money(match.left?.record?.amount_minor, match.left?.record?.currency)} · {match.left?.record?.method || "method unknown"}</span>
                          <span className="muted small">{match.left?.record?.reference_number || "no reference"}</span>
                        </div>
                        <ArrowLeftRight size={18} className="match-arrow" />
                        <div className="match-side">
                          <span className="eyebrow">Invoice</span>
                          <strong>{match.right?.record?.code || `${match.right?.type} #${match.right?.id}`}</strong>
                          <span>{money(match.right?.record?.total_minor, match.right?.record?.currency)} · {match.right?.record?.invoice_number || "no invoice no."}</span>
                          <span className="muted small">{match.right?.record?.customer_name || match.right?.record?.supplier_name || ""}</span>
                        </div>
                      </div>
                      <div className="kv-chips">
                        {(match.criteria?.criteria || match.criteria || []).map?.((criterion: any, index: number) => (
                          <span className="chip" key={index}>{criterion.criterion || criterion} {criterion.weight ? `+${criterion.weight}` : ""}</span>
                        ))}
                      </div>
                    </div>
                    <div className="match-actions">
                      <Button size="sm" variant="success" loading={busy === match.id} onClick={() => act(match, true)}>Approve</Button>
                      <Button size="sm" variant="danger" loading={busy === match.id} onClick={() => act(match, false)}>Reject</Button>
                    </div>
                  </div>
                ))}
                {matches.data && (matches.data.items || []).length === 0 && (
                  <EmptyState
                    icon={<ShieldQuestion size={22} />}
                    title={`No ${matchStatus} matches`}
                    message="Run matching after transactions and invoices have been extracted."
                    action={<Button size="sm" variant="primary" loading={running} onClick={runMatching}>Run matching</Button>}
                  />
                )}
              </div>
            )}
          </>
        )}

        {tab === "unmatched" && (
          <div className="stack">
            <section>
              <h3 className="section-title">Sales without an approved payment</h3>
              <DataTable
                compact
                rows={unmatched.data?.unmatched_sales || []}
                columns={[
                  { key: "code", header: "Sale", render: (row) => <span className="mono">{row.code}</span> },
                  { key: "invoice", header: "Invoice", render: (row) => row.invoice || "—" },
                  { key: "customer", header: "Customer", render: (row) => row.customer || "—" },
                  { key: "total", header: "Total", align: "right", render: (row) => money(row.total_minor) },
                  { key: "date", header: "Date", render: (row) => row.date ? String(row.date).slice(0, 10) : "—" },
                ]}
                empty={<EmptyState title="No unmatched sales" message="Every sale has a proposed or approved payment." />}
              />
            </section>
            <section>
              <h3 className="section-title">Purchases without an approved payment</h3>
              <DataTable
                compact
                rows={unmatched.data?.unmatched_purchases || []}
                columns={[
                  { key: "code", header: "Purchase", render: (row) => <span className="mono">{row.code}</span> },
                  { key: "invoice", header: "Invoice", render: (row) => row.invoice || "—" },
                  { key: "supplier", header: "Supplier", render: (row) => row.supplier || "—" },
                  { key: "total", header: "Total", align: "right", render: (row) => money(row.total_minor) },
                  { key: "date", header: "Date", render: (row) => row.date ? String(row.date).slice(0, 10) : "—" },
                ]}
                empty={<EmptyState title="No unmatched purchases" message="Every purchase has a proposed or approved payment." />}
              />
            </section>
            <section>
              <h3 className="section-title">Unapplied transactions</h3>
              <DataTable
                compact
                rows={unmatched.data?.unmatched_transactions || []}
                columns={[
                  { key: "code", header: "Transaction", render: (row) => <span className="mono">{row.code}</span> },
                  { key: "reference", header: "Reference", render: (row) => row.reference || "—" },
                  { key: "method", header: "Method", render: (row) => row.method || "—" },
                  { key: "amount", header: "Amount", align: "right", render: (row) => money(row.amount_minor) },
                  { key: "date", header: "Date", render: (row) => row.date ? String(row.date).slice(0, 10) : "—" },
                ]}
                empty={<EmptyState title="No unapplied transactions" message="All payments are linked to an invoice." />}
              />
            </section>
          </div>
        )}

        {tab === "ledger" && (
          <div className="stack">
            <section>
              <h3 className="section-title">Customer ledger</h3>
              <DataTable
                compact
                rows={customers.data?.items || []}
                columns={[
                  { key: "name", header: "Customer", render: (row) => <strong>{row.name}</strong> },
                  { key: "phone", header: "Phone", render: (row) => <span className="mono">{row.phone || "—"}</span> },
                  { key: "count", header: "Sales", align: "right", render: (row) => row.sales_count },
                  { key: "total", header: "Total", align: "right", render: (row) => money(row.sales_total_minor) },
                  { key: "verified", header: "Verified", align: "right", render: (row) => money(row.sales_verified_minor) },
                  { key: "paid", header: "Approved payments", align: "right", render: (row) => money(row.approved_payments_minor) },
                  { key: "out", header: "Outstanding", align: "right", render: (row) => <strong>{money(row.outstanding_minor)}</strong> },
                  { key: "status", header: "Status", render: (row) => <Badge status={row.verification_status} /> },
                ]}
                empty={<EmptyState title="No customers yet" message="Customers are created from extracted sales." />}
              />
            </section>
            <section>
              <h3 className="section-title">Supplier ledger</h3>
              <DataTable
                compact
                rows={suppliers.data?.items || []}
                columns={[
                  { key: "name", header: "Supplier", render: (row) => <strong>{row.name}</strong> },
                  { key: "phone", header: "Phone", render: (row) => <span className="mono">{row.phone || "—"}</span> },
                  { key: "count", header: "Purchases", align: "right", render: (row) => row.purchases_count },
                  { key: "total", header: "Total", align: "right", render: (row) => money(row.purchases_total_minor) },
                  { key: "paid", header: "Approved payments", align: "right", render: (row) => money(row.approved_payments_minor) },
                  { key: "out", header: "Outstanding", align: "right", render: (row) => <strong>{money(row.outstanding_minor)}</strong> },
                  { key: "status", header: "Status", render: (row) => <Badge status={row.verification_status} /> },
                ]}
                empty={<EmptyState title="No suppliers yet" message="Suppliers are created from extracted purchases." />}
              />
            </section>
          </div>
        )}

        {tab === "inventory" && (
          <div className="grid-2 pad">
            <Card title="Inventory movements" subtitle="Quantities in and out of stock">
              <div className="kv-grid">
                {Object.entries(inventory.data?.quantity_by_type || {}).map(([key, value]) => (
                  <div key={key} className="kv-box"><span>{titleCase(key)}</span><strong>{String(value)}</strong></div>
                ))}
                <div className="kv-box"><span>Movements</span><strong>{inventory.data?.movement_count ?? "—"}</strong></div>
              </div>
            </Card>
            <Card title="Device identifiers" subtitle="IMEI records and duplicate flags">
              <div className="kv-grid">
                <div className="kv-box"><span>IMEI records</span><strong>{inventory.data?.imei_records ?? "—"}</strong></div>
                <div className="kv-box"><span>Duplicate IMEI flags</span><strong>{inventory.data?.duplicate_imei_flags ?? "—"}</strong></div>
              </div>
              <Link to="/imei" className="text-link">Open IMEI register →</Link>
            </Card>
          </div>
        )}
      </Card>
    </div>
  );
}
