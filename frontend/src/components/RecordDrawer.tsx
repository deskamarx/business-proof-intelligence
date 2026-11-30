import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Check, ExternalLink, FileText, Pencil, ShieldCheck, ShieldX, X } from "lucide-react";
import { api } from "../lib/api";
import { dateTime, money, percent, statusClass } from "../lib/format";
import { RECORD_CONFIGS, readValue } from "../lib/records";
import {
  Badge, Button, DefinitionList, Drawer, ErrorBox, Field, Input, Select, Spinner, Textarea, useToast,
} from "./ui";

export function ProofGallery({ proofs, compact }: { proofs: any[]; compact?: boolean }) {
  if (!proofs || proofs.length === 0) {
    return <p className="muted small">No linked evidence.</p>;
  }
  return (
    <div className={`proof-gallery ${compact ? "compact" : ""}`}>
      {proofs.map((proof) => (
        <Link key={`${proof.proof_id}-${proof.role}`} to={`/evidence/${proof.evidence_id}`} className="proof-card">
          <div className="proof-thumb">
            <img src={proof.thumbnail_url} alt={proof.filename || proof.proof_id} loading="lazy" />
          </div>
          <div className="proof-meta">
            <strong>{proof.proof_id}</strong>
            <span title={proof.filename}>{proof.filename || "Evidence"}</span>
            <em>{proof.role}</em>
          </div>
          <ExternalLink size={14} className="proof-open" />
        </Link>
      ))}
    </div>
  );
}

