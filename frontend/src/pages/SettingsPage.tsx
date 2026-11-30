import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity, Cloud, Cpu, Database, FolderOpen, HardDrive, KeyRound, RefreshCw,
  Save, Settings2, ShieldCheck, Sparkles, TriangleAlert,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, DefinitionList, ErrorBox, Field, Input, Select,
  Spinner, Stat, Tabs, Textarea, Toggle, useToast,
} from "../components/ui";
import { api } from "../lib/api";
import { useApiGet } from "../lib/hooks";
import { bytes, dateTime, timeAgo, titleCase } from "../lib/format";

const DEFAULTS: Record<string, any> = {
  ocr_engine: "paddle",
  ocr_language: "auto",
  ocr_workers: 1,
  image_workers: 2,
  ocr_min_confidence: 0.35,
  auto_classify: true,
  auto_extract: true,
  auto_match: true,
  phash_distance: 6,
  temp_cleanup_hours: 24,
  cloud_ai_enabled: false,
  cloud_ai_provider: "",
  cloud_ai_base_url: "",
  cloud_ai_model: "",
  cloud_ai_api_key: "",
};

export default function SettingsPage() {
  const toast = useToast();
  const [tab, setTab] = useState("processing");
  const [values, setValues] = useState<Record<string, any>>(DEFAULTS);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  const settings = useApiGet<any>("/api/settings");
  const info = useApiGet<any>("/api/system/info");
  const cloud = useApiGet<any>("/api/settings/cloud-ai");
  const activity = useApiGet<any>("/api/activity?limit=30");

  useEffect(() => {
    if (settings.data?.values) {
      setValues({ ...DEFAULTS, ...settings.data.values, cloud_ai_api_key: "" });
      setDirty(false);
    }
  }, [settings.data]);

  const update = (key: string, value: any) => {
    setValues((current) => ({ ...current, [key]: value }));
    setDirty(true);
  };

  const save = async () => {
    setSaving(true);
    try {
      const payload: Record<string, any> = {};
      for (const [key, value] of Object.entries(values)) {
        if (key === "cloud_ai_api_key" && (!value || value === "********")) continue;
        payload[key] = value;
      }
      const result = await api.patch("/api/settings", { values: payload });
      setValues({ ...DEFAULTS, ...result.values, cloud_ai_api_key: "" });
      setDirty(false);
      toast.push("success", "Settings saved and audit-logged");
      settings.reload();
      cloud.reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setSaving(false);
    }
  };

  if (settings.loading && !settings.data) return <Spinner label="Loading settings…" />;
  if (settings.error && !settings.data) return <ErrorBox message={settings.error} retry={settings.reload} />;

  const system = info.data || {};
  const ocr = system.ocr || {};
  const memory = system.memory || {};
  const disk = system.disk || {};
  const database = system.database || {};
  const paths = system.paths || {};
  const limits = system.limits || {};

  return (
    <div>
      <PageHeader
        eyebrow="Local-first configuration"
        title="Settings & System"
        subtitle="OCR, storage and the optional cloud adapter. Nothing leaves this computer unless you deliberately enable it."
        actions={
          <>
            <Button size="sm" icon={<RefreshCw size={14} />} onClick={() => { settings.reload(); info.reload(); cloud.reload(); activity.reload(); }}>Refresh</Button>
            <Button size="sm" variant="primary" icon={<Save size={14} />} loading={saving} disabled={!dirty} onClick={save}>Save settings</Button>
          </>
        }
      />

      {dirty && <div className="unsaved-banner"><TriangleAlert size={15} /> You have unsaved settings changes.</div>}

      <div className="stat-grid">
        <Stat label="OCR engines" value={Object.values(ocr).filter((engine: any) => engine.available).length}
          hint={Object.entries(ocr).map(([name, engine]: any) => `${name}${engine.available ? " ✓" : " ✗"}`).join(" · ")}
          tone="green" icon={<Cpu size={18} />} />
        <Stat label="Memory" value={`${memory.available_gb ?? "—"} GB free`} hint={`${memory.total_gb ?? "—"} GB total · ${memory.percent ?? 0}% used`} tone="blue" icon={<Activity size={18} />} />
        <Stat label="Disk" value={`${disk.free_gb ?? "—"} GB free`} hint={`${disk.total_gb ?? "—"} GB total`} tone="violet" icon={<HardDrive size={18} />} />
        <Stat label="Database" value={database.evidence_files?.toLocaleString?.() ?? "—"} hint="Evidence files registered" tone="default" icon={<Database size={18} />} />
      </div>

      <Card padded={false}>
        <div className="toolbar">
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { key: "processing", label: "Processing & OCR" },
              { key: "storage", label: "Storage & system" },
              { key: "cloud", label: "Cloud AI (optional)" },
              { key: "activity", label: "Activity & audit" },
              { key: "about", label: "About" },
            ]}
          />
        </div>

        {tab === "processing" && (
          <div className="settings-body">
            <div className="form-grid">
              <Field label="Preferred OCR engine" hint="Auto-routing still sends Bengali to Tesseract and Han text to Paddle.">
                <Select value={values.ocr_engine} onChange={(event) => update("ocr_engine", event.target.value)}>
                  <option value="paddle">PaddleOCR (English / Chinese)</option>
                  <option value="tesseract">Tesseract (Bengali / fallback)</option>
                </Select>
              </Field>
              <Field label="OCR language">
                <Select value={values.ocr_language} onChange={(event) => update("ocr_language", event.target.value)}>
                  <option value="auto">Auto-detect script</option>
                  <option value="en">English</option>
                  <option value="bn">Bengali</option>
                  <option value="zh">Simplified Chinese</option>
                  <option value="mixed">Mixed</option>
                </Select>
              </Field>
              <Field label="OCR workers" hint="Keep at 1 on a 4-core / 12 GB laptop. Raising it can exhaust memory.">
                <Input type="number" min={1} max={8} value={values.ocr_workers} onChange={(event) => update("ocr_workers", Number(event.target.value))} />
              </Field>
              <Field label="Image preparation workers">
                <Input type="number" min={1} max={8} value={values.image_workers} onChange={(event) => update("image_workers", Number(event.target.value))} />
              </Field>
              <Field label="Minimum OCR confidence" hint="Below this, text is kept but flagged for review.">
                <Input type="number" step="0.01" min={0} max={1} value={values.ocr_min_confidence} onChange={(event) => update("ocr_min_confidence", Number(event.target.value))} />
              </Field>
              <Field label="Visual duplicate distance" hint="Lower is stricter. 6 is a balanced default.">
                <Input type="number" min={0} max={32} value={values.phash_distance} onChange={(event) => update("phash_distance", Number(event.target.value))} />
              </Field>
              <Field label="Temporary file cleanup (hours)">
                <Input type="number" min={1} max={720} value={values.temp_cleanup_hours} onChange={(event) => update("temp_cleanup_hours", Number(event.target.value))} />
              </Field>
            </div>
            <div className="toggle-stack">
              <Toggle checked={values.auto_classify} onChange={(value) => update("auto_classify", value)}
                label="Automatic classification" hint="Assign a document category after OCR, with visible reasons." />
              <Toggle checked={values.auto_extract} onChange={(value) => update("auto_extract", value)}
                label="Automatic structured extraction" hint="Create provisional records. Nothing is verified automatically." />
              <Toggle checked={values.auto_match} onChange={(value) => update("auto_match", value)}
                label="Propose reconciliation matches" hint="Matches are suggestions only; payments are never marked received automatically." />
            </div>
          </div>
        )}

        {tab === "storage" && (
          <div className="settings-body">
            <div className="grid-2 flush">
              <div>
                <h3 className="section-title">Paths</h3>
                <DefinitionList
                  items={Object.entries(paths).map(([key, value]) => ({
                    label: titleCase(key),
                    value: <span className="mono small break">{String(value)}</span>,
                  }))}
                />
              </div>
              <div>
                <h3 className="section-title">Engine availability</h3>
                <div className="stack">
                  {Object.entries(ocr).map(([name, engine]: any) => (
                    <div key={name} className="engine-row">
                      <div>
                        <strong>{titleCase(name)}</strong>
                        <p className="muted small">{engine.version || engine.error || "Ready"}</p>
                      </div>
                      <Badge status={engine.available ? "verified" : "failed"}>{engine.available ? "Available" : "Unavailable"}</Badge>
                    </div>
                  ))}
                </div>
                <h3 className="section-title">Limits</h3>
                <div className="kv-grid">
                  <div className="kv-box"><span>Max upload</span><strong>{limits.max_upload_mb} MB</strong></div>
                  <div className="kv-box"><span>Max extracted</span><strong>{limits.max_extracted_gb} GB</strong></div>
                  <div className="kv-box"><span>Max files / ZIP</span><strong>{limitNumber(limits.max_files_per_zip)}</strong></div>
                  <div className="kv-box"><span>OCR workers</span><strong>{limits.ocr_workers}</strong></div>
                </div>
              </div>
            </div>
            <div className="info-panel">
              <strong>Storage policy</strong>
              <p>
                Original images are copied once into <span className="mono">storage/originals</span>, hashed and
                made read-only. Thumbnails and derivatives are regenerable. Backups cover the database; originals
                are never modified or deleted by the application.
              </p>
            </div>
            <div className="row-actions">
              <Link to="/backups"><Button variant="default" icon={<Database size={14} />}>Open backups</Button></Link>
              <Link to="/imports"><Button variant="ghost" icon={<FolderOpen size={14} />}>Import manager</Button></Link>
            </div>
          </div>
        )}

        {tab === "cloud" && (
          <div className="settings-body">
            <div className="detail-callout">
              <Cloud size={18} />
              <div>
                <strong>Cloud AI is optional and off by default</strong>
                <p>
                  When enabled, you still choose each image explicitly and preview the payload before sending.
                  Cloud output is stored as a suggestion and never overwrites verified records.
                </p>
              </div>
            </div>
            <Toggle checked={values.cloud_ai_enabled} onChange={(value) => update("cloud_ai_enabled", value)}
              label="Enable cloud AI assistance"
              hint="Requires an OpenAI-compatible endpoint, model and API key." />
            <div className="form-grid">
              <Field label="Provider name" hint="A label only; used in audit logs.">
                <Input value={values.cloud_ai_provider} onChange={(event) => update("cloud_ai_provider", event.target.value)} placeholder="openai-compatible" />
              </Field>
              <Field label="Model">
                <Input value={values.cloud_ai_model} onChange={(event) => update("cloud_ai_model", event.target.value)} placeholder="vision-model-name" />
              </Field>
              <Field label="Base URL" className="span-2" hint="e.g. https://api.example.com/v1 — never contacted unless you press Send.">
                <Input value={values.cloud_ai_base_url} onChange={(event) => update("cloud_ai_base_url", event.target.value)} placeholder="https://api.example.com/v1" />
              </Field>
              <Field label="API key" className="span-2" hint="Encrypted with Windows DPAPI. Leave blank to keep the existing key.">
                <Input type="password" value={values.cloud_ai_api_key} onChange={(event) => update("cloud_ai_api_key", event.target.value)} placeholder={cloud.data?.api_key_configured ? "•••••••• (configured)" : "Not configured"} />
              </Field>
            </div>
            <div className="cloud-status">
              <span><KeyRound size={14} /> Key {cloud.data?.api_key_configured ? "configured" : "not configured"}</span>
              <span><Cloud size={14} /> {cloud.data?.enabled ? "Enabled" : "Disabled"}</span>
              <span><ShieldCheck size={14} /> Per-image consent required</span>
            </div>
            <p className="muted small">
              Use the cloud preview from an evidence page to inspect exactly what would be sent. The
              preview endpoint never transmits anything.
            </p>
          </div>
        )}

        {tab === "activity" && (
          <div className="settings-body">
            <h3 className="section-title">Recent audit entries</h3>
            <DataTable
              compact
              rows={activity.data?.audit_logs || []}
              columns={[
                { key: "created", header: "Time", render: (row) => dateTime(row.created_at) },
                { key: "action", header: "Action", render: (row) => <span className="badge badge-blue">{row.action}</span> },
                { key: "entity", header: "Entity", render: (row) => `${titleCase(row.entity_type)} ${row.entity_id ?? ""}` },
                { key: "actor", header: "Actor", render: (row) => row.actor || "local-user" },
              ]}
              empty={<p className="muted pad">No audit activity yet.</p>}
            />
            <h3 className="section-title">Processing log</h3>
            <DataTable
              compact
              rows={activity.data?.processing_logs || []}
              columns={[
                { key: "created", header: "Time", render: (row) => dateTime(row.created_at) },
                { key: "level", header: "Level", render: (row) => <Badge status={row.level === "error" ? "failed" : row.level === "warning" ? "disputed" : "processed"}>{row.level}</Badge> },
                { key: "evidence", header: "Evidence", render: (row) => row.evidence_id ? <Link className="text-link" to={`/evidence/${row.evidence_id}`}>#{row.evidence_id}</Link> : "—" },
                { key: "message", header: "Message", render: (row) => <span className="log-message">{row.message}</span> },
              ]}
              empty={<p className="muted pad">No processing log entries yet.</p>}
            />
          </div>
        )}

        {tab === "about" && (
          <div className="settings-body">
            <div className="about-hero">
              <div className="brand-mark large">BPI</div>
              <div>
                <h2>Business Proof Intelligence</h2>
                <p>Version {system.application?.version || "1.0.0"} · Local-first evidence intelligence</p>
                <div className="inline-badges">
                  <Badge status="verified">Offline capable</Badge>
                  <Badge status="verified">No telemetry</Badge>
                  <Badge status="verified">Immutable originals</Badge>
                </div>
              </div>
            </div>
            <DefinitionList
              items={[
                { label: "Application host", value: `${system.application?.host || "127.0.0.1"}:${system.application?.port || 8722}` },
                { label: "Python", value: system.python },
                { label: "Platform", value: system.platform },
                { label: "CPU", value: system.cpu ? `${system.cpu.logical} logical / ${system.cpu.physical} physical` : "—" },
                { label: "Database tables", value: database.tables ?? "—" },
                { label: "Schema version", value: database.schema_version ?? "—" },
              ]}
            />
            <div className="row-actions">
              <Link to="/help"><Button icon={<Sparkles size={14} />}>How it works</Button></Link>
              <a href="/api/docs" target="_blank" rel="noreferrer"><Button variant="ghost" icon={<Settings2 size={14} />}>API documentation</Button></a>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}

function limitNumber(value: any): string {
  return typeof value === "number" ? value.toLocaleString() : "—";
}
