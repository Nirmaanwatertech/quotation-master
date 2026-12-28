import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, useAuth } from "./auth";
import { can } from "./api";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Recover from "./pages/Recover";
import Dashboard from "./pages/Dashboard";
import Quotations from "./pages/Quotations";
import NewQuotation from "./pages/NewQuotation";
import QuotationDetail from "./pages/QuotationDetail";
import Customers from "./pages/Customers";
import Employees from "./pages/Employees";
import Account from "./pages/Account";
import "./styles.css";
import NirmaanTextInputBehavior from './shared/NirmaanTextInputBehavior';

const client = new QueryClient({
  defaultOptions: { queries: { retry: (count, error) => count < 1 && !(error as { status?: number }).status, refetchOnWindowFocus: false } },
});

function Gate() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="auth-page">
        <span className="spinner" aria-label="Loading" />
      </div>
    );
  }
  if (!user) {
    return (
      <Routes>
        <Route path="/recover" element={<Recover />} />
        <Route path="*" element={<Login />} />
      </Routes>
    );
  }
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="quotations" element={<Quotations />} />
        {can(user, "quotation.create") && <Route path="quotations/new" element={<NewQuotation />} />}
        <Route path="quotations/:id" element={<QuotationDetail />} />
        <Route path="customers" element={<Customers />} />
        {can(user, "admin.employees") && <Route path="employees" element={<Employees />} />}
        <Route path="account" element={<Account />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <NirmaanTextInputBehavior />
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AuthProvider>
          <Gate />
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
