import React, { useState } from "react";
import {
  DatabaseBackup, HardDrive, History, RefreshCw, RotateCcw, ShieldCheck, TriangleAlert,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Field, Input, Modal,
  Spinner, Stat, useToast,
} from "../components/ui";
import { api } from "../lib/api";
import { useApiGet } from "../lib/hooks";
import { bytes, dateTime, timeAgo } from "../lib/format";

export default function BackupsPage() {
  const toast = useToast();
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState<any>(null);
  const [confirmation, setConfirmation] = useState("");
  const { data, loading, error, reload } = useApiGet<any>("/api/backups");
  const items = data?.items || [];

  const create = async () => {
    setBusy(true);
    try {
      const result = await api.post("/api/backups", { label: label.trim() || "manual" });
      toast.push("success", `Backup created: ${result.name}`);
      setLabel("");
      reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  const restore = async () => {
    if (!restoreTarget) return;
    setBusy(true);
    try {
      const result = await api.post("/api/backups/restore", {
        name: restoreTarget.name,
        confirmation,
      });
      toast.push("success", `Restored ${result.restored}. Restart the application to finish.`);
      setRestoreTarget(null);
      setConfirmation("");
      reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  const latest = items[0];

  return (
    <div>
      <PageHeader
        eyebrow="Business continuity"
        title="Backups & Restore"
        subtitle="SQLite online backups with integrity verification. Original evidence files are immutable and never rewritten by a restore."
        actions={<Button size="sm" icon={<RefreshCw size={14} />} onClick={reload}>Refresh</Button>}
      />

      <div className="stat-grid">
        <Stat label="Backups" value={items.length.toLocaleString()} hint="Stored locally" tone="blue" icon={<DatabaseBackup size={18} />} />
        <Stat label="Latest backup" value={latest ? timeAgo(latest.modified_at) : "None"} hint={latest ? latest.name : "Create your first backup"} tone="green" icon={<History size={18} />} />
        <Stat label="Latest size" value={latest ? bytes(latest.size_bytes) : "—"} hint="Database only; originals stay in storage" tone="violet" icon={<HardDrive size={18} />} />
        <Stat label="Integrity" value={latest?.manifest?.integrity_check || "—"} hint="Verified with PRAGMA integrity_check" tone={latest?.manifest?.integrity_check === "ok" ? "green" : "amber"} icon={<ShieldCheck size={18} />} />
      </div>

      <div className="grid-2">
        <Card title="Create a backup" subtitle="Online backup API — safe while the app is running">
          <Field label="Label (optional)" hint="Added to the filename, e.g. before_upgrade.">
            <Input value={label} onChange={(event) => setLabel(event.target.value)} placeholder="manual" />
          </Field>
          <div className="row-actions">
            <Button variant="primary" loading={busy} icon={<DatabaseBackup size={15} />} onClick={create}>Create backup</Button>
          </div>
          <div className="info-panel">
            <strong>What is included</strong>
            <p>
              The SQLite database (records, OCR results, audit logs, settings) is copied with its own
              integrity check. Original images are not copied because they are immutable and stored once
              under <span className="mono">storage/originals</span>.
            </p>
          </div>
        </Card>

        <Card title="Restore a backup" subtitle="Replaces the current database after making a safety copy">
          <div className="restore-notes">
            <p><TriangleAlert size={15} /> Restoring is destructive to the <em>database</em>, not to originals.</p>
            <p><ShieldCheck size={15} /> A pre-restore backup is created automatically.</p>
            <p><RotateCcw size={15} /> Restart the application after a restore.</p>
          </div>
          {latest ? (
            <Button variant="warning" icon={<RotateCcw size={15} />} onClick={() => setRestoreTarget(latest)}>
              Restore latest ({latest.name})
            </Button>
          ) : (
            <p className="muted">No backups available to restore.</p>
          )}
        </Card>
      </div>

      <Card title="Backup history" subtitle="Newest first, with manifests" padded={false}>
        {error && <div className="pad"><ErrorBox message={error} retry={reload} /></div>}
        {loading && !data ? <Spinner label="Loading backups…" /> : (
          <DataTable
            rows={items}
            rowKey={(row) => row.name}
            columns={[
              { key: "name", header: "Backup", render: (row) => <span className="mono">{row.name}</span> },
              { key: "size", header: "Size", align: "right", render: (row) => bytes(row.size_bytes) },
              { key: "modified", header: "Created", render: (row) => dateTime(row.modified_at) },
              { key: "integrity", header: "Integrity", render: (row) => (
                <Badge status={row.manifest?.integrity_check === "ok" ? "verified" : "disputed"}>
                  {row.manifest?.integrity_check || "unknown"}
                </Badge>
              ) },
              { key: "sha", header: "SHA-256", render: (row) => <span className="mono tiny">{row.manifest?.sha256?.slice(0, 18) || "—"}…</span> },
              { key: "actions", header: "", width: "120px", render: (row) => (
                <Button size="sm" variant="ghost" icon={<RotateCcw size={13} />} onClick={() => setRestoreTarget(row)}>Restore</Button>
              ) },
            ]}
            empty={
              <EmptyState
                icon={<DatabaseBackup size={22} />}
                title="No backups yet"
                message="Create a backup before large imports or application updates."
              />
            }
          />
        )}
      </Card>

      <Modal open={restoreTarget !== null} onClose={() => { setRestoreTarget(null); setConfirmation(""); }}
        title="Restore database from backup" width={560}
        footer={
          <>
            <Button variant="ghost" onClick={() => { setRestoreTarget(null); setConfirmation(""); }}>Cancel</Button>
            <Button variant="danger" loading={busy} disabled={confirmation.trim().toUpperCase() !== "RESTORE"} icon={<RotateCcw size={14} />} onClick={restore}>
              Restore database
            </Button>
          </>
        }>
        <div className="detail-callout warning">
          <TriangleAlert size={18} />
          <div>
            <strong>This replaces the current database</strong>
            <p>
              {restoreTarget?.name} will be copied over the live database. A safety backup is created first.
              Original evidence images are untouched. Restart the app after restoring.
            </p>
          </div>
        </div>
        <Field label='Type RESTORE to confirm'>
          <Input value={confirmation} onChange={(event) => setConfirmation(event.target.value)} placeholder="RESTORE" />
        </Field>
      </Modal>
    </div>
  );
}
