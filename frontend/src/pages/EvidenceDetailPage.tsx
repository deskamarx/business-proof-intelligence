import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft, ChevronRight, Clipboard, Copy, ExternalLink, Eye, FileText, Image as ImageIcon,
  Link2, RefreshCw, ShieldCheck, ShieldX, Sparkles, TriangleAlert,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import RecordDrawer from "../components/RecordDrawer";
import {
  Badge, Button, Card, DefinitionList, EmptyState, ErrorBox, Field, Input, Modal, Select,
  Spinner, Textarea, useToast,
} from "../components/ui";
import { api, uploadArchive } from "../lib/api";
import { useApiGet, useDebounced } from "../lib/hooks";
import { bytes, dateTime, percent, titleCase } from "../lib/format";

const LINK_TYPES: Record<string, string> = {
  sales: "sale", purchases: "purchase", transactions: "transaction",
  inventory: "inventory", imei: "imei", customers: "customer",
  suppliers: "supplier", conversations: "conversation",
};

export default function EvidenceDetailPage() {
  const { id } = useParams();
  const evidenceId = Number(id);
  const navigate = useNavigate();
  const toast = useToast();
  const { data, loading, error, reload } = useApiGet<any>(`/api/evidence/${evidenceId}`);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [reprocessOpen, setReprocessOpen] = useState(false);
  const [engine, setEngine] = useState("paddle");
  const [language, setLanguage] = useState("auto");
  const [duplicateOpen, setDuplicateOpen] = useState(false);
  const [duplicateProof, setDuplicateProof] = useState("");
  const [linkOpen, setLinkOpen] = useState(false);
  const [linkType, setLinkType] = useState("sales");
  const [linkQuery, setLinkQuery] = useState("");
  const debouncedLinkQuery = useDebounced(linkQuery, 300);
  const [linked, setLinked] = useState<{ type: string; id: number } | null>(null);
  const [showBlocks, setShowBlocks] = useState(false);

  useEffect(() => {
    if (data) setNotes(data.notes || "");
  }, [data]);

  const linkResults = useApiGet<any>(
    linkOpen ? `/api/records/${linkType}?size=8&q=${encodeURIComponent(debouncedLinkQuery)}` : null,
    [linkOpen, linkType, debouncedLinkQuery],
  );

  const act = async (fn: () => Promise<any>, message: string) => {
    setBusy(true);
    try {
      await fn();
      toast.push("success", message);
      reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  if (loading && !data) return <Spinner label="Loading evidence…" />;
  if (error && !data) return <ErrorBox message={error} retry={reload} />;
  if (!data) return null;

  const ocr = data.ocr;
  const records = data.records || {};

  return (
    <div>
      <div className="crumbs">
        <Link to="/evidence"><ArrowLeft size={14} /> Evidence Explorer</Link>
        <ChevronRight size={13} />
        <span className="mono">{data.proof_id}</span>
      </div>

      <PageHeader
        eyebrow={data.proof_id}
        title={data.filename}
        subtitle={
          <span className="inline-badges">
            <Badge status={data.status} /> <Badge status={data.ocr_status} /> <Badge status={data.verification_status} />
            {data.is_exact_duplicate && <span className="badge badge-red">Exact duplicate</span>}
            {data.is_visual_duplicate && !data.is_exact_duplicate && <span className="badge badge-orange">Near duplicate</span>}
            {data.readable === false && <span className="badge badge-orange">Marked unreadable</span>}
          </span>
        }
        actions={
          <>
            <Button size="sm" icon={<RefreshCw size={14} />} loading={busy} onClick={() => act(() => api.post(`/api/evidence/${evidenceId}/verify?approve=true`, {}), "Evidence verified")} variant="success">
              Verify
            </Button>
            <Button size="sm" variant="danger" icon={<ShieldX size={14} />} loading={busy}
              onClick={() => act(() => api.post(`/api/evidence/${evidenceId}/verify?approve=false`, {}), "Evidence rejected")}>
              Reject
            </Button>
            <Button size="sm" icon={<RefreshCw size={14} />} onClick={() => setReprocessOpen(true)}>Reprocess</Button>
          </>
        }
      />

      <div className="evidence-detail-grid">
        <div className="evidence-left">
          <Card padded={false} className="image-card">
            <div className="image-stage" onClick={() => setZoom(true)}>
              {data.status === "unsupported" || data.status === "corrupted" ? (
                <div className="thumb-placeholder large">{data.file_ext || "Unsupported file"}</div>
              ) : (
                <img src={data.image_url} alt={data.filename} />
              )}
              <span className="zoom-hint"><Eye size={14} /> Click to enlarge</span>
            </div>
            <div className="image-meta">
              <span>{data.width && data.height ? `${data.width} × ${data.height}` : "Dimensions unknown"}</span>
              <span>{bytes(data.file_size)}</span>
              <a href={data.image_url} target="_blank" rel="noreferrer" className="text-link">Open original <ExternalLink size={12} /></a>
            </div>
          </Card>

          <Card title="Provenance" subtitle="Originals are never edited or deleted">
            <DefinitionList
              items={[
                { label: "Proof ID", value: <span className="mono">{data.proof_id}</span> },
                { label: "Source ZIP", value: data.archive_name },
                { label: "Internal path", value: <span className="mono small break">{data.internal_path}</span> },
                { label: "SHA-256", value: <span className="mono tiny break">{data.sha256}</span> },
                { label: "Perceptual hash", value: <span className="mono">{data.phash || "—"}</span> },
                { label: "Imported", value: dateTime(data.imported_at) },
                { label: "Processed", value: dateTime(data.processed_at) },
                { label: "Language hint", value: data.language_hint || "—" },
                {
                  label: "Duplicate of",
                  value: data.duplicate_of
                    ? <Link className="text-link" to={`/evidence/${data.duplicate_of.id}`}>{data.duplicate_of.proof_id}</Link>
                    : "—",
                },
              ]}
            />
          </Card>

          <Card title="Review decisions" subtitle="Every action is written to the audit log">
            <div className="action-stack">
              <Button size="sm" icon={<TriangleAlert size={14} />} loading={busy}
                onClick={() => act(() => api.patch(`/api/evidence/${evidenceId}`, { readable: false, verification_status: "disputed" }), "Marked unreadable")}>
                Mark unreadable
              </Button>
              <Button size="sm" icon={<Copy size={14} />} onClick={() => setDuplicateOpen(true)}>Mark as duplicate</Button>
              <Button size="sm" icon={<Link2 size={14} />} onClick={() => setLinkOpen(true)}>Link to a record</Button>
            </div>
            <Field label="Reviewer notes">
              <Textarea rows={4} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="What did you verify? What remains uncertain?" />
            </Field>
            <Button size="sm" variant="primary" loading={busy}
              onClick={() => act(() => api.patch(`/api/evidence/${evidenceId}`, { notes }), "Notes saved")}>
              Save notes
            </Button>
          </Card>
        </div>

        <div className="evidence-right">
          {data.queue && data.queue.length > 0 && (
            <Card title="Verification queue" subtitle="Why this file needs attention">
              <div className="queue-reasons">
                {data.queue.map((item: any) => (
                  <div key={item.id} className="queue-reason">
                    <Badge status={item.status} />
                    <span>{item.reason}</span>
                    <span className="muted">priority {item.priority}</span>
                  </div>
                ))}
              </div>
              <Link to="/verification" className="text-link">Open workbench →</Link>
            </Card>
          )}

          <Card
            title="OCR transcript"
            subtitle={ocr ? `${ocr.engine} ${ocr.engine_version || ""} · ${percent(ocr.mean_confidence, 1)} mean confidence · ${ocr.block_count} blocks` : "Not processed yet"}
            actions={
              ocr?.text ? (
                <Button size="sm" variant="ghost" icon={<Clipboard size={14} />}
                  onClick={() => { navigator.clipboard?.writeText(ocr.text); toast.push("success", "OCR text copied"); }}>
                  Copy
                </Button>
              ) : null
            }
          >
            {ocr ? (
              <>
                <pre className="ocr-text">{ocr.text || "(No text recognised)"}</pre>
                <div className="ocr-foot">
                  <span className="muted">Languages: {ocr.languages || "unknown"} · {ocr.processing_ms ? `${(ocr.processing_ms / 1000).toFixed(1)}s` : "—"}</span>
                  <button className="text-link" onClick={() => setShowBlocks(!showBlocks)}>
                    {showBlocks ? "Hide" : "Show"} OCR blocks
                  </button>
                </div>
                {showBlocks && (
                  <div className="ocr-blocks">
                    {ocr.blocks.map((block: any) => (
                      <div className="ocr-block" key={block.index}>
                        <span className="mono small">{percent(block.confidence, 0)}</span>
                        <span>{block.text}</span>
                      </div>
                    ))}
                    {ocr.blocks_truncated && <p className="muted small">Showing first 400 blocks.</p>}
                  </div>
                )}
              </>
            ) : (
              <EmptyState
                icon={<FileText size={20} />}
                title="No OCR result yet"
                message="Queue this file for processing, or click Reprocess."
                action={<Button size="sm" variant="primary" onClick={() => act(() => api.post(`/api/evidence/${evidenceId}/reprocess`, { force: true, include_processed: true }), "Queued for OCR")}>Run OCR now</Button>}
              />
            )}
          </Card>

          <Card title="Classifications" subtitle="Rule-based, with visible reasons">
            {data.classifications?.length ? (
              <div className="class-list">
                {data.classifications.map((item: any, index: number) => (
                  <div key={`${item.category}-${index}`} className="class-row">
                    <div className="class-head">
                      <strong>{titleCase(item.category)}</strong>
                      <span className="class-conf">{percent(item.confidence, 0)}</span>
                      {item.is_primary && <span className="badge badge-blue">Primary</span>}
                    </div>
                    <div className="kv-chips">
                      {(item.reasons?.reasons || item.reasons?.matched || []).slice?.(0, 12).map((reason: any, i: number) => (
                        <span className="chip" key={i}>{typeof reason === "string" ? reason : reason.keyword || JSON.stringify(reason)}</span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted">Not classified yet.</p>
            )}
          </Card>

          <Card title="Linked business records" subtitle="Extracted records that cite this proof">
            {Object.keys(records).length === 0 ? (
              <EmptyState title="No linked records" message="This evidence did not produce structured records, or extraction flagged it for manual review." />
            ) : (
              <div className="linked-groups">
                {Object.entries(records).map(([type, list]: [string, any[]]) => (
                  <div key={type} className="linked-group">
                    <h4>{titleCase(type)} <span>{list.length}</span></h4>
                    {list.map((record) => (
                      <button key={`${type}-${record.id}`} className="linked-row" onClick={() => setLinked({ type, id: record.id })}>
                        <span className="mono">{record.code}</span>
                        <span className="linked-summary">
                          {record.invoice_number || record.customer_name || record.supplier_name || record.imei1 || record.product || record.platform || record.name || record.reference_number || "Open record"}
                        </span>
                        <Badge status={record.verification_status} />
                      </button>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </Card>

          {data.error_message && (
            <div className="error-box"><TriangleAlert size={18} /><div><strong>Processing message</strong><p>{data.error_message}</p></div></div>
          )}
        </div>
      </div>

      {zoom && (
        <div className="image-overlay" onClick={() => setZoom(false)}>
          <img src={data.image_url} alt={data.filename} />
          <button className="overlay-close" onClick={() => setZoom(false)}>Close ✕</button>
        </div>
      )}

      <Modal open={reprocessOpen} onClose={() => setReprocessOpen(false)} title="Reprocess evidence"
        footer={<>
          <Button variant="ghost" onClick={() => setReprocessOpen(false)}>Cancel</Button>
          <Button variant="primary" loading={busy} onClick={async () => {
            await act(() => api.post(`/api/evidence/${evidenceId}/reprocess`, { engine, language, force: true, include_processed: true, start: true }), "Queued for reprocessing");
            setReprocessOpen(false);
          }}>Queue OCR</Button>
        </>}>
        <p className="muted">Reprocessing replaces unverified auto-extracted records. Verified records are never deleted.</p>
        <div className="form-grid">
          <Field label="OCR engine"><Select value={engine} onChange={(event) => setEngine(event.target.value)}>
            <option value="paddle">PaddleOCR (English / Chinese)</option>
            <option value="tesseract">Tesseract (Bengali / fallback)</option>
          </Select></Field>
          <Field label="Language"><Select value={language} onChange={(event) => setLanguage(event.target.value)}>
            <option value="auto">Auto-detect</option>
            <option value="en">English</option>
            <option value="bn">Bengali</option>
            <option value="zh">Chinese</option>
            <option value="mixed">Mixed</option>
          </Select></Field>
        </div>
      </Modal>

      <Modal open={duplicateOpen} onClose={() => setDuplicateOpen(false)} title="Mark as duplicate" width={520}
        footer={<>
          <Button variant="ghost" onClick={() => setDuplicateOpen(false)}>Cancel</Button>
          <Button variant="primary" loading={busy} onClick={async () => {
            await act(() => api.post(`/api/evidence/${evidenceId}/duplicate`, { duplicate_of_proof: duplicateProof }), "Marked as duplicate");
            setDuplicateOpen(false);
          }}>Mark duplicate</Button>
        </>}>
        <p className="muted">This keeps the file and never deletes it. Enter the Proof ID of the original.</p>
        <Field label="Original Proof ID"><Input value={duplicateProof} onChange={(event) => setDuplicateProof(event.target.value)} placeholder="PRF-000001" /></Field>
      </Modal>

      <Modal open={linkOpen} onClose={() => setLinkOpen(false)} title="Link evidence to a record" width={680}>
        <div className="form-grid">
          <Field label="Record type"><Select value={linkType} onChange={(event) => setLinkType(event.target.value)}>
            {Object.keys(LINK_TYPES).map((key) => <option key={key} value={key}>{titleCase(key)}</option>)}
          </Select></Field>
          <Field label="Search records"><Input value={linkQuery} onChange={(event) => setLinkQuery(event.target.value)} placeholder="Code, invoice, name…" /></Field>
        </div>
        <div className="link-results">
          {linkResults.loading && <Spinner label="Searching…" />}
          {(linkResults.data?.items || []).map((record: any) => (
            <button key={record.id} className="link-row" disabled={busy} onClick={async () => {
              await act(() => api.post(`/api/evidence/${evidenceId}/links`, {
                record_type: LINK_TYPES[linkType], record_id: record.id, role: "supports",
              }), "Evidence linked to record");
              setLinkOpen(false);
            }}>
              <span className="mono">{record.code}</span>
              <span>{record.invoice_number || record.name || record.customer_name || record.supplier_name || record.imei1 || record.product || record.platform || record.reference_number || ""}</span>
              <Badge status={record.verification_status} />
            </button>
          ))}
          {linkResults.data && (linkResults.data.items || []).length === 0 && <p className="muted">No matching records.</p>}
        </div>
      </Modal>

      <RecordDrawer
        type={linked?.type || ""}
        id={linked?.id || null}
        open={linked !== null}
        onClose={() => setLinked(null)}
        onChanged={reload}
      />
    </div>
  );
}
