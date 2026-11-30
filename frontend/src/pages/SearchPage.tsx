import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  ArrowRight, FileText, Images, Search as SearchIcon, Sparkles,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import RecordDrawer from "../components/RecordDrawer";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, Spinner } from "../components/ui";
import { useApiGet } from "../lib/hooks";
import { date, money, titleCase } from "../lib/format";

const RECORD_KEYS: Record<string, string> = {
  sales: "sales", purchases: "purchases", transactions: "transactions",
  imei: "imei", customers: "customers", suppliers: "suppliers", conversations: "conversations",
};

export default function SearchPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const initial = params.get("q") || "";
  const [term, setTerm] = useState(initial);
  const [submitted, setSubmitted] = useState(initial);
  const [selected, setSelected] = useState<{ type: string; id: number } | null>(null);
  const { data, loading, error } = useApiGet<any>(
    submitted ? `/api/search?q=${encodeURIComponent(submitted)}&limit=12` : null,
    [submitted],
  );

  useEffect(() => {
    setTerm(initial);
    setSubmitted(initial);
  }, [initial]);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const value = term.trim();
    setSubmitted(value);
    setParams(value ? { q: value } : {});
  };

  const results = data?.results || {};

  return (
    <div>
      <PageHeader
        eyebrow="Everything, cross-referenced"
        title="Global Search"
        subtitle="Search Proof IDs, invoices, IMEIs, customers, suppliers and the full OCR text of every image."
      />

      <Card>
        <form className="search-hero" onSubmit={submit}>
          <SearchIcon size={20} />
          <Input
            autoFocus
            value={term}
            onChange={(event) => setTerm(event.target.value)}
            placeholder="e.g. PRF-000042, bKash TrxID, IMEI, customer phone, Bengali OCR text…"
          />
          <Button type="submit" variant="primary">Search</Button>
        </form>
        <div className="search-hints">
          <span><kbd>PRF-000001</kbd> exact proof reference</span>
          <span><kbd>017…</kbd> phone number</span>
          <span><kbd>INV-2025</kbd> invoice reference</span>
          <span><kbd>imei</kbd> device identifier</span>
        </div>
      </Card>

      {error && <ErrorBox message={error} />}
      {loading && <Spinner label="Searching local evidence…" />}

      {!loading && submitted && data && data.total === 0 && (
        <EmptyState
          icon={<SearchIcon size={24} />}
          title="No matches"
          message={`Nothing in the local vault matches “${submitted}”. Try a shorter term, a phone number fragment, or a Proof ID.`}
        />
      )}

      {data && data.total > 0 && (
        <p className="result-strip">{data.total} results for “{data.query}” across {Object.keys(results).length} categories</p>
      )}

      {results.evidence && results.evidence.length > 0 && (
        <Card title="Evidence" subtitle="Original files and their permanent Proof IDs" padded={false}>
          <div className="search-evidence">
            {results.evidence.map((item: any) => (
              <Link key={item.id} to={`/evidence/${item.id}`} className="search-evidence-card">
                <img src={item.thumbnail_url} alt="" loading="lazy" />
                <div>
                  <strong className="mono">{item.proof_id}</strong>
                  <span>{item.filename}</span>
                  <span className="muted small">{item.archive_name}</span>
                </div>
                <Badge status={item.status} />
              </Link>
            ))}
          </div>
        </Card>
      )}

      {results.ocr_text && results.ocr_text.length > 0 && (
        <Card title="OCR text matches" subtitle="Full-text matches inside recognised image text">
          <div className="linked-groups">
            {results.ocr_text.map((item: any) => (
              <Link key={item.id} to={`/evidence/${item.id}`} className="search-row">
                <FileText size={16} />
                <span className="mono">{item.proof_id}</span>
                <span>{item.filename}</span>
                <ArrowRight size={14} />
              </Link>
            ))}
          </div>
        </Card>
      )}

      {results.sales && <SalesResults rows={results.sales} onOpen={(id) => setSelected({ type: "sales", id })} />}
      {results.purchases && <PurchaseResults rows={results.purchases} onOpen={(id) => setSelected({ type: "purchases", id })} />}
      {results.transactions && <TransactionResults rows={results.transactions} onOpen={(id) => setSelected({ type: "transactions", id })} />}
      {results.imei && <IMEIResults rows={results.imei} onOpen={(id) => setSelected({ type: "imei", id })} />}

      {(results.customers || results.suppliers || results.conversations) && (
        <Card title="Parties & conversations" subtitle="Named entities found in evidence">
          <div className="search-entities">
            {(results.customers || []).map((row: any) => (
              <button key={`c-${row.id}`} className="entity-chip" onClick={() => setSelected({ type: "customers", id: row.id })}>
                <span className="entity-kind">Customer</span>
                <strong>{row.name}</strong>
                <span className="muted">{row.phone || "no phone"}</span>
              </button>
            ))}
            {(results.suppliers || []).map((row: any) => (
              <button key={`s-${row.id}`} className="entity-chip" onClick={() => setSelected({ type: "suppliers", id: row.id })}>
                <span className="entity-kind">Supplier</span>
                <strong>{row.name}</strong>
                <span className="muted">{row.phone || "no phone"}</span>
              </button>
            ))}
            {(results.conversations || []).map((row: any) => (
              <button key={`v-${row.id}`} className="entity-chip" onClick={() => setSelected({ type: "conversations", id: row.id })}>
                <span className="entity-kind">{titleCase(row.platform)}</span>
                <strong>{row.code}</strong>
                <span className="muted">{row.matched_message ? `matched: ${row.matched_message.slice(0, 50)}…` : "conversation"}</span>
              </button>
            ))}
          </div>
        </Card>
      )}

      {!submitted && (
        <Card>
          <EmptyState
            icon={<Sparkles size={22} />}
            title="Search the whole business vault"
            message="Every record is linked to a proof. Search a customer name, a payment reference, a phone number, or a snippet of Bengali, English or Chinese OCR text."
            action={
              <div className="quick-links">
                <Button size="sm" icon={<Images size={14} />} onClick={() => navigate("/evidence")}>Browse evidence</Button>
                <Button size="sm" onClick={() => navigate("/verification")}>Review queue</Button>
              </div>
            }
          />
        </Card>
      )}

      <RecordDrawer
        type={selected?.type || ""}
        id={selected?.id || null}
        open={selected !== null}
        onClose={() => setSelected(null)}
      />
    </div>
  );
}

