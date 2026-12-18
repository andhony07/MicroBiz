import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import type { AnalyticsOverview } from "../../types/api";
import { formatINR } from "../../utils/format";
import { Card, Select, Skeleton } from "../../components/ui/Primitives";

const STATUS_COLORS: Record<string, string> = {
  confirmed: "#10b981",
  settled: "#0ea5e9",
  pending: "#f59e0b",
  detected: "#eab308",
  failed: "#ef4444",
  reversed: "#f43f5e",
  refunded: "#ec4899",
};

export function AnalyticsPage() {
  const { store, includeDemo } = useAuth();
  const [preset, setPreset] = useState("30d");

  const { data, isLoading } = useQuery({
    queryKey: ["analytics-full", preset, includeDemo],
    queryFn: () =>
      apiRequest<AnalyticsOverview>(
        `/analytics/overview?preset=${preset}&include_demo=${includeDemo}`
      ),
    enabled: Boolean(store),
  });

  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-24" />
        <Skeleton className="h-80" />
      </div>
    );
  }

  const daily = data.daily_series.map((d) => ({
    label: d.label,
    revenue: Number(d.revenue),
    count: d.transaction_count,
    avg: Number(d.average_value),
  }));
  const weekly = data.weekly_series.map((d) => ({
    label: d.label,
    revenue: Number(d.revenue),
  }));
  const monthly = data.monthly_series.map((d) => ({
    label: d.label,
    revenue: Number(d.revenue),
  }));
  const hourly = data.hourly_distribution.map((h) => ({
    label: h.label,
    revenue: Number(h.revenue),
    count: h.count,
  }));
  const dow = data.day_of_week_activity.map((d) => ({
    label: d.label,
    revenue: Number(d.revenue),
  }));
  const statusPie = data.status_distribution.map((s) => ({
    name: s.status,
    value: s.count,
    amount: Number(s.amount),
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Business Intelligence & Analytics
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Period comparison: {formatINR(data.current_period_revenue)} vs{" "}
            {formatINR(data.previous_period_revenue)} ({data.period_growth_pct}% growth)
          </p>
        </div>
        <Select
          aria-label="Analytics range"
          value={preset}
          onChange={(e) => setPreset(e.target.value)}
          className="w-40"
        >
          <option value="7d">Last 7 days</option>
          <option value="30d">Last 30 days</option>
          <option value="90d">Last 90 days</option>
        </Select>
      </div>

      {/* KPI summary grid */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">This Week</div>
          <div className="mt-1 font-mono text-base font-bold">{formatINR(data.kpis.this_week_revenue)}</div>
        </Card>
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">This Month</div>
          <div className="mt-1 font-mono text-base font-bold">{formatINR(data.kpis.this_month_revenue)}</div>
        </Card>
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">Avg Ticket</div>
          <div className="mt-1 font-mono text-base font-bold">{formatINR(data.kpis.average_transaction_value)}</div>
        </Card>
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">Confirmed Count</div>
          <div className="mt-1 font-mono text-base font-bold">{data.kpis.total_confirmed_transactions}</div>
        </Card>
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">Reconciliation Rate</div>
          <div className="mt-1 font-mono text-base font-bold text-emerald-500">
            {data.kpis.reconciliation_rate_pct || "0.00"}%
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">Unmatched Credits</div>
          <div className="mt-1 font-mono text-base font-bold text-amber-500">
            {formatINR(data.kpis.unmatched_credits_amount || "0")}
          </div>
          <div className="text-[10px] text-slate-400">
            {data.kpis.unmatched_credits_count || 0} row(s)
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">Pending (Excluded)</div>
          <div className="mt-1 font-mono text-base font-bold text-amber-500">
            {formatINR(data.kpis.pending_verification_amount)}
          </div>
        </Card>
        <Card className="p-4">
          <div className="text-[11px] text-slate-500">Reversed / Refunded</div>
          <div className="mt-1 font-mono text-base font-bold text-rose-500">
            {formatINR(Number(data.kpis.reversed_amount) + Number(data.kpis.refunded_amount))}
          </div>
          <div className="text-[10px] text-slate-400">
            {(data.kpis.reversed_count || 0) + (data.kpis.refunded_count || 0)} txn(s)
          </div>
        </Card>
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">1. Daily Revenue Line</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={daily}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatINR(v)} />
                <Line type="monotone" dataKey="revenue" stroke="#0ea5e9" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">2. Weekly Revenue Bar</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={weekly}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatINR(v)} />
                <Bar dataKey="revenue" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">3. Transaction Volume</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={daily}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Area type="monotone" dataKey="count" stroke="#8b5cf6" fill="#8b5cf6" fillOpacity={0.2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">4. Hourly Payment Distribution (IST)</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={hourly}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatINR(v)} />
                <Bar dataKey="revenue" fill="#0ea5e9" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">5. Day-of-Week Activity</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={dow}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatINR(v)} />
                <Bar dataKey="revenue" fill="#0284c7" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">6. Payment Status Distribution</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={statusPie} dataKey="value" nameKey="name" outerRadius={85} label>
                  {statusPie.map((entry) => (
                    <Cell
                      key={entry.name}
                      fill={STATUS_COLORS[entry.name] || "#64748b"}
                    />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">7. Average Transaction Value Trend</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={daily}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatINR(v)} />
                <Line type="monotone" dataKey="avg" stroke="#f59e0b" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">8. Monthly Revenue Comparison</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={monthly}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: number) => formatINR(v)} />
                <Bar dataKey="revenue" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5 lg:col-span-2">
          <h3 className="mb-3 text-sm font-semibold">9. Confirmed Evidence / Payment Method Breakdown</h3>
          {!data.method_breakdown || data.method_breakdown.length === 0 ? (
            <p className="text-xs text-slate-500">No confirmed customer transactions in the selected period.</p>
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {data.method_breakdown.map((m) => (
                <div
                  key={m.method}
                  className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                >
                  <div className="capitalize text-slate-500">{m.method.replace(/_/g, " ")}</div>
                  <div className="mt-1 font-mono text-base font-bold">{formatINR(m.amount)}</div>
                  <div className="text-[11px] text-slate-400">{m.count} confirmed txn(s)</div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
