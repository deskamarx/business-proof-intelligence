import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, ArrowDownLeft, ArrowUpRight, BadgeCheck, CircleDollarSign, Clock3,
  FileStack, Images, Play, ShieldCheck, Sparkles, UploadCloud, Wallet,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import { Badge, Button, Card, DataTable, EmptyState, ErrorBox, Progress, Spinner, Stat } from "../components/ui";
import { api } from "../lib/api";
import { useApiGet, usePolling } from "../lib/hooks";
import { compactMoney, date, money, percent, timeAgo, titleCase } from "../lib/format";

export default function DashboardPage() {
  const { data, loading, error, reload } = useApiGet<any>("/api/dashboard");
  const [starting, setStarting] = useState(false);
  usePolling(reload, 15000, true);

  if (loading && !data) return <Spinner label="Building dashboard…" />;
  if (error && !data) return <ErrorBox message={error} retry={reload} />;
  if (!data) return null;

  const evidence = data.evidence || {};
  const records = data.records || {};
  const verification = data.verification || {};
  const financials = data.financials || {};
  const work = data.work || {};
  const trend = data.trend || [];
  const categories: Record<string, number> = data.categories || {};
  const maxTrend = Math.max(1, ...trend.map((item: any) => Math.max(item.imported, item.processed)));

  const startProcessing = async () => {
    setStarting(true);
    try {
      await api.post("/api/processing/start", {});
      reload();
    } finally {
      setStarting(false);
    }
  };

  const categoryTotal = Object.values(categories).reduce((sum: number, value: any) => sum + Number(value), 0);
  const categoryColors = ["#38bdf8", "#818cf8", "#34d399", "#fbbf24", "#fb7185", "#a78bfa", "#22d3ee", "#f472b6"];
  let gradient = 0;
  const categoryGradient = Object.entries(categories)
    .map(([, value], index) => {
      const start = gradient;
      gradient += (Number(value) / Math.max(1, categoryTotal)) * 360;
      return `${categoryColors[index % categoryColors.length]} ${start}deg ${gradient}deg`;
    })
    .join(", ");

  return (
    <div>
      <PageHeader
        eyebrow="Business Proof Intelligence"
        title="Command centre"
        subtitle="Every figure below is traceable to a Proof ID. Provisional values are never presented as confirmed."
        actions={
          <>
            <Link to="/imports"><Button variant="primary" icon={<UploadCloud size={15} />}>Import ZIP</Button></Link>
            <Link to="/verification"><Button icon={<BadgeCheck size={15} />}>Review queue</Button></Link>
          </>
        }
      />

      {evidence.total === 0 && (
        <div className="onboarding">
          <div className="onboarding-icon"><Sparkles size={22} /></div>
          <div>
            <h2>Your evidence vault is empty</h2>
            <p>
              Import ZIP archives of invoices, payment screenshots and chat histories. Originals are kept
              untouched; OCR runs locally on this computer. Start with <strong>Import Manager</strong>.
            </p>
          </div>
          <Link to="/imports"><Button variant="primary">Import first ZIP</Button></Link>
        </div>
      )}

      <div className="stat-grid">
        <Stat
          label="Evidence files"
          value={(evidence.total || 0).toLocaleString()}
          hint={`${evidence.processed || 0} processed · ${evidence.pending || 0} pending · ${evidence.failed || 0} failed`}
          tone="blue"
          icon={<Images size={18} />}
        />
        <Stat
          label="Awaiting verification"
          value={(verification.queue_pending || 0).toLocaleString()}
          hint={`${verification.unverified || 0} unverified records`}
          tone="amber"
          icon={<Clock3 size={18} />}
        />
        <Stat
          label="Confirmed sales"
          value={money(financials.sales_verified_minor)}
          hint={`${money(financials.sales_unverified_minor)} provisional`}
          tone="green"
          icon={<CircleDollarSign size={18} />}
        />
        <Stat
          label="Confirmed receivables"
          value={money(financials.receivables_verified_minor)}
          hint={`${money(financials.receivables_provisional_minor)} provisional`}
          tone="violet"
          icon={<Wallet size={18} />}
        />
        <Stat
          label="Open discrepancies"
          value={(work.open_discrepancies || 0).toLocaleString()}
          hint={`${work.proposed_matches || 0} proposed matches`}
          tone={work.open_discrepancies ? "red" : "default"}
          icon={<AlertTriangle size={18} />}
        />
      </div>

      <div className="grid-2">
        <Card
          title="Evidence processing"
          subtitle={`${evidence.progress_percent || 0}% of ${evidence.total || 0} files processed`}
          actions={<Link to="/processing"><Button size="sm" variant="ghost">Open processing centre</Button></Link>}
        >
          <div className="progress-hero">
            <Progress value={evidence.progress_percent || 0} tone="blue" />
            <div className="progress-legend">
              <span><Badge status="processed" /> {evidence.processed || 0}</span>
              <span><Badge status="queued" /> {evidence.pending || 0}</span>
              <span><Badge status="failed" /> {evidence.failed || 0}</span>
            </div>
          </div>
          <div className="worker-row">
            <div>
              <strong>{data.processing?.running ? (data.processing?.paused ? "Worker paused" : "Worker running") : "Worker stopped"}</strong>
              <p className="muted small">
                {data.processing?.current_proof_id
                  ? `Currently processing ${data.processing.current_proof_id}`
                  : data.processing?.eta_minutes
                    ? `Estimated ${data.processing.eta_minutes} min remaining`
                    : "OCR runs locally, one image at a time by default."}
              </p>
            </div>
            <Button size="sm" variant="primary" icon={<Play size={14} />} loading={starting} onClick={startProcessing}>
              Start / resume
            </Button>
          </div>
          <div className="trend">
            {trend.map((item: any) => (
              <div key={item.date} className="trend-col" title={`${item.date}: ${item.imported} imported, ${item.processed} processed`}>
                <div className="trend-bars">
                  <span className="trend-bar imported" style={{ height: `${(item.imported / maxTrend) * 100}%` }} />
                  <span className="trend-bar processed" style={{ height: `${(item.processed / maxTrend) * 100}%` }} />
                </div>
                <span className="trend-label">{item.date.slice(8)}</span>
              </div>
            ))}
          </div>
          <div className="trend-key">
            <span><i className="swatch imported" /> Imported</span>
            <span><i className="swatch processed" /> Processed</span>
            <span className="muted">Last 30 days</span>
          </div>
        </Card>

        <Card title="Financial position" subtitle="Confirmed and provisional, kept strictly separate">
          <div className="finance-list">
            <div className="finance-row">
              <span>Sales identified</span>
              <strong>{money(financials.sales_total_minor)}</strong>
            </div>
            <div className="finance-row confirmed">
              <span>Sales confirmed</span>
              <strong>{money(financials.sales_verified_minor)}</strong>
            </div>
            <div className="finance-row provisional">
              <span>Sales provisional</span>
              <span>{money(financials.sales_unverified_minor)}</span>
            </div>
            <div className="finance-divider" />
            <div className="finance-row">
              <span>Purchases identified</span>
              <strong>{money(financials.purchases_total_minor)}</strong>
            </div>
            <div className="finance-row confirmed">
              <span>Purchases confirmed</span>
              <strong>{money(financials.purchases_verified_minor)}</strong>
            </div>
            <div className="finance-divider" />
            <div className="finance-row">
              <span><ArrowDownLeft size={14} /> Payments in (claimed)</span>
              <span>{money(financials.payments_in_minor)}</span>
            </div>
            <div className="finance-row">
              <span><ArrowUpRight size={14} /> Payments out (claimed)</span>
              <span>{money(financials.payments_out_minor)}</span>
            </div>
            <div className="finance-divider" />
            <div className="finance-row confirmed">
              <span>Receivables confirmed</span>
              <strong>{money(financials.receivables_verified_minor)}</strong>
            </div>
            <div className="finance-row provisional">
              <span>Receivables provisional</span>
              <span>{money(financials.receivables_provisional_minor)}</span>
            </div>
            <div className="finance-row confirmed">
              <span>Payables confirmed</span>
              <strong>{money(financials.payables_verified_minor)}</strong>
            </div>
          </div>
          <p className="finance-note">
            <ShieldCheck size={14} /> An invoice or payment screenshot is not proof that money moved. Confirmed
            totals include only records a human verified.
          </p>
          <Link to="/reconciliation" className="text-link">Open reconciliation centre →</Link>
        </Card>
      </div>

      <div className="grid-2">
        <Card title="Records by type" subtitle="Structured records extracted from evidence">
          <div className="record-grid">
            {Object.entries(records).map(([key, value]) => (
              <Link key={key} to={`/${key === "imei" ? "imei" : key}`} className="record-tile">
                <span>{titleCase(key)}</span>
                <strong>{Number(value).toLocaleString()}</strong>
              </Link>
            ))}
          </div>
        </Card>

        <Card title="Document categories" subtitle="Primary classification of processed evidence">
          {categoryTotal === 0 ? (
            <EmptyState title="No classified evidence yet" message="Classifications appear after OCR completes." />
          ) : (
            <div className="category-wrap">
              <div className="donut" style={{ background: `conic-gradient(${categoryGradient || "#1e293b 0deg 360deg"})` }}>
                <div className="donut-hole">
                  <strong>{categoryTotal}</strong>
                  <span>files</span>
                </div>
              </div>
              <div className="legend">
                {Object.entries(categories).map(([key, value], index) => (
                  <div key={key} className="legend-row">
                    <i style={{ background: categoryColors[index % categoryColors.length] }} />
                    <span>{titleCase(key)}</span>
                    <strong>{Number(value)}</strong>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>
      </div>

      <div className="grid-2">
        <Card
          title="Recent imports"
          subtitle="ZIP batches and their extraction results"
          actions={<Link to="/imports"><Button size="sm" variant="ghost">All imports</Button></Link>}
          padded={false}
        >
          <DataTable
            compact
            rows={data.recent_imports || []}
            columns={[
              { key: "code", header: "Batch", render: (row) => <span className="mono">{row.code}</span> },
              { key: "archive", header: "Archive", render: (row) => <span title={row.archive}>{row.archive?.slice(0, 28)}</span> },
              { key: "status", header: "Status", render: (row) => <Badge status={row.status} /> },
              { key: "counts", header: "Files", render: (row) => `${row.imported}/${row.files}` },
              { key: "created", header: "Imported", render: (row) => timeAgo(row.created_at) },
            ]}
            empty={<EmptyState icon={<FileStack size={20} />} title="No imports yet" message="Upload a ZIP from Import Manager." />}
          />
        </Card>

        <Card title="Work requiring attention" subtitle="Nothing is auto-approved">
          <div className="work-list">
            <Link to="/verification" className="work-row">
              <div className="work-icon amber"><BadgeCheck size={18} /></div>
              <div><strong>Verification queue</strong><span>{verification.queue_pending || 0} items awaiting a human decision</span></div>
              <ArrowUpRight size={16} />
            </Link>
            <Link to="/reconciliation" className="work-row">
              <div className="work-icon violet"><ShieldCheck size={18} /></div>
              <div><strong>Proposed matches</strong><span>{work.proposed_matches || 0} payment ↔ invoice matches to review</span></div>
              <ArrowUpRight size={16} />
            </Link>
            <Link to="/discrepancies" className="work-row">
              <div className="work-icon red"><AlertTriangle size={18} /></div>
              <div><strong>Discrepancies</strong><span>{work.open_discrepancies || 0} open flags (duplicates, checksums, conflicts)</span></div>
              <ArrowUpRight size={16} />
            </Link>
            <Link to="/exports" className="work-row">
              <div className="work-icon blue"><FileStack size={18} /></div>
              <div><strong>Exports</strong><span>{work.exports || 0} workbooks generated · 17-sheet format</span></div>
              <ArrowUpRight size={16} />
            </Link>
          </div>
          <div className="last-run muted small">
            {data.recent_exports?.[0]
              ? `Last export ${timeAgo(data.recent_exports[0].created_at)} · ${data.recent_exports[0].filename}`
              : "No Excel export generated yet."}
          </div>
        </Card>
      </div>
    </div>
  );
}
