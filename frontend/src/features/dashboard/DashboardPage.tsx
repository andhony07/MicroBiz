import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertCircle,
  ArrowDownLeft,
  ArrowUpRight,
  Banknote,
  BookOpen,
  CheckCircle2,
  Clock,
  FileCheck2,
  Lightbulb,
  QrCode,
  TrendingUp,
  Wallet,
} from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import type {
  MicroBizDashboard,
  PaginatedTransactions,
} from "../../types/api";
import { formatINR, formatISTDateTime } from "../../utils/format";
import {
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Skeleton,
  StatusBadge,
} from "../../components/ui/Primitives";

function formatCategoryName(cat: string): string {
  return cat.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function DashboardPage() {
  const { store, includeDemo } = useAuth();
  const [preset, setPreset] = useState("30d");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [trendGranularity, setTrendGranularity] = useState<"daily" | "weekly" | "monthly">("daily");

  const dashboardQuery = (() => {
    const p = new URLSearchParams({ preset });
    if (preset === "custom" && customFrom && customTo) {
      p.set("date_from", customFrom);
      p.set("date_to", customTo);
    }
    return p.toString();
  })();

  const {
    data: dashboard,
    isLoading: dashLoading,
    error: dashError,
  } = useQuery({
    queryKey: ["microbiz-dashboard", dashboardQuery],
    queryFn: () => apiRequest<MicroBizDashboard>(`/analytics/microbiz-dashboard?${dashboardQuery}`),
    enabled: Boolean(store) && (preset !== "custom" || Boolean(customFrom && customTo)),
  });

  const { data: recentTxns, isLoading: txnsLoading } = useQuery({
    queryKey: ["recent-txns", includeDemo],
    queryFn: () =>
      apiRequest<PaginatedTransactions>(
        `/transactions?page=1&page_size=5&include_demo=${includeDemo}`
      ),
    enabled: Boolean(store),
  });

  if (!store) {
    return (
      <EmptyState
        title="Complete Store Setup"
        description="Configure your store profile and receiving UPI/bank account before generating QR codes or tracking finances."
        action={
          <Link to="/settings/store">
            <Button>Configure Store Profile</Button>
          </Link>
        }
      />
    );
  }

  const kpis = dashboard?.kpis;
  const rawSeries =
    trendGranularity === "weekly"
      ? dashboard?.weekly_series || []
      : trendGranularity === "monthly"
        ? dashboard?.monthly_series || []
        : dashboard?.daily_series || [];

  const chartData = rawSeries.map((pt) => ({
    label: pt.label,
    income: Number(pt.income),
    expenses: Number(pt.expenses),
  }));

  const netCash = Number(kpis?.net_cash_movement || 0);

  return (
    <div className="space-y-6">
      {/* Header & Date Selector */}
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            MicroBiz Financial Overview
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Unified cash, digital &amp; verified UPI cashflow in Asia/Kolkata (IST).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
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
            <option value="custom">Custom range</option>
          </Select>

          {preset === "custom" && (
            <div className="flex items-center gap-2">
              <Input
                type="date"
                aria-label="Custom start date"
                value={customFrom}
                onChange={(e) => setCustomFrom(e.target.value)}
                className="w-36"
              />
              <Input
                type="date"
                aria-label="Custom end date"
                value={customTo}
                onChange={(e) => setCustomTo(e.target.value)}
                className="w-36"
              />
            </div>
          )}

          <Link to="/ledger">
            <Button variant="outline" size="md">
              <BookOpen className="h-4 w-4" />
              <span>Financial Ledger</span>
            </Button>
          </Link>
          <Link to="/qr-studio">
            <Button size="md">
              <QrCode className="h-4 w-4" />
              <span>QR Studio</span>
            </Button>
          </Link>
        </div>
      </div>

      {dashError && (
        <Card className="border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-600 dark:text-rose-400">
          Failed to load financial intelligence: {(dashError as Error).message}
        </Card>
      )}

      {/* Section A: Financial Summary Cards */}
      {dashLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>Recorded Income</span>
              <ArrowDownLeft className="h-4 w-4 text-emerald-500" />
            </div>
            <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-emerald-600 dark:text-emerald-400">
              {formatINR(kpis?.total_recorded_income || "0")}
            </div>
            <div className="mt-1 flex flex-wrap items-center justify-between gap-1 text-xs text-slate-500">
              <span>
                Cash {formatINR(kpis?.cash_income || "0")} · Digital{" "}
                {formatINR(kpis?.digital_income || "0")}
              </span>
              {kpis?.income_change_pct !== null && kpis?.income_change_pct !== undefined && (
                <span
                  className={
                    Number(kpis.income_change_pct) >= 0 ? "text-emerald-600" : "text-rose-600"
                  }
                >
                  {Number(kpis.income_change_pct) >= 0 ? "+" : ""}
                  {kpis.income_change_pct}%
                </span>
              )}
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>Recorded Expenses</span>
              <ArrowUpRight className="h-4 w-4 text-rose-500" />
            </div>
            <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-rose-600 dark:text-rose-400">
              {formatINR(kpis?.total_recorded_expenses || "0")}
            </div>
            <div className="mt-1 flex flex-wrap items-center justify-between gap-1 text-xs text-slate-500">
              <span>
                Cash {formatINR(kpis?.cash_expenses || "0")} · Digital{" "}
                {formatINR(kpis?.digital_expenses || "0")}
              </span>
              {kpis?.expense_change_pct !== null && kpis?.expense_change_pct !== undefined && (
                <span
                  className={
                    Number(kpis.expense_change_pct) <= 0 ? "text-emerald-600" : "text-amber-600"
                  }
                >
                  {Number(kpis.expense_change_pct) >= 0 ? "+" : ""}
                  {kpis.expense_change_pct}%
                </span>
              )}
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>Net Cash Movement</span>
              <Wallet className="h-4 w-4 text-sky-500" />
            </div>
            <div
              className={`mt-2 font-mono text-2xl font-bold tabular-nums ${
                netCash >= 0
                  ? "text-slate-900 dark:text-white"
                  : "text-rose-600 dark:text-rose-400"
              }`}
            >
              {formatINR(kpis?.net_cash_movement || "0")}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              Recorded income minus expenses
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>Awaiting Review</span>
              <Clock className="h-4 w-4 text-amber-500" />
            </div>
            <div className="mt-2 font-mono text-2xl font-bold tabular-nums text-amber-600 dark:text-amber-400">
              {kpis?.awaiting_review_count ?? 0}
            </div>
            <div className="mt-1 text-xs text-slate-500">
              <Link to="/reconciliation" className="text-sky-600 hover:underline dark:text-sky-400">
                Review imported statements →
              </Link>
            </div>
          </Card>
        </div>
      )}

      {/* Stage 4: Cash Closing & Outstanding Supplier Dues */}
      {!dashLoading && dashboard && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card className="p-5">
            <div className="flex items-center justify-between">
              <div className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
                Latest Daily Cash Closing
              </div>
              <Link
                to="/operations/cash"
                className="text-xs font-medium text-sky-600 hover:underline dark:text-sky-400"
              >
                Cash Closing →
              </Link>
            </div>
            {dashboard.cash_closing ? (
              <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
                <div>
                  <div className="text-slate-500">Expected Cash</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-slate-900 dark:text-white">
                    {formatINR(dashboard.cash_closing.expected_closing_cash || "0")}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500">Actual Counted</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-slate-900 dark:text-white">
                    {formatINR(dashboard.cash_closing.actual_counted_cash || "0")}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500">
                    Variance ({dashboard.cash_closing.latest_business_date})
                  </div>
                  <div
                    className={`mt-0.5 font-mono text-sm font-bold ${
                      Number(dashboard.cash_closing.cash_variance || 0) === 0
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-amber-600 dark:text-amber-400"
                    }`}
                  >
                    {Number(dashboard.cash_closing.cash_variance || 0) > 0 ? "+" : ""}
                    {formatINR(dashboard.cash_closing.cash_variance || "0")}
                  </div>
                </div>
              </div>
            ) : (
              <p className="mt-2 text-xs text-slate-500">
                No daily cash closing recorded yet.{" "}
                <Link to="/operations/cash" className="text-sky-600 hover:underline">
                  Close today&apos;s cash drawer
                </Link>
                .
              </p>
            )}
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <div className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
                Outstanding Supplier Dues (Liabilities)
              </div>
              <Link
                to="/suppliers"
                className="text-xs font-medium text-sky-600 hover:underline dark:text-sky-400"
              >
                Manage Suppliers →
              </Link>
            </div>
            <div className="mt-2 flex items-baseline justify-between">
              <div className="font-mono text-2xl font-bold tabular-nums text-amber-600 dark:text-amber-400">
                {formatINR(dashboard.supplier_dues?.total_outstanding_dues || "0")}
              </div>
              <div className="text-xs text-slate-500">
                {dashboard.supplier_dues?.unpaid_bills_count ?? 0} open{" "}
                {(dashboard.supplier_dues?.unpaid_bills_count ?? 0) === 1 ? "bill" : "bills"} ·{" "}
                {dashboard.supplier_dues?.suppliers_with_dues_count ?? 0} suppliers
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Section B: Financial Trends (Income vs Expense) + Section D: Reconciliation Overview */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-2">
          <div className="mb-4 flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Income vs Expenses Trend
              </h3>
              <p className="text-xs text-slate-500">
                Previous period: Income {formatINR(kpis?.previous_income || "0")} · Expenses{" "}
                {formatINR(kpis?.previous_expenses || "0")}
              </p>
            </div>
            <div className="inline-flex rounded-lg border border-slate-200 p-0.5 dark:border-slate-800">
              {(["daily", "weekly", "monthly"] as const).map((g) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => setTrendGranularity(g)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium capitalize transition ${
                    trendGranularity === g
                      ? "bg-sky-600 text-white"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white"
                  }`}
                >
                  {g}
                </button>
              ))}
            </div>
          </div>

          {chartData.length === 0 ? (
            <EmptyState
              title="No activity in selected period"
              description="Record cash sales or expenses in the Financial Ledger, or import a bank statement."
            />
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.2} />
                  <XAxis dataKey="label" tick={{ fontSize: 11 }} stroke="#64748b" />
                  <YAxis tick={{ fontSize: 11 }} stroke="#64748b" />
                  <Tooltip
                    formatter={(value: number, name: string) => [formatINR(value), name]}
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#1e293b",
                      borderRadius: "8px",
                      color: "#f8fafc",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Bar dataKey="income" name="Income" fill="#10b981" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="expenses" name="Expenses" fill="#f43f5e" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        {/* Section D: Reconciliation Overview */}
        <Card className="flex flex-col justify-between p-5">
          <div>
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <FileCheck2 className="h-4 w-4 text-sky-500" />
              <span>Reconciliation Overview</span>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Bank statement import and review status across all batches.
            </p>

            <div className="mt-4 space-y-2.5 text-sm">
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">Matched</span>
                <span className="font-mono font-semibold text-emerald-600 dark:text-emerald-400">
                  {dashboard?.reconciliation.matched ?? 0}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">Unmatched</span>
                <span className="font-mono font-semibold text-amber-600 dark:text-amber-400">
                  {dashboard?.reconciliation.unmatched ?? 0}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">Awaiting Review</span>
                <span className="font-mono font-semibold text-amber-600 dark:text-amber-400">
                  {dashboard?.reconciliation.awaiting_review ?? 0}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">Classified into Ledger</span>
                <span className="font-mono font-semibold text-sky-600 dark:text-sky-400">
                  {dashboard?.reconciliation.classified_into_ledger ?? 0}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-400">Excluded</span>
                <span className="font-mono font-semibold text-slate-500">
                  {dashboard?.reconciliation.excluded ?? 0}
                </span>
              </div>
            </div>
          </div>

          <Link to="/reconciliation" className="mt-4 inline-block">
            <Button variant="outline" size="sm" className="w-full">
              Open Statement Reconciliation
            </Button>
          </Link>
        </Card>
      </div>

      {/* Section C: Expense Analysis + Section E: Business Insights */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Banknote className="h-4 w-4 text-rose-500" />
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Expense &amp; Payment Method Analysis
              </h3>
            </div>
            <Link
              to="/ledger"
              className="text-xs font-medium text-sky-600 hover:underline dark:text-sky-400"
            >
              Manage Ledger →
            </Link>
          </div>

          {/* Payment Method Breakdown */}
          <div className="grid grid-cols-2 gap-3 rounded-lg bg-slate-50 p-3 text-xs dark:bg-slate-900/60">
            <div>
              <div className="text-slate-500 dark:text-slate-400">Cash Activity</div>
              <div className="mt-1 font-medium text-emerald-600 dark:text-emerald-400">
                In: {formatINR(dashboard?.payment_method_breakdown.cash_income || "0")}
              </div>
              <div className="font-medium text-rose-600 dark:text-rose-400">
                Out: {formatINR(dashboard?.payment_method_breakdown.cash_expenses || "0")}
              </div>
            </div>
            <div>
              <div className="text-slate-500 dark:text-slate-400">Digital Activity</div>
              <div className="mt-1 font-medium text-emerald-600 dark:text-emerald-400">
                In: {formatINR(dashboard?.payment_method_breakdown.digital_income || "0")}
              </div>
              <div className="font-medium text-rose-600 dark:text-rose-400">
                Out: {formatINR(dashboard?.payment_method_breakdown.digital_expenses || "0")}
              </div>
            </div>
          </div>

          {/* Highest Expense Categories */}
          {dashboard && dashboard.expense_by_category.length > 0 ? (
            <div className="space-y-3">
              <div className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
                Highest Expense Categories
              </div>
              {dashboard.expense_by_category.slice(0, 5).map((cat) => (
                <div key={cat.category} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-800 dark:text-slate-200">
                      {formatCategoryName(cat.category)} ({cat.count})
                    </span>
                    <span className="font-mono font-semibold text-slate-900 dark:text-white">
                      {formatINR(cat.amount)} · {cat.share_pct}%
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                    <div
                      className="h-full rounded-full bg-rose-500"
                      style={{ width: `${Math.min(100, Number(cat.share_pct))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No expenses recorded yet"
              description="Add shop expenses or classify bank statement debits to see category breakdowns."
            />
          )}
        </Card>

        {/* Section E: Business Insights */}
        <Card className="p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Lightbulb className="h-4 w-4 text-amber-500" />
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Business Insights
            </h3>
          </div>

          {dashboard && dashboard.insights.length > 0 ? (
            <div className="space-y-3">
              {dashboard.insights.map((ins) => {
                const badgeStyle =
                  ins.severity === "positive"
                    ? "border-emerald-500/30 bg-emerald-500/5"
                    : ins.severity === "warning"
                      ? "border-amber-500/30 bg-amber-500/5"
                      : "border-sky-500/30 bg-sky-500/5";
                const Icon =
                  ins.severity === "positive"
                    ? CheckCircle2
                    : ins.severity === "warning"
                      ? AlertCircle
                      : TrendingUp;
                return (
                  <div key={ins.id} className={`rounded-lg border p-3.5 ${badgeStyle}`}>
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-start gap-2.5">
                        <Icon className="mt-0.5 h-4 w-4 shrink-0 text-slate-700 dark:text-slate-200" />
                        <div>
                          <div className="text-sm font-semibold text-slate-900 dark:text-white">
                            {ins.title}
                          </div>
                          <p className="mt-0.5 text-xs text-slate-600 dark:text-slate-300">
                            {ins.message}
                          </p>
                        </div>
                      </div>
                      {ins.metric_value && (
                        <div className="shrink-0 text-right">
                          <div className="font-mono text-sm font-bold text-slate-900 dark:text-white">
                            {ins.metric_value}
                          </div>
                          {ins.metric_label && (
                            <div className="text-[10px] text-slate-500">{ins.metric_label}</div>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyState
              title="Insufficient data for insights"
              description="Record more income, expenses, or bank statement reviews to unlock data-backed business insights."
            />
          )}
        </Card>
      </div>

      {/* Recent UPI Transactions (Preserved) */}
      <Card className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            Recent UPI Transactions
          </h3>
          <Link
            to="/transactions"
            className="text-xs font-medium text-sky-600 hover:underline dark:text-sky-400"
          >
            View All →
          </Link>
        </div>
        {txnsLoading ? (
          <div className="space-y-3 p-5">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : !recentTxns || recentTxns.items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No UPI transactions yet"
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
