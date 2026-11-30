import React, { useState } from "react";
import { Activity, AlertTriangle, Pause, Play, RefreshCw, RotateCcw, Square, Timer, Trash2, Zap } from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Field, Modal, Pagination, Progress,
  Select, Spinner, Stat, Tabs, Toggle, useToast,
} from "../components/ui";
import { api } from "../lib/api";
import { useApiGet, usePolling } from "../lib/hooks";
import { dateTime, timeAgo, titleCase } from "../lib/format";

export default function ProcessingPage() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("jobs");
  const [jobStatus, setJobStatus] = useState("");
  const [jobPage, setJobPage] = useState(1);
  const [logPage, setLogPage] = useState(1);
  const [startOpen, setStartOpen] = useState(false);
  const [engine, setEngine] = useState("paddle");
  const [language, setLanguage] = useState("auto");
  const [includeProcessed, setIncludeProcessed] = useState(false);

  const status = useApiGet<any>("/api/processing/status");
  const jobs = useApiGet<any>(
    `/api/processing/jobs?page=${jobPage}&size=50${jobStatus ? `&status=${jobStatus}` : ""}`,
    [jobPage, jobStatus],
  );
  const logs = useApiGet<any>(`/api/processing/logs?page=${logPage}&size=100`, [logPage]);
  usePolling(() => { status.reload(); jobs.reload(); }, 4000, true);

  const control = async (path: string, body: any, message: string) => {
    setBusy(true);
    try {
      await api.post(path, body);
      toast.push("success", message);
      status.reload();
      jobs.reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  const worker = status.data || {};
  const jobCounts = worker.jobs || {};
  const evidenceCounts = worker.evidence || {};

  return (
    <div>
      <PageHeader
        title="Processing Centre"
        subtitle="Local OCR queue with persistent checkpoints. Interrupted jobs resume automatically."
        actions={
          <>
            <Button size="sm" icon={<RefreshCw size={14} />} onClick={() => { status.reload(); jobs.reload(); logs.reload(); }}>Refresh</Button>
            <Button size="sm" variant="primary" icon={<Play size={14} />} onClick={() => setStartOpen(true)}>Start processing</Button>
          </>
        }
      />

      {status.error && <ErrorBox message={status.error} retry={status.reload} />}

      <div className="stat-grid">
        <Stat label="Worker" value={worker.running ? (worker.paused ? "Paused" : "Running") : "Stopped"}
          hint={worker.current_proof_id ? `Current: ${worker.current_proof_id}` : "Waiting for jobs"}
          tone={worker.running && !worker.paused ? "green" : "amber"} icon={<Activity size={18} />} />
        <Stat label="Queue" value={(jobCounts.pending || 0).toLocaleString()} hint={`${jobCounts.running || 0} running · ${jobCounts.failed || 0} failed`}
          tone="blue" icon={<Timer size={18} />} />
        <Stat label="Processed this session" value={(worker.processed_in_run || 0).toLocaleString()}
          hint={`${worker.rate_per_minute || 0}/min · ETA ${worker.eta_minutes ?? "—"} min`} tone="violet" icon={<Zap size={18} />} />
        <Stat label="Evidence" value={(worker.evidence_processed || 0).toLocaleString()}
          hint={`${worker.evidence_total || 0} total · ${worker.evidence_pending || 0} pending`} tone="default" icon={<RefreshCw size={18} />} />
      </div>

      <Card title="Worker controls" subtitle="Pause is graceful: the current image finishes and is committed">
        <div className="progress-hero">
          <Progress value={worker.progress_percent || 0} tone="blue" label={`${worker.progress_percent || 0}% of evidence processed`} />
        </div>
        <div className="control-row">
          <Button variant="primary" disabled={busy} icon={<Play size={15} />} onClick={() => setStartOpen(true)}>Start / resume</Button>
          <Button disabled={busy} icon={<Pause size={15} />} onClick={() => control("/api/processing/pause", {}, "Worker paused")}>Pause</Button>
          <Button disabled={busy} variant="danger" icon={<Square size={14} />} onClick={() => control("/api/processing/stop", {}, "Worker stopping")}>Stop</Button>
          <Button disabled={busy} icon={<RotateCcw size={14} />} onClick={() => control("/api/processing/retry-failed", {}, "Failed jobs requeued")}>Retry failed</Button>
          <Button disabled={busy} icon={<RefreshCw size={14} />} onClick={() => control("/api/processing/recover", {}, "Stale jobs recovered")}>Recover stale</Button>
          <Button disabled={busy} variant="ghost" icon={<Trash2 size={14} />} onClick={() => control("/api/processing/cancel-pending", {}, "Pending jobs cancelled")}>Cancel pending</Button>
        </div>
        <div className="worker-detail">
          <div><span>Engine</span><strong>{worker.last_result?.ocr_engine || "paddle / tesseract routing"}</strong></div>
          <div><span>Last result</span><strong>{worker.last_result ? `${worker.last_result.proof_id || worker.last_result.evidence_id} · ${worker.last_result.primary_category}` : "—"}</strong></div>
          <div><span>Last error</span><strong className={worker.last_error ? "danger-text" : ""}>{worker.last_error || "None"}</strong></div>
        </div>
      </Card>

      <div className="grid-2">
        <Card title="Queue composition" subtitle="Jobs by status">
          <div className="kv-grid">
            {Object.keys(jobCounts).length === 0 && <p className="muted">No jobs yet.</p>}
            {Object.entries(jobCounts).map(([key, value]) => (
              <div key={key} className="kv-box"><span>{titleCase(key)}</span><strong>{String(value)}</strong></div>
            ))}
          </div>
        </Card>
        <Card title="Evidence status" subtitle="Evidence files by processing state">
          <div className="kv-grid">
            {Object.entries(evidenceCounts).map(([key, value]) => (
              <div key={key} className="kv-box"><span>{titleCase(key)}</span><strong>{String(value)}</strong></div>
            ))}
          </div>
        </Card>
      </div>

      <Card padded={false}>
        <div className="toolbar">
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { key: "jobs", label: "Jobs", count: jobs.data?.total },
              { key: "logs", label: "Processing log", count: logs.data?.total },
            ]}
          />
          {tab === "jobs" && (
            <Select value={jobStatus} onChange={(event) => { setJobStatus(event.target.value); setJobPage(1); }}>
              <option value="">All statuses</option>
              {["pending", "running", "completed", "failed", "cancelled"].map((value) => (
                <option key={value} value={value}>{titleCase(value)}</option>
              ))}
            </Select>
          )}
        </div>

        {tab === "jobs" && (
          <>
            {jobs.loading && !jobs.data ? <Spinner label="Loading jobs…" /> : (
              <DataTable
                compact
                rows={jobs.data?.items || []}
                columns={[
                  { key: "id", header: "Job", render: (row) => <span className="mono">#{row.id}</span> },
                  { key: "proof", header: "Proof ID", render: (row) => row.proof_id ? <span className="mono">{row.proof_id}</span> : "—" },
                  { key: "status", header: "Status", render: (row) => <Badge status={row.status} /> },
                  { key: "attempts", header: "Attempts", align: "right", render: (row) => `${row.attempts}/${row.max_attempts}` },
                  { key: "engine", header: "Engine", render: (row) => row.engine || "auto" },
                  { key: "error", header: "Error", render: (row) => <span className="danger-text small">{row.error || ""}</span> },
                  { key: "started", header: "Started", render: (row) => row.started_at ? timeAgo(row.started_at) : "—" },
                  { key: "finished", header: "Finished", render: (row) => row.finished_at ? dateTime(row.finished_at) : "—" },
                ]}
                empty={<EmptyState icon={<Activity size={20} />} title="No processing jobs" message="Start processing from the button above." />}
              />
            )}
            <Pagination page={jobs.data?.page || 1} pages={jobs.data?.pages || 1} total={jobs.data?.total || 0}
              size={50} onPage={setJobPage} />
          </>
        )}

        {tab === "logs" && (
          <>
            {logs.loading && !logs.data ? <Spinner label="Loading logs…" /> : (
              <DataTable
                compact
                rows={logs.data?.items || []}
                columns={[
                  { key: "created", header: "Time", width: "170px", render: (row) => dateTime(row.created_at) },
                  { key: "level", header: "Level", render: (row) => <Badge status={row.level === "error" ? "failed" : row.level === "warning" ? "disputed" : "processed"}>{row.level}</Badge> },
                  { key: "evidence", header: "Evidence", render: (row) => row.evidence_id ? <a className="text-link" href={`/evidence/${row.evidence_id}`}>#{row.evidence_id}</a> : "—" },
                  { key: "message", header: "Message", render: (row) => <span className="log-message">{row.message}</span> },
                ]}
                empty={<EmptyState title="No log entries" message="Processing activity will appear here." />}
              />
            )}
            <Pagination page={logs.data?.page || 1} pages={Math.max(1, Math.ceil((logs.data?.total || 0) / 100))}
              total={logs.data?.total || 0} size={100} onPage={setLogPage} />
          </>
        )}
      </Card>

      <Modal open={startOpen} onClose={() => setStartOpen(false)} title="Start OCR processing"
        footer={<>
          <Button variant="ghost" onClick={() => setStartOpen(false)}>Cancel</Button>
          <Button variant="primary" loading={busy} icon={<Play size={14} />} onClick={async () => {
            await control("/api/processing/start", { engine, language, force: includeProcessed, include_processed: includeProcessed, start: true }, "Processing started");
            setStartOpen(false);
          }}>Start</Button>
        </>}>
        <div className="form-grid">
          <Field label="Preferred engine" hint="Auto routing still selects Tesseract for Bengali screenshots.">
            <Select value={engine} onChange={(event) => setEngine(event.target.value)}>
              <option value="paddle">PaddleOCR</option>
              <option value="tesseract">Tesseract</option>
            </Select>
          </Field>
          <Field label="Language">
            <Select value={language} onChange={(event) => setLanguage(event.target.value)}>
              <option value="auto">Auto-detect script</option>
              <option value="en">English</option>
              <option value="bn">Bengali</option>
              <option value="zh">Chinese</option>
              <option value="mixed">Mixed</option>
            </Select>
          </Field>
        </div>
        <Toggle checked={includeProcessed} onChange={setIncludeProcessed}
          label="Reprocess already processed evidence"
          hint="Unverified auto-extracted records are replaced; verified records are never deleted." />
        <div className="info-panel">
          <strong>CPU estimate</strong>
          <p>On an i5-1135G7, expect roughly 3–5 seconds per image. 10,000 images is typically 8–14 hours of unattended local processing. Pausing never loses completed work.</p>
        </div>
      </Modal>
    </div>
  );
}
