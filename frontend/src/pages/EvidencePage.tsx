import React, { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Copy, Grid3X3, Images, LayoutList, RefreshCw, Search, UploadCloud,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import {
  Badge, Button, Card, DataTable, EmptyState, ErrorBox, Input, Pagination, Select, Spinner, Tabs,
} from "../components/ui";
import { buildQuery, useApiGet, useDebounced } from "../lib/hooks";
import { bytes, date, timeAgo, titleCase } from "../lib/format";

export default function EvidencePage() {
  const [q, setQ] = useState("");
  const debouncedQ = useDebounced(q, 350);
  const [status, setStatus] = useState("");
  const [ocrStatus, setOcrStatus] = useState("");
  const [duplicate, setDuplicate] = useState("");
  const [readable, setReadable] = useState("");
  const [view, setView] = useState<"grid" | "list">("grid");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(48);
  const navigate = useNavigate();

  const path = useMemo(
    () => "/api/evidence" + buildQuery({
      q: debouncedQ, status, ocr_status: ocrStatus, duplicate, readable: readable || undefined,
      page, size,
    }),
    [debouncedQ, status, ocrStatus, duplicate, readable, page, size],
  );
  const { data, loading, error, reload } = useApiGet<any>(path);
  const items = data?.items || [];

  return (
    <div>
      <PageHeader
        title="Evidence Explorer"
        subtitle="Every original image is immutable, hashed, and addressable by a permanent Proof ID."
        actions={
          <>
            <Button size="sm" icon={<RefreshCw size={14} />} onClick={reload}>Refresh</Button>
            <Link to="/imports"><Button size="sm" variant="primary" icon={<UploadCloud size={15} />}>Import ZIP</Button></Link>
          </>
        }
      />

      <Card padded={false}>
        <div className="toolbar">
          <div className="search-field grow">
            <Search size={16} />
            <Input
              value={q}
              onChange={(event) => { setQ(event.target.value); setPage(1); }}
              placeholder="Search Proof ID, filename, SHA-256, internal path or OCR text…"
            />
          </div>
          <Select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
            <option value="">All statuses</option>
            {["imported", "queued", "processing", "processed", "failed", "unsupported", "corrupted"].map((value) => (
              <option key={value} value={value}>{titleCase(value)}</option>
            ))}
          </Select>
          <Select value={ocrStatus} onChange={(event) => { setOcrStatus(event.target.value); setPage(1); }}>
            <option value="">All OCR states</option>
            {["pending", "processing", "done", "empty", "failed", "skipped"].map((value) => (
              <option key={value} value={value}>{titleCase(value)}</option>
            ))}
          </Select>
          <Select value={duplicate} onChange={(event) => { setDuplicate(event.target.value); setPage(1); }}>
            <option value="">Duplicates: any</option>
            <option value="exact">Exact duplicates</option>
            <option value="visual">Visual near-duplicates</option>
            <option value="none">Unique only</option>
          </Select>
          <Select value={readable} onChange={(event) => { setReadable(event.target.value); setPage(1); }}>
            <option value="">Readability: any</option>
            <option value="false">Unreadable</option>
            <option value="true">Readable</option>
          </Select>
          <div className="view-toggle">
            <button className={view === "grid" ? "active" : ""} onClick={() => setView("grid")} title="Grid view"><Grid3X3 size={16} /></button>
            <button className={view === "list" ? "active" : ""} onClick={() => setView("list")} title="List view"><LayoutList size={16} /></button>
          </div>
        </div>

        <div className="result-strip">
          <span>{data?.total?.toLocaleString() || 0} evidence files</span>
          <Link to="/processing" className="text-link">Processing centre →</Link>
        </div>

        {error && <div className="pad"><ErrorBox message={error} retry={reload} /></div>}
        {loading && items.length === 0 && <Spinner label="Loading evidence…" />}

        {view === "grid" && (
          <div className="evidence-grid">
            {items.map((item: any) => (
              <Link to={`/evidence/${item.id}`} key={item.id} className="evidence-card">
                <div className="evidence-thumb">
                  {item.status === "unsupported" || item.status === "corrupted" ? (
                    <div className="thumb-placeholder">{item.file_ext || "file"}</div>
                  ) : (
                    <img src={item.thumbnail_url} alt={item.filename} loading="lazy" />
                  )}
                  <div className="evidence-badges">
                    <Badge status={item.status} />
                    {item.is_exact_duplicate && <span className="badge badge-red">Exact dup</span>}
                    {item.is_visual_duplicate && !item.is_exact_duplicate && <span className="badge badge-orange">Near dup</span>}
                  </div>
                </div>
                <div className="evidence-body">
                  <strong className="mono">{item.proof_id}</strong>
                  <span className="evidence-name" title={item.filename}>{item.filename}</span>
                  <div className="evidence-meta">
                    <span>{date(item.imported_at)}</span>
                    <span>{bytes(item.file_size)}</span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}

        {view === "list" && (
          <DataTable
            rows={items}
            rowKey={(row) => row.id}
            onRowClick={(row) => navigate(`/evidence/${row.id}`)}
            columns={[
              { key: "thumb", header: "", width: "64px", render: (row) => (
                <img className="table-thumb" src={row.thumbnail_url} alt="" loading="lazy" />
              ) },
              { key: "proof", header: "Proof ID", render: (row) => <span className="mono">{row.proof_id}</span> },
              { key: "filename", header: "Filename", render: (row) => <span title={row.filename}>{row.filename}</span> },
              { key: "archive", header: "Source ZIP", render: (row) => row.archive_name },
              { key: "size", header: "Size", align: "right", render: (row) => bytes(row.file_size) },
              { key: "status", header: "Status", render: (row) => <Badge status={row.status} /> },
              { key: "ocr", header: "OCR", render: (row) => <Badge status={row.ocr_status} /> },
              { key: "duplicate", header: "Duplicate", render: (row) => row.is_exact_duplicate ? "Exact" : row.is_visual_duplicate ? "Near" : "—" },
              { key: "imported", header: "Imported", render: (row) => timeAgo(row.imported_at) },
            ]}
            empty={
              <EmptyState
                icon={<Images size={22} />}
                title="No evidence matches these filters"
                message="Try clearing filters or import a ZIP archive."
              />
            }
          />
        )}

        {items.length === 0 && !loading && view === "grid" && (
          <EmptyState
            icon={<Images size={22} />}
            title="No evidence matches these filters"
            message="Try clearing filters or import a ZIP archive."
          />
        )}

        <Pagination
          page={data?.page || page}
          pages={data?.pages || 1}
          total={data?.total || 0}
          size={size}
          onPage={setPage}
          onSize={(value) => { setSize(value); setPage(1); }}
        />
      </Card>
    </div>
  );
}