function SalesResults({ rows, onOpen }: { rows: any[]; onOpen: (id: number) => void }) {
  return (
    <Card title="Sales" subtitle="Matching sales and customer invoices">
      <div className="linked-groups">
        {rows.map((row) => (
          <button key={row.id} className="search-row" onClick={() => onOpen(row.id)}>
            <span className="mono">{row.code}</span>
            <span>{row.invoice || "no invoice"}</span>
            <span>{row.customer || "unknown customer"}</span>
            <strong>{money(row.total_minor, row.currency)}</strong>
            <Badge status={row.verification_status} />
          </button>
        ))}
      </div>
    </Card>
  );
}

function PurchaseResults({ rows, onOpen }: { rows: any[]; onOpen: (id: number) => void }) {
  return (
    <Card title="Purchases" subtitle="Matching purchases and supplier invoices">
      <div className="linked-groups">
        {rows.map((row) => (
          <button key={row.id} className="search-row" onClick={() => onOpen(row.id)}>
            <span className="mono">{row.code}</span>
            <span>{row.invoice || "no invoice"}</span>
            <span>{row.supplier || "unknown supplier"}</span>
            <strong>{money(row.total_minor, row.currency)}</strong>
            <Badge status={row.verification_status} />
          </button>
        ))}
      </div>
    </Card>
  );
}

function TransactionResults({ rows, onOpen }: { rows: any[]; onOpen: (id: number) => void }) {
  return (
    <Card title="Transactions" subtitle="Payment references and transfers">
      <div className="linked-groups">
        {rows.map((row) => (
          <button key={row.id} className="search-row" onClick={() => onOpen(row.id)}>
            <span className="mono">{row.code}</span>
            <span>{row.reference || "no reference"}</span>
            <span>{row.method || "method unknown"}</span>
            <span className="muted">{date(row.date)}</span>
            <strong>{money(row.amount_minor, row.currency)}</strong>
            <Badge status={row.verification_status} />
          </button>
        ))}
      </div>
    </Card>
  );
}

function IMEIResults({ rows, onOpen }: { rows: any[]; onOpen: (id: number) => void }) {
  return (
    <Card title="IMEI register" subtitle="Device identifiers (stored as text)">
      <div className="linked-groups">
        {rows.map((row) => (
          <button key={row.id} className="search-row" onClick={() => onOpen(row.id)}>
            <span className="mono">{row.imei1 || row.serial || row.code}</span>
            <span>{row.model || "model unknown"}</span>
            <Badge status={row.checksum_valid === true ? "verified" : row.checksum_valid === false ? "failed" : "unverified"}>
              {row.checksum_valid === true ? "Checksum valid" : row.checksum_valid === false ? "Checksum invalid" : "Not checked"}
            </Badge>
            <Badge status={row.verification_status} />
          </button>
        ))}
      </div>
    </Card>
  );
}
