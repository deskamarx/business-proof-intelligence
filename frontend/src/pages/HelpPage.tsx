import React from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, BadgeCheck, BookOpen, Cpu, FileSpreadsheet, Fingerprint, Languages,
  Layers, Lock, Search, ShieldCheck, UploadCloud, Workflow,
} from "lucide-react";
import { PageHeader } from "../components/Layout";
import { Badge, Card, CodeBlock } from "../components/ui";

const WORKFLOW = [
  { title: "Import", text: "Drop one or more ZIP archives. Each entry is validated for traversal, size and compression ratio before a single byte is extracted.", icon: UploadCloud },
  { title: "Preserve", text: "Every supported image is copied once, hashed with SHA-256, given a permanent Proof ID such as PRF-000001, and made read-only.", icon: Fingerprint },
  { title: "Recognise", text: "Local OCR runs on this computer. Bengali routes to Tesseract, Latin to Paddle en, Han to Paddle zh. Original text is never rewritten.", icon: Languages },
  { title: "Extract", text: "Conservative rules propose sales, purchases, payments, inventory, IMEIs, customers, suppliers and conversations — always provisional.", icon: Layers },
  { title: "Verify", text: "A human approves, rejects, disputes or corrects each record in the Verification Workbench. That decision is the source of trust.", icon: BadgeCheck },
  { title: "Reconcile", text: "Payments are matched to invoices with visible scores. A payment is marked received only when a human approves the match.", icon: Workflow },
  { title: "Export", text: "Generate a 17-sheet Excel workbook with Proof IDs on every row, hyperlinks back to evidence, and a manifest of what was included.", icon: FileSpreadsheet },
];

