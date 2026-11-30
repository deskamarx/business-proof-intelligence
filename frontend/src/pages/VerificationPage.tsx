import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, BadgeCheck, Ban, Check, ChevronLeft, ChevronRight, Copy, EyeOff, FileText,
  Link2, ListChecks, RefreshCw, Search, ShieldAlert, ShieldX, SkipForward, Sparkles,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DefinitionList, EmptyState, ErrorBox, Field, Input, Modal, Select,
  Spinner, Textarea, Tabs, useToast,
} from "../components/ui";
import { api } from "../lib/api";
import { useApiGet, useDebounced } from "../lib/hooks";
import { dateTime, money, percent, titleCase } from "../lib/format";
import { RECORD_CONFIGS, readValue } from "../lib/records";

const LINK_TYPES: Record<string, string> = {
  sales: "sale", purchases: "purchase", transactions: "transaction",
  inventory: "inventory", imei: "imei", customers: "customer",
  suppliers: "supplier", conversations: "conversation",
};

export default function VerificationPage() {
  const toast = useToast();
  const [status, setStatus] = useState("pending");
  const [typeFilter, setTypeFilter] = useState("");
  const [q, setQ] = useState("");
  const debouncedQ = useDebounced(q, 300);
  const [selected, setSelected] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState("");
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, any>>({});
  const [duplicateOpen, setDuplicateOpen] = useState(false);
  const [duplicateProof, setDuplicateProof] = useState("");
  const [linkOpen, setLinkOpen] = useState(false);
  const [linkType, setLinkType] = useState("sales");
  const [linkQuery, setLinkQuery] = useState("");
  const debouncedLinkQuery = useDebounced(linkQuery, 300);
  const [reprocessOpen, setReprocessOpen] = useState(false);
  const [engine, setEngine] = useState("paddle");
  const [language, setLanguage] = useState("auto");

  const queue = useApiGet<any>(
    `/api/verification/queue?status=${status}&size=100${typeFilter ? `&item_type=${typeFilter}` : ""}${debouncedQ ? `&reason=${encodeURIComponent(debouncedQ)}` : ""}`,
    [status, typeFilter, debouncedQ],
  );
  const stats = useApiGet<any>("/api/verification/stats", []);
  const linkResults = useApiGet<any>(
    linkOpen ? `/api/records/${linkType}?size=8&q=${encodeURIComponent(debouncedLinkQuery)}` : null,
    [linkOpen, linkType, debouncedLinkQuery],
  );

  const items = queue.data?.items || [];
  const pendingCount = stats.data?.queue?.pending || 0;
  const config = selected?.record_type ? RECORD_CONFIGS[selected.record_type] : null;

  useEffect(() => {
    if (!selected && items.length > 0) selectItem(items[0]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, selected]);

  const selectItem = (item: any) => {
    setSelected(item);
    setNotes("");
    setEditing(false);
    const next: Record<string, any> = {};
    if (item.record && item.record_type && RECORD_CONFIGS[item.record_type]) {
      for (const field of RECORD_CONFIGS[item.record_type].fields) {
        next[field.key] = readValue(item.record, field);
      }
    }
    setValues(next);
  };

  const refreshAll = useCallback(() => {
    queue.reload();
    stats.reload();
  }, [queue, stats]);

  const selectNext = useCallback(() => {
    const index = items.findIndex((item: any) => item.id === selected?.id);
    const next = items[index + 1] || items.find((item: any) => item.id !== selected?.id) || null;
    setSelected(null);
    if (next) selectItem(next);
    setNotes("");
    setEditing(false);
  }, [items, selected]);

  const act = async (payload: any, message: string) => {
    if (!selected) return;
    setBusy(true);
    try {
      await api.post(`/api/verification/queue/${selected.id}/action`, payload);
      toast.push("success", message);
      setSelected(null);
      setEditing(false);
      setNotes("");
      setTimeout(() => {
        queue.reload();
        stats.reload();
      }, 150);
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  const saveEdits = async () => {
    if (!selected?.record_type || !selected.record) return;
    const changes: Record<string, any> = {};
    for (const field of config?.fields || []) {
      const before = readValue(selected.record, field);
      const after = values[field.key];
      if (String(before ?? "") === String(after ?? "")) continue;
      if (field.type === "money") changes[field.key] = after === "" ? null : String(after);
      else if (field.type === "number") changes[field.key] = after === "" ? null : Number(after);
      else changes[field.key] = after === "" ? null : after;
    }
    if (Object.keys(changes).length === 0) {
      toast.push("info", "No field changes");
      setEditing(false);
      return;
    }
    setBusy(true);
    try {
      await api.post(`/api/verification/queue/${selected.id}/action`, {
        action: "edit", record_type: selected.record_type, changes, notes: notes || null,
      });
      toast.push("success", "Record corrected");
      setEditing(false);
      queue.reload();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || editing) return;
      if (event.key.toLowerCase() === "a") act({ action: "approve", notes: notes || null }, "Approved");
      if (event.key.toLowerCase() === "r") act({ action: "reject", notes: notes || null }, "Rejected");
      if (event.key.toLowerCase() === "d") act({ action: "dispute", notes: notes || null }, "Marked disputed");
      if (event.key === "ArrowRight") selectNext();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, notes, editing, items]);

  const evidence = selected?.evidence;
  const record = selected?.record;

  return (
    <div>
      <PageHeader
        eyebrow="Human-in-the-loop"
        title="Verification Workbench"
        subtitle="The only place a record becomes trusted. Shortcuts: A approve · R reject · D dispute · → next."
        actions={
          <>
            <span className="queue-counter">{pendingCount.toLocaleString()} pending</span>
            <Button size="sm" icon={<RefreshCw size={14} />} onClick={refreshAll}>Refresh</Button>
          </>
        }
      />

      <div className="workbench">
        <aside className="wb-queue">
          <div className="wb-queue-head">
            <Tabs
              value={status}
              onChange={(value) => { setStatus(value); setSelected(null); }}
              tabs={[
                { key: "pending", label: "Pending", count: stats.data?.queue?.pending },
                { key: "resolved", label: "Resolved", count: stats.data?.queue?.resolved },
                { key: "all", label: "All" },
              ]}
            />
            <div className="search-field small">
              <Search size={14} />
              <Input value={q} onChange={(event) => setQ(event.target.value)} placeholder="Filter reason…" />
            </div>
            <Select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}>
              <option value="">All item types</option>
              <option value="evidence">Whole evidence</option>
              <option value="record">Extracted record</option>
            </Select>
          </div>
          <div className="wb-list">
            {queue.loading && !queue.data && <Spinner label="Loading queue…" />}
            {items.map((item: any) => (
              <button
                key={item.id}
                className={`wb-item ${selected?.id === item.id ? "active" : ""}`}
                onClick={() => selectItem(item)}
              >
                <div className="wb-item-top">
                  <span className="mono">{item.evidence?.proof_id || `#${item.item_id}`}</span>
                  <Badge status={item.status} />
                </div>
                <div className="wb-item-reason">{item.reason}</div>
                <div className="wb-item-foot">
                  <span>{item.record_type ? titleCase(item.record_type) : titleCase(item.item_type)}</span>
                  <span>P{item.priority}</span>
                </div>
              </button>
            ))}
            {!queue.loading && items.length === 0 && (
              <EmptyState icon={<ListChecks size={22} />} title="Queue is clear" message="Nothing awaiting review in this filter." />
            )}
          </div>
        </aside>

        <section className="wb-main">
          {!selected ? (
            <div className="wb-empty">
              <EmptyState
                icon={<BadgeCheck size={28} />}
                title="Select an item to review"
                message="Each item shows the original evidence beside the extracted values. Approve only what you can see."
              />
            </div>
          ) : (
            <>
              <div className="wb-toolbar">
                <div>
                  <span className="eyebrow">Queue item #{selected.id}</span>
                  <h2>{evidence?.proof_id || `Record #${selected.item_id}`}</h2>
                  <p className="muted small">{selected.reason}</p>
                </div>
                <div className="wb-nav">
                  <Button size="sm" icon={<SkipForward size={14} />} onClick={selectNext}>Skip</Button>
                  <Link to={evidence ? `/evidence/${evidence.id}` : "/evidence"}><Button size="sm" variant="ghost" icon={<FileText size={14} />}>Full evidence</Button></Link>
                </div>
              </div>

              <div className="wb-split">
                <div className="wb-evidence">
                  {evidence ? (
                    <>
                      <div className="wb-image">
                        <img src={evidence.image_url} alt={evidence.filename} />
                      </div>
                      <div className="wb-evidence-meta">
                        <span className="mono">{evidence.proof_id}</span>
                        <span>{evidence.filename}</span>
                        <Badge status={evidence.status} />
                      </div>
                      <div className="wb-ocr">
                        <h4><FileText size={14} /> OCR text (verbatim)</h4>
                        <pre>{selected.ocr_excerpt || "No OCR text."}</pre>
                      </div>
                      <div className="wb-mini-actions">
                        <Button size="sm" variant="ghost" icon={<EyeOff size={14} />} loading={busy}
                          onClick={() => act({ action: "unreadable", notes: notes || null }, "Marked unreadable")}>
                          Unreadable
                        </Button>
                        <Button size="sm" variant="ghost" icon={<Copy size={14} />} onClick={() => setDuplicateOpen(true)}>Duplicate</Button>
                        <Button size="sm" variant="ghost" icon={<Link2 size={14} />} onClick={() => setLinkOpen(true)}>Link record</Button>
                        <Button size="sm" variant="ghost" icon={<RefreshCw size={14} />} onClick={() => setReprocessOpen(true)}>Reprocess</Button>
                      </div>
                    </>
                  ) : (
                    <EmptyState title="Evidence unavailable" message="This queue item does not reference an evidence file." />
                  )}
                </div>

                <div className="wb-record">
                  {record && config ? (
                    <>
                      <div className="wb-record-head">
                        <div>
                          <span className="eyebrow">{titleCase(selected.record_type)} · {record.code}</span>
                          <h3>
                            {record.total_minor !== undefined && record.total_minor !== null
                              ? money(record.total_minor, record.currency)
                              : record.amount_minor !== undefined && record.amount_minor !== null
                                ? money(record.amount_minor, record.currency)
                                : "No amount extracted"}
                          </h3>
                          <div className="record-meta">
                            <Badge status={record.verification_status} />
                            <span className="muted">Confidence {percent(record.confidence, 0)}</span>
                          </div>
                        </div>
                        {!editing ? (
                          <Button size="sm" onClick={() => setEditing(true)}>Edit fields</Button>
                        ) : (
                          <div className="row-actions">
                            <Button size="sm" variant="primary" loading={busy} icon={<Check size={14} />} onClick={saveEdits}>Save</Button>
                            <Button size="sm" variant="ghost" onClick={() => { setEditing(false); selectItem(selected); }}>Cancel</Button>
                          </div>
                        )}
                      </div>

                      {editing ? (
                        <div className="form-grid wb-form">
                          {config.fields.map((field) => (
                            <Field key={field.key} label={field.label} className={field.wide ? "span-2" : ""}>
                              {field.type === "textarea" ? (
                                <Textarea rows={2} value={values[field.key] ?? ""} onChange={(event) => setValues({ ...values, [field.key]: event.target.value })} />
                              ) : field.type === "select" ? (
                                <Select value={values[field.key] ?? ""} onChange={(event) => setValues({ ...values, [field.key]: event.target.value })}>
                                  {(field.options || []).map((option) => <option key={option} value={option}>{option}</option>)}
                                </Select>
                              ) : (
                                <Input
                                  type={field.type === "date" ? "date" : field.type === "number" || field.type === "money" ? "number" : "text"}
                                  step={field.type === "money" ? "0.01" : undefined}
                                  value={values[field.key] ?? ""}
                                  onChange={(event) => setValues({ ...values, [field.key]: event.target.value })}
                                />
                              )}
                            </Field>
                          ))}
                        </div>
                      ) : (
                        <DefinitionList
                          items={config.fields
                            .filter((field) => !["notes", "verification_status"].includes(field.key))
                            .map((field) => {
                              let value: React.ReactNode = record[field.read || field.key];
                              if (field.type === "money") value = money(record[field.read || field.key], record.currency);
                              if (field.type === "date") value = record[field.key] ? String(record[field.key]).slice(0, 10) : "—";
                              return { label: field.label, value: value ?? "—" };
                            })}
                        />
                      )}

                      <div className="wb-proof">
                        <h4>Source proof</h4>
                        {record.proofs?.map((proof: any) => (
                          <Link to={`/evidence/${proof.evidence_id}`} key={proof.proof_id} className="wb-proof-row">
                            <img src={proof.thumbnail_url} alt="" />
                            <span className="mono">{proof.proof_id}</span>
                            <span>{proof.filename}</span>
                            <ArrowRight size={14} />
                          </Link>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="wb-whole-evidence">
                      <h3>Whole-evidence review</h3>
                      <p className="muted">
                        No structured record was confidently extracted. Inspect the image and OCR text, then
                        verify the evidence itself or send it back for reprocessing.
                      </p>
                      <DefinitionList items={[
                        { label: "Proof ID", value: <span className="mono">{evidence?.proof_id}</span> },
                        { label: "Filename", value: evidence?.filename },
                        { label: "Imported", value: dateTime(evidence?.imported_at) },
                        { label: "OCR", value: <Badge status={evidence?.ocr_status} /> },
                      ]} />
                    </div>
                  )}

                  <div className="wb-notes">
                    <Field label="Decision note (saved with the audit entry)">
                      <Textarea rows={2} value={notes} onChange={(event) => setNotes(event.target.value)}
                        placeholder="e.g. Amount matches bKash screenshot; customer name confirmed by phone number." />
                    </Field>
                  </div>

                  <div className="wb-decisions">
                    <Button variant="success" size="md" loading={busy} icon={<BadgeCheck size={16} />}
                      onClick={() => act({ action: "approve", notes: notes || null }, "Approved and verified")}>
                      Approve &amp; verify
                    </Button>
                    <Button variant="danger" size="md" loading={busy} icon={<ShieldX size={16} />}
                      onClick={() => act({ action: "reject", notes: notes || null }, "Rejected")}>
                      Reject
                    </Button>
                    <Button variant="warning" size="md" loading={busy} icon={<ShieldAlert size={16} />}
                      onClick={() => act({ action: "dispute", notes: notes || null }, "Marked disputed")}>
                      Dispute
                    </Button>
                    <Button variant="ghost" size="md" loading={busy} icon={<Ban size={15} />}
                      onClick={() => act({ action: "note", notes: notes || null }, "Note saved; item stays in queue")}>
                      Save note only
                    </Button>
                  </div>
                  <p className="muted tiny">
                    Approving changes only this record. Related payments are not marked received unless you explicitly
                    approve a reconciliation match.
                  </p>
                </div>
              </div>
            </>
          )}
        </section>
      </div>

      <Modal open={duplicateOpen} onClose={() => setDuplicateOpen(false)} title="Mark evidence as duplicate" width={520}
        footer={<>
          <Button variant="ghost" onClick={() => setDuplicateOpen(false)}>Cancel</Button>
          <Button variant="primary" loading={busy} onClick={async () => {
            await act({ action: "duplicate", duplicate_of_proof: duplicateProof, notes: notes || null }, "Marked duplicate");
            setDuplicateOpen(false);
          }}>Mark duplicate</Button>
        </>}>
        <Field label="Original Proof ID"><Input value={duplicateProof} onChange={(event) => setDuplicateProof(event.target.value)} placeholder="PRF-000001" /></Field>
      </Modal>

      <Modal open={linkOpen} onClose={() => setLinkOpen(false)} title="Link evidence to another record" width={680}>
        <div className="form-grid">
          <Field label="Record type"><Select value={linkType} onChange={(event) => setLinkType(event.target.value)}>
            {Object.keys(LINK_TYPES).map((key) => <option key={key} value={key}>{titleCase(key)}</option>)}
          </Select></Field>
          <Field label="Search"><Input value={linkQuery} onChange={(event) => setLinkQuery(event.target.value)} placeholder="Code, invoice, name…" /></Field>
        </div>
        <div className="link-results">
          {(linkResults.data?.items || []).map((candidate: any) => (
            <button key={candidate.id} className="link-row" disabled={busy} onClick={async () => {
              await act({ action: "link", link_record_type: LINK_TYPES[linkType], link_record_id: candidate.id, notes: notes || null }, "Linked");
              setLinkOpen(false);
            }}>
              <span className="mono">{candidate.code}</span>
              <span>{candidate.invoice_number || candidate.name || candidate.customer_name || candidate.supplier_name || candidate.imei1 || candidate.product || candidate.platform || candidate.reference_number || ""}</span>
              <Badge status={candidate.verification_status} />
            </button>
          ))}
          {linkResults.data && (linkResults.data.items || []).length === 0 && <p className="muted">No matching records.</p>}
        </div>
      </Modal>

      <Modal open={reprocessOpen} onClose={() => setReprocessOpen(false)} title="Reprocess this evidence"
        footer={<>
          <Button variant="ghost" onClick={() => setReprocessOpen(false)}>Cancel</Button>
          <Button variant="primary" loading={busy} onClick={async () => {
            await act({ action: "reprocess", engine, language, notes: notes || null }, "Queued for reprocessing");
            setReprocessOpen(false);
          }}>Queue reprocess</Button>
        </>}>
        <div className="form-grid">
          <Field label="Engine"><Select value={engine} onChange={(event) => setEngine(event.target.value)}>
            <option value="paddle">PaddleOCR</option>
            <option value="tesseract">Tesseract</option>
          </Select></Field>
          <Field label="Language"><Select value={language} onChange={(event) => setLanguage(event.target.value)}>
            <option value="auto">Auto</option><option value="en">English</option><option value="bn">Bengali</option>
            <option value="zh">Chinese</option><option value="mixed">Mixed</option>
          </Select></Field>
        </div>
      </Modal>
    </div>
  );
}
