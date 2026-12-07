import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowUpRight,
  Bell,
  CheckCircle2,
  Clock,
  FileCheck2,
  QrCode,
  RotateCcw,
} from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import type {
  AnalyticsOverview,
  PaginatedTransactions,
  ReconciliationBatch,
} from "../../types/api";
import { formatINR, formatISTDateTime } from "../../utils/format";
import {
  Button,
  Card,
  EmptyState,
  Select,
  Skeleton,
  StatusBadge,
} from "../../components/ui/Primitives";

export function DashboardPage() {
  const { store, includeDemo } = useAuth();
  const [preset, setPreset] = useState("30d");

  const { data: analytics, isLoading: analyticsLoading } = useQuery({
    queryKey: ["analytics-overview", preset, includeDemo],
    queryFn: () =>
      apiRequest<AnalyticsOverview>(
        `/analytics/overview?preset=${preset}&include_demo=${includeDemo}`
      ),
    enabled: Boolean(store),
  });

  const { data: recentTxns, isLoading: txnsLoading } = useQuery({
    queryKey: ["recent-txns", includeDemo],
    queryFn: () =>
      apiRequest<PaginatedTransactions>(
        `/transactions?page=1&page_size=6&include_demo=${includeDemo}`
      ),
    enabled: Boolean(store),
  });

  const { data: batches } = useQuery({
    queryKey: ["recon-batches-summary"],
    queryFn: () => apiRequest<ReconciliationBatch[]>("/reconciliation/batches"),
    enabled: Boolean(store),
  });

  const { data: gatewayStatus } = useQuery({
    queryKey: ["gateway-status"],
    queryFn: () =>
      apiRequest<{
        sms: { configured: boolean; provider: string };
        whatsapp: { configured: boolean; provider: string };
      }>("/notifications/gateway-status"),
    enabled: Boolean(store),
  });

  if (!store) {
    return (
      <EmptyState
        title="Complete Store Setup"
        description="Configure your grocery store profile and receiving UPI/bank account before generating QR codes or tracking transactions."
        action={
          <Link to="/settings/store">
            <Button>Configure Store Profile</Button>
          </Link>
        }
      />
    );
  }

  const kpis = analytics?.kpis;
  const chartData =
    analytics?.daily_series.map((d) => ({
      label: d.label,
      revenue: Number(d.revenue),
    })) || [];

  return (
    <div className="space-y-6">
      {/* Header & Date Selector */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Financial Overview
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Only verified confirmed & settled payments count toward revenue.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Select
            aria-label="Date range"
            value={preset}
            onChange={(e) => setPreset(e.target.value)}
            className="w-40"
          >
            <option value="today">Today (IST)</option>
            <option value="yesterday">Yesterday</option>
            <option value="7d">Last 7 days</option>
            <option value="30d">Last 30 days</option>
            <option value="90d">Last 90 days</option>
          </Select>
          <Link to="/qr-studio">
            <Button size="md">
              <QrCode className="h-4 w-4" />
              <span>QR Studio</span>
            </Button>
          </Link>
        </div>
      </div>

      {/* KPI Cards */}
      {analyticsLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>Today Confirmed</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-500" />
            </div>
            <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-slate-900 dark:text-white">
              {formatINR(kpis?.today_confirmed_revenue || "0")}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              Yesterday: {formatINR(kpis?.yesterday_confirmed_revenue || "0")}
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>This Month Confirmed</span>
              <ArrowUpRight className="h-4 w-4 text-sky-500" />
            </div>
            <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-slate-900 dark:text-white">
              {formatINR(kpis?.this_month_revenue || "0")}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              {kpis?.total_confirmed_transactions || 0} confirmed txns in range
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>Pending Verification</span>
              <Clock className="h-4 w-4 text-amber-500" />
            </div>
            <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-amber-600 dark:text-amber-400">
              {formatINR(kpis?.pending_verification_amount || "0")}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              Excluded from confirmed revenue
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>Reversed / Refunded</span>
              <RotateCcw className="h-4 w-4 text-rose-500" />
            </div>
            <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-rose-600 dark:text-rose-400">
              {formatINR(
                Number(kpis?.reversed_amount || 0) + Number(kpis?.refunded_amount || 0)
              )}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              Avg ticket: {formatINR(kpis?.average_transaction_value || "0")}
            </div>
          </Card>
        </div>
      )}

      {/* Chart + Operational Status */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Confirmed Daily Revenue
              </h3>
              <p className="text-xs text-slate-500">
                Aggregated in Asia/Kolkata (IST)
              </p>
            </div>
            <Link
              to="/analytics"
              className="text-xs font-medium text-sky-600 hover:underline dark:text-sky-400"
            >
              Full Analytics →
            </Link>
          </div>
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#0ea5e9" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#0ea5e9" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} stroke="#64748b" />
                <YAxis tick={{ fontSize: 11 }} stroke="#64748b" />
                <Tooltip
                  formatter={(v: number) => [formatINR(v), "Confirmed Revenue"]}
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#1e293b",
                    borderRadius: "8px",
                    color: "#f8fafc",
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="revenue"
                  stroke="#0ea5e9"
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#revGrad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <FileCheck2 className="h-4 w-4 text-sky-500" />
              <span>Reconciliation Status</span>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {batches && batches.length > 0
                ? `Latest batch: ${batches[0].filename} (${batches[0].matched_count}/${batches[0].total_rows} matched)`
                : "No bank statement CSV imported yet."}
            </p>
            <Link to="/reconciliation" className="mt-3 inline-block">
              <Button variant="outline" size="sm">
                Import Statement CSV
              </Button>
            </Link>
          </Card>

          <Card className="p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <Bell className="h-4 w-4 text-sky-500" />
              <span>Notification Channels</span>
            </div>
            <div className="mt-3 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">DLT SMS Gateway</span>
                <StatusBadge
                  status={gatewayStatus?.sms.configured ? "active" : "unconfigured"}
                />
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">WhatsApp Cloud API</span>
                <StatusBadge
                  status={gatewayStatus?.whatsapp.configured ? "active" : "unconfigured"}
                />
              </div>
            </div>
            <Link to="/notifications" className="mt-3 inline-block">
              <Button variant="outline" size="sm">
                Manage Recipients
              </Button>
            </Link>
          </Card>
        </div>
      </div>

      {/* Recent Transactions */}
      <Card className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            Recent Transactions
          </h3>
          <Link
            to="/transactions"
            className="text-xs font-medium text-sky-600 hover:underline dark:text-sky-400"
          >
            View All →
          </Link>
        </div>
        {txnsLoading ? (
          <div className="p-5 space-y-3">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : !recentTxns || recentTxns.items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No transactions yet"
              description="Import a bank statement CSV or seed demonstration transactions from the Transactions page."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 dark:bg-slate-900/90 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-3">Reference</th>
                  <th className="px-5 py-3">Amount</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3">Evidence</th>
                  <th className="px-5 py-3">Time (IST)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {recentTxns.items.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                    <td className="px-5 py-3 font-mono text-xs">
                      <Link
                        to={`/transactions/${t.id}`}
                        className="font-medium text-sky-600 hover:underline dark:text-sky-400"
                      >
                        {t.internal_reference}
                      </Link>
                      {t.is_demo && (
                        <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-600 dark:text-amber-300">
                          DEMO
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3 font-mono font-semibold tabular-nums">
                      {formatINR(t.amount)}
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge status={t.status} />
                    </td>
                    <td className="px-5 py-3 text-xs text-slate-500">
                      {t.evidence_source.replace(/_/g, " ")}
                    </td>
                    <td className="px-5 py-3 text-xs text-slate-500">
                      {formatISTDateTime(t.transaction_timestamp)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