export default function RecordDrawer({
  type,
  id,
  open,
  onClose,
  onChanged,
}: {
  type: string;
  id: number | null;
  open: boolean;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const config = RECORD_CONFIGS[type];
  const [record, setRecord] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [values, setValues] = useState<Record<string, any>>({});
  const [notes, setNotes] = useState("");
  const toast = useToast();

  const load = async () => {
    if (!id || !config) return;
    setLoading(true);
    try {
      const data = await api.get(`/api/records/${type}/${id}`);
      setRecord(data);
      const next: Record<string, any> = {};
      for (const field of config.fields) next[field.key] = readValue(data, field);
      setValues(next);
      setNotes(data.notes || "");
      setError(null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setEditing(false);
    if (open && id) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, id, type]);

  const save = async () => {
    if (!record) return;
    setSaving(true);
    try {
      const changes: Record<string, any> = {};
      for (const field of config.fields) {
        const before = readValue(record, field);
        const after = values[field.key];
        if (String(before ?? "") === String(after ?? "")) continue;
        if (field.type === "money") changes[field.key] = after === "" ? null : String(after);
        else if (field.type === "number") changes[field.key] = after === "" ? null : Number(after);
        else if (field.type === "date") changes[field.key] = after === "" ? null : after;
        else changes[field.key] = after === "" ? null : after;
      }
      if (Object.keys(changes).length === 0) {
        toast.push("info", "No changes to save");
        setEditing(false);
        return;
      }
      await api.patch(`/api/records/${type}/${id}`, { changes });
      toast.push("success", "Record updated and audit-logged");
      setEditing(false);
      await load();
      onChanged?.();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setSaving(false);
    }
  };

  const verify = async (approve: boolean) => {
    setSaving(true);
    try {
      await api.post(`/api/records/${type}/${id}/verify?approve=${approve}`, { notes: notes || null });
      toast.push("success", approve ? "Record verified" : "Record rejected");
      await load();
      onChanged?.();
    } catch (err: any) {
      toast.push("error", err.message);
    } finally {
      setSaving(false);
    }
  };

  const title = useMemo(() => {
    if (!record) return config?.singular || "Record";
    return record.code || `${config?.singular} #${id}`;
  }, [record, config, id]);

  const raw = record?.raw || {};
  const extractedFields = raw.fields || raw;

  return (
    <Drawer open={open} onClose={onClose} title={title} width={760}>
      {loading && <Spinner label="Loading record…" />}
      {error && <ErrorBox message={error} retry={load} />}
      {record && !loading && (
        <div className="record-detail">
          <div className="record-banner">
            <div>
              <div className="record-meta">
                <Badge status={record.verification_status} />
                <span className="muted">Confidence {percent(record.confidence, 0)}</span>
                {record.created_at && <span className="muted">Created {dateTime(record.created_at)}</span>}
              </div>
              <div className="record-title-row">
                {record.total_minor !== undefined && record.total_minor !== null && (
                  <span className="record-amount">{money(record.total_minor, record.currency)}</span>
                )}
                {record.amount_minor !== undefined && record.amount_minor !== null && (
                  <span className="record-amount">{money(record.amount_minor, record.currency)}</span>
                )}
                {record.default_price_minor !== undefined && record.default_price_minor !== null && (
                  <span className="record-amount">{money(record.default_price_minor, record.currency)}</span>
                )}
              </div>
            </div>
            <div className="record-actions">
              {!editing ? (
                <Button size="sm" icon={<Pencil size={14} />} onClick={() => setEditing(true)}>Edit</Button>
              ) : (
                <>
                  <Button size="sm" variant="primary" loading={saving} icon={<Check size={14} />} onClick={save}>Save</Button>
                  <Button size="sm" variant="ghost" onClick={() => { setEditing(false); load(); }}>Cancel</Button>
                </>
              )}
            </div>
          </div>

          <div className="record-actions-row">
            <Button size="sm" variant="success" loading={saving} icon={<ShieldCheck size={14} />} onClick={() => verify(true)}>
              Verify record
            </Button>
            <Button size="sm" variant="danger" loading={saving} icon={<ShieldX size={14} />} onClick={() => verify(false)}>
              Reject
            </Button>
          </div>

          {editing ? (
            <div className="form-grid">
              {config.fields.map((field) => (
                <Field key={field.key} label={field.label} className={field.wide ? "span-2" : ""}>
                  {field.type === "textarea" ? (
                    <Textarea
                      rows={3}
                      value={values[field.key] ?? ""}
                      onChange={(event) => setValues({ ...values, [field.key]: event.target.value })}
                    />
                  ) : field.type === "select" ? (
                    <Select
                      value={values[field.key] ?? ""}
                      onChange={(event) => setValues({ ...values, [field.key]: event.target.value })}
                    >
                      {(field.options || []).map((option) => (
                        <option key={option} value={option}>{option}</option>
                      ))}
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
                .filter((field) => !["notes"].includes(field.key))
                .map((field) => {
                  let value: React.ReactNode = record[field.read || field.key];
                  if (field.type === "money") value = money(record[field.read || field.key], record.currency);
                  if (field.type === "date") value = record[field.key] ? String(record[field.key]).slice(0, 10) : "—";
                  if (field.key === "verification_status") value = <Badge status={record.verification_status} />;
                  return { label: field.label, value: value ?? "—" };
                })}
            />
          )}

          {record.messages && record.messages.length > 0 && (
            <section className="detail-section">
              <h3>Transcript</h3>
              <div className="transcript">
                {record.messages.map((message: any) => (
                  <div key={message.index} className="transcript-line">
                    <span>{message.sender || "Unknown"}</span>
                    <p>{message.content}</p>
                  </div>
                ))}
              </div>
            </section>
          )}

          <section className="detail-section">
            <h3><FileText size={15} /> Source evidence</h3>
            <ProofGallery proofs={record.proofs || []} />
          </section>

          {record.original_values && Object.keys(record.original_values).length > 0 && (
            <section className="detail-section">
              <h3>Original extracted values (before edits)</h3>
              <div className="kv-chips">
                {Object.entries(record.original_values).map(([key, value]) => (
                  <span className="chip" key={key}><b>{key}</b>: {String(value)}</span>
                ))}
              </div>
            </section>
          )}

          <section className="detail-section">
            <h3>Reviewer notes</h3>
            <Textarea rows={2} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Why is this record verified, rejected or corrected?" />
            <p className="muted small">Saving notes with Verify or Reject writes them to the record and the audit log.</p>
          </section>

          <section className="detail-section">
            <details>
              <summary>Raw extraction data</summary>
              <pre className="code-block">{JSON.stringify(extractedFields, null, 2).slice(0, 12000)}</pre>
            </details>
          </section>
        </div>
      )}
    </Drawer>
  );
}