export default function HelpPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Operator guide"
        title="How BPI works"
        subtitle="A short, honest guide to what the system does, what it refuses to claim, and how to get trustworthy numbers out."
      />

      <div className="help-hero">
        <div>
          <h2>Proof before numbers.</h2>
          <p>
            Business Proof Intelligence is not accounting software. It is an evidence system: it keeps the
            original image, records what a machine thinks it saw, and then asks a human to confirm it. Every
            figure in every export can be traced back to a specific Proof ID.
          </p>
          <div className="quick-links">
            <Link to="/imports" className="btn btn-primary btn-sm">Import evidence <ArrowRight size={14} /></Link>
            <Link to="/verification" className="btn btn-default btn-sm">Open workbench</Link>
          </div>
        </div>
        <div className="help-principles">
          <div><ShieldCheck size={17} /><span>Originals are immutable</span></div>
          <div><Lock size={17} /><span>Runs entirely offline</span></div>
          <div><Cpu size={17} /><span>CPU-only OCR</span></div>
          <div><Search size={17} /><span>Every row is traceable</span></div>
        </div>
      </div>

      <div className="workflow-grid">
        {WORKFLOW.map((step, index) => (
          <div key={step.title} className="workflow-step">
            <div className="workflow-index">{String(index + 1).padStart(2, "0")}</div>
            <step.icon size={18} />
            <h3>{step.title}</h3>
            <p>{step.text}</p>
          </div>
        ))}
      </div>

      <div className="grid-2">
        <Card title="What the system will not do" subtitle="Deliberate limits that protect trust">
          <ul className="check-list cross">
            <li>It will not claim an invoice proves payment was received.</li>
            <li>It will not silently correct a misread amount, date, IMEI or name.</li>
            <li>It will not merge a payment into an invoice without human approval.</li>
            <li>It will not delete or overwrite an original evidence file.</li>
            <li>It will not send images to a cloud service unless you enable it and consent per image.</li>
            <li>It will not invent a customer, supplier or product that is not visible in the evidence.</li>
          </ul>
        </Card>

        <Card title="Keyboard shortcuts" subtitle="Built for high-volume review">
          <div className="shortcut-list">
            <div><kbd>A</kbd><span>Approve and verify the selected item</span></div>
            <div><kbd>R</kbd><span>Reject the selected item</span></div>
            <div><kbd>D</kbd><span>Mark as disputed</span></div>
            <div><kbd>→</kbd><span>Skip to the next queue item</span></div>
            <div><kbd>Enter</kbd><span>Run a global search from the top bar</span></div>
            <div><kbd>Esc</kbd><span>Close a dialog or drawer</span></div>
          </div>
          <div className="info-panel">
            <strong>Proof ID format</strong>
            <CodeBlock>PRF-000001</CodeBlock>
            <p className="muted small">Permanent, zero-padded, never reused. Search it anywhere to reach the original image.</p>
          </div>
        </Card>
      </div>

      <div className="grid-2">
        <Card title="Supported inputs & OCR" subtitle="English, Bengali and Simplified Chinese">
          <div className="spec-table">
            <div><span>Images</span><strong>JPG · JPEG · PNG · WEBP · BMP · TIFF · HEIC</strong></div>
            <div><span>Archives</span><strong>ZIP (validated before extraction)</strong></div>
            <div><span>English / Chinese</span><strong>PaddleOCR 3.7 · PP-OCRv5</strong></div>
            <div><span>Bengali</span><strong>Tesseract 5.4 · ben</strong></div>
            <div><span>Routing</span><strong>Automatic script detection, manually overridable</strong></div>
            <div><span>Output</span><strong>Verbatim text + per-block confidence</strong></div>
          </div>
          <p className="muted small">
            Handwriting, extreme blur, glare and unusual fonts reduce accuracy. Low-confidence text is kept
            verbatim and flagged rather than guessed.
          </p>
        </Card>

        <Card title="Performance expectations" subtitle="Honest numbers for the target laptop">
          <div className="spec-table">
            <div><span>Target</span><strong>Windows 11 · i5-1135G7 · 12 GB RAM · CPU only</strong></div>
            <div><span>Typical OCR</span><strong>3–5 seconds per image</strong></div>
            <div><span>10,000 images</span><strong>roughly 8–14 hours unattended</strong></div>
            <div><span>Resume</span><strong>Checkpoints after every image; pause is safe</strong></div>
            <div><span>Excel export</span><strong>Seconds for thousands of rows</strong></div>
          </div>
          <div className="detail-callout">
            <BookOpen size={17} />
            <div>
              <strong>Recommended routine</strong>
              <p>Import overnight, review the highest-priority queue first, reconcile after verification, then export and back up.</p>
            </div>
          </div>
        </Card>
      </div>

      <Card title="The 17-sheet workbook" subtitle="What each sheet is for">
        <div className="sheet-grid wide">
          {[
            ["Sales Register", "Every sale, with proof links and payment status"],
            ["Purchase Register", "Supplier invoices and purchase evidence"],
            ["Transaction Ledger", "bKash/Nagad/bank/cash movements with references"],
            ["Inventory Master", "Stock movements, quantities and locations"],
            ["IMEI Register", "Device identifiers as text, with checksum status"],
            ["Customer Database", "Party list with sales, payments and outstanding"],
            ["Supplier Database", "Party list with purchases, payments and outstanding"],
            ["Conversation Records", "Chat transcripts with evidence links"],
            ["Outstanding Balances", "What is still owed, by party"],
            ["Duplicate Records", "Exact and perceptual duplicate evidence"],
            ["Discrepancy Report", "Flags that need human attention"],
            ["Reconciliation Results", "Proposed, approved and rejected matches"],
            ["Verification Queue", "The human decision trail"],
            ["Evidence Index", "Every proof with hash, archive and status"],
            ["Processing Statistics", "OCR counts, timings and failures"],
            ["Export Manifest", "Exactly what the workbook contains"],
            ["Executive Dashboard", "Confirmed vs provisional totals at a glance"],
          ].map(([sheet, purpose]) => (
            <div key={sheet} className="sheet-purpose">
              <strong>{sheet}</strong>
              <span>{purpose}</span>
            </div>
          ))}
        </div>
      </Card>

      <div className="help-footer">
        <Badge status="verified">Local-first</Badge>
        <span>No telemetry. No automatic uploads. No invented values.</span>
        <Link to="/settings" className="text-link">Review settings →</Link>
      </div>
    </div>
  );
}
