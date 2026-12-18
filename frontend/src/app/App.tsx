import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, useAuth } from "../hooks/useAuth";
import { ToastProvider } from "../hooks/useToast";
import { AppLayout } from "../components/layout/AppLayout";
import { LoginPage } from "../features/auth/LoginPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { TransactionsPage } from "../features/transactions/TransactionsPage";
import { TransactionDetailPage } from "../features/transactions/TransactionDetailPage";
import { FinancialLedgerPage } from "../features/ledger/FinancialLedgerPage";
import { CashOperationsPage } from "../features/operations/CashOperationsPage";
import { SuppliersPage } from "../features/operations/SuppliersPage";
import { QRStudioPage } from "../features/qr-studio/QRStudioPage";
import { AnalyticsPage } from "../features/analytics/AnalyticsPage";
import { ReconciliationPage } from "../features/reconciliation/ReconciliationPage";
import { NotificationsPage } from "../features/notifications/NotificationsPage";
import { ReportsPage } from "../features/reports/ReportsPage";
import { StoreProfilePage } from "../features/settings/StoreProfilePage";
import { IntegrationsPage } from "../features/settings/IntegrationsPage";
import { SecurityAuditPage } from "../features/security/SecurityAuditPage";
import { Skeleton } from "../components/ui/Primitives";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
    },
  },
});

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="p-8 space-y-4">
        <Skeleton className="h-12 w-64" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route
                element={
                  <ProtectedRoute>
                    <AppLayout />
                  </ProtectedRoute>
                }
              >
                <Route path="/" element={<DashboardPage />} />
                <Route path="/transactions" element={<TransactionsPage />} />
                <Route path="/transactions/:id" element={<TransactionDetailPage />} />
                <Route path="/ledger" element={<FinancialLedgerPage />} />
                <Route path="/operations/cash" element={<CashOperationsPage />} />
                <Route path="/suppliers" element={<SuppliersPage />} />
                <Route path="/qr-studio" element={<QRStudioPage />} />
                <Route path="/analytics" element={<AnalyticsPage />} />
                <Route path="/reconciliation" element={<ReconciliationPage />} />
                <Route path="/notifications" element={<NotificationsPage />} />
                <Route path="/reports" element={<ReportsPage />} />
                <Route path="/settings/store" element={<StoreProfilePage />} />
                <Route path="/settings/integrations" element={<IntegrationsPage />} />
                <Route path="/settings/security" element={<SecurityAuditPage />} />
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
