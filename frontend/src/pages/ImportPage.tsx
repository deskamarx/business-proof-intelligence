import React, { useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2, FileArchive, FolderOpen, HardDrive, RefreshCw, ShieldCheck, UploadCloud, XCircle,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Field, Input, Modal, Progress,
  Spinner, useToast,
} from "../components/ui";
import { api, uploadArchive } from "../lib/api";
import { useApiGet, usePolling } from "../lib/hooks";
import { bytes, dateTime, timeAgo } from "../lib/format";

export default function ImportPage() {
  const toast = useToast();
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [percent, setPercent] = useState(0);
  const [path, setPath] = useState("");
  const [importingPath, setImportingPath] = useState(false);
  const [detailId, setDetailId] = useState<number | null>(null);
  const [detailPage, setDetailPage] = useState(1);
  const fileInput = useRef<HTMLInputElement>(null);

  const { data, loading, error, reload } = useApiGet<any>("/api/imports");
  const detail = useApiGet<any>(detailId ? `/api/imports/${detailId}` : null, [detailId]);
  const evidence = useApiGet<any>(
    detailId ? `/api/imports/${detailId}/evidence?page=${detailPage}&size=24` : null,
    [detailId, detailPage],
  );

  const hasRunning = (data?.items || []).some((batch: any) => ["importing", "uploaded", "pending"].includes(batch.status));
  usePolling(reload, 3000, hasRunning);

  const upload = async (file: File) => {
    if (!file.name.toLowerCase().endsWith(".zip")) {
      toast.push("error", "Only .zip archives are accepted");
      return;
    }
    setUploading(true);
    setPercent(0);
    try {
      const result = await uploadArchive(file, setPercent);
      if (result.already_imported) {
        toast.push("info", `Archive already imported as ${result.batch.batch_code}`);
      } else {
        toast.push("success", `Import started: ${result.batch.batch_code}`);
      }
      setDetailId(result.batch.id);
      reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setUploading(false);
      setPercent(0);
    }
  };

  const importPath = async () => {
    if (!path.trim()) return;
    setImportingPath(true);
    try {
      const result = await api.post("/api/imports/path", { path: path.trim() });
      toast.push(result.already_imported ? "info" : "success", result.already_imported ? "Archive already imported" : `Import started: ${result.batch.batch_code}`);
      setDetailId(result.batch.id);
      setPath("");
      reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setImportingPath(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Import Manager"
        subtitle="Ingest evidence ZIP archives safely. Originals are hashed, copied once and never modified."
        actions={<Button size="sm" icon={<RefreshCw size={14} />} onClick={reload}>Refresh</Button>}
      />

      <div className="grid-2 imports-top">
        <Card title="Upload a ZIP archive" subtitle="Multiple images per archive; resumable import with checkpoints">
          <div
            className={`dropzone ${dragging ? "dragging" : ""}`}
            onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              const file = event.dataTransfer.files?.[0];
              if (file) upload(file);
            }}
            onClick={() => fileInput.current?.click()}
          >
            <UploadCloud size={34} />
            <strong>{uploading ? "Uploading archive…" : "Drop a .zip here"}</strong>
            <span>or click to browse · up to 8 GB per archive</span>
            <input
              ref={fileInput}
              type="file"
              accept=".zip"
              hidden
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) upload(file);
                event.target.value = "";
              }}
            />
          </div>
          {uploading && <Progress value={percent} label={`${percent}% uploaded`} />}
          <div className="safety-notes">
            <span><ShieldCheck size={14} /> Path traversal, ZIP-bomb ratio and free-space checks</span>
            <span><HardDrive size={14} /> SHA-256 exact duplicate detection + perceptual hashes</span>
            <span><ShieldCheck size={14} /> Re-importing the same archive is idempotent</span>
          </div>
        </Card>

        <Card title="Import from this computer" subtitle="Useful for large archives that are already on disk">
          <Field label="Full path to a .zip file" hint="The file is read in place; a protected copy is stored in the evidence vault.">
            <Input value={path} onChange={(event) => setPath(event.target.value)} placeholder="C:\Users\you\Desktop\evidence.zip" />
          </Field>
          <div className="row-actions">
            <Button variant="primary" loading={importingPath} icon={<FolderOpen size={15} />} onClick={importPath}>Import path</Button>
          </div>
          <div className="info-panel">
            <strong>What happens next</strong>
            <ol>
              <li>The archive is validated before extraction (size, entry count, compression ratio).</li>
              <li>Each image gets a permanent Proof ID and SHA-256 hash.</li>
              <li>Duplicates are linked to the original, never deleted.</li>
              <li>OCR is queued and processed locally, one image at a time.</li>
            </ol>
          </div>
        </Card>
      </div>

      <Card title="Import batches" subtitle="Every archive, its safety result and extraction counts" padded={false}>
        {error && <div className="pad"><ErrorBox message={error} retry={reload} /></div>}
        {loading && !data ? <Spinner label="Loading batches…" /> : (
          <DataTable
            rows={data?.items || []}
            onRowClick={(row) => { setDetailId(row.id); setDetailPage(1); }}
            columns={[
              { key: "code", header: "Batch", render: (row) => <span className="mono">{row.batch_code}</span> },
              { key: "archive", header: "Archive", render: (row) => <span title={row.archive_name}>{row.archive_name}</span> },
              { key: "size", header: "Size", align: "right", render: (row) => bytes(row.archive_size) },
              { key: "progress", header: "Progress", width: "160px", render: (row) => (
                <div className="mini-progress-cell">
                  <Progress value={row.progress_percent} tone={row.status === "failed" || row.status === "rejected" ? "red" : "blue"} />
                  <span>{row.progress_percent}%</span>
                </div>
              ) },
              { key: "status", header: "Status", render: (row) => <Badge status={row.status} /> },
              { key: "counts", header: "Imported / files", align: "right", render: (row) => `${row.imported_count} / ${row.file_count}` },
              { key: "dups", header: "Duplicates", align: "right", render: (row) => (row.exact_duplicate_count || 0) + (row.visual_duplicate_count || 0) },
              { key: "unsupported", header: "Unsupported", align: "right", render: (row) => row.unsupported_count },
              { key: "created", header: "Started", render: (row) => timeAgo(row.created_at) },
            ]}
            empty={
              <EmptyState
                icon={<FileArchive size={22} />}
                title="No imports yet"
                message="Drop a ZIP above to begin. Files are never deleted or modified."
              />
            }
          />
        )}
      </Card>

      <Modal open={detailId !== null} onClose={() => setDetailId(null)} width={980}
        title={detail.data ? `${detail.data.batch_code} · ${detail.data.archive_name}` : "Import batch"}>
        {detail.loading && <Spinner label="Loading batch…" />}
        {detail.data && (
          <div>
            <div className="batch-summary">
              <div><span>Status</span><Badge status={detail.data.status} /></div>
              <div><span>Files</span><strong>{detail.data.file_count}</strong></div>
              <div><span>Imported</span><strong>{detail.data.imported_count}</strong></div>
              <div><span>Exact duplicates</span><strong>{detail.data.exact_duplicate_count}</strong></div>
              <div><span>Near duplicates</span><strong>{detail.data.visual_duplicate_count}</strong></div>
              <div><span>Corrupted</span><strong>{detail.data.corrupted_count}</strong></div>
              <div><span>Unsupported</span><strong>{detail.data.unsupported_count}</strong></div>
              <div><span>Started</span><strong>{dateTime(detail.data.created_at)}</strong></div>
            </div>
            {detail.data.error_message && (
              <div className="error-box">
                {detail.data.status === "rejected" ? <XCircle size={18} /> : <CheckCircle2 size={18} />}
                <div><strong>Batch message</strong><p>{detail.data.error_message}</p></div>
              </div>
            )}
            <div className="modal-evidence-grid">
              {(evidence.data?.items || []).map((item: any) => (
                <Link key={item.id} to={`/evidence/${item.id}`} className="mini-evidence" onClick={() => setDetailId(null)}>
                  <img src={item.thumbnail_url} alt="" loading="lazy" />
                  <span className="mono">{item.proof_id}</span>
                  <Badge status={item.status} />
                </Link>
              ))}
            </div>
            <div className="row-actions between">
              <span className="muted">{evidence.data?.total || 0} evidence files in this batch</span>
              <div className="row-actions">
                <Button size="sm" disabled={detailPage <= 1} onClick={() => setDetailPage(detailPage - 1)}>Prev</Button>
                <Button size="sm" disabled={detailPage >= (evidence.data?.pages || 1)} onClick={() => setDetailPage(detailPage + 1)}>Next</Button>
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
