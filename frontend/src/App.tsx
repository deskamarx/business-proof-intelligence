import React from "react";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { Button, EmptyState } from "./components/ui";
import DashboardPage from "./pages/DashboardPage";
import EvidencePage from "./pages/EvidencePage";
import EvidenceDetailPage from "./pages/EvidenceDetailPage";
import VerificationPage from "./pages/VerificationPage";
import ImportPage from "./pages/ImportPage";
import ProcessingPage from "./pages/ProcessingPage";
import RecordsPage from "./pages/RecordsPage";
import ReconciliationPage from "./pages/ReconciliationPage";
import DiscrepanciesPage from "./pages/DiscrepanciesPage";
import ExportsPage from "./pages/ExportsPage";
import SearchPage from "./pages/SearchPage";
import SettingsPage from "./pages/SettingsPage";
import BackupsPage from "./pages/BackupsPage";
import HelpPage from "./pages/HelpPage";

function NotFound() {
  return (
    <div className="not-found">
      <EmptyState
        title="Page not found"
        message="That route does not exist. Return to the command centre."
        action={<Link to="/"><Button variant="primary">Back to dashboard</Button></Link>}
      />
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, "") || "/"}>
      <Layout>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/evidence" element={<EvidencePage />} />
          <Route path="/evidence/:id" element={<EvidenceDetailPage />} />
          <Route path="/verification" element={<VerificationPage />} />
          <Route path="/imports" element={<ImportPage />} />
          <Route path="/processing" element={<ProcessingPage />} />
          <Route path="/sales" element={<RecordsPage type="sales" />} />
          <Route path="/purchases" element={<RecordsPage type="purchases" />} />
          <Route path="/transactions" element={<RecordsPage type="transactions" />} />
          <Route path="/inventory" element={<RecordsPage type="inventory" />} />
          <Route path="/imei" element={<RecordsPage type="imei" />} />
          <Route path="/customers" element={<RecordsPage type="customers" />} />
          <Route path="/suppliers" element={<RecordsPage type="suppliers" />} />
          <Route path="/products" element={<RecordsPage type="products" />} />
          <Route path="/conversations" element={<RecordsPage type="conversations" />} />
          <Route path="/reconciliation" element={<ReconciliationPage />} />
          <Route path="/discrepancies" element={<DiscrepanciesPage />} />
          <Route path="/exports" element={<ExportsPage />} />
          <Route path="/backups" element={<BackupsPage />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/help" element={<HelpPage />} />
          <Route path="/dashboard" element={<Navigate to="/" replace />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
