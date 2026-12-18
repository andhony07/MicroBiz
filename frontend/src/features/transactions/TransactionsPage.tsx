import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Download, Plus, Search, Sparkles } from "lucide-react";
import { apiDownloadBlob, apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type { PaginatedTransactions } from "../../types/api";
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

export function TransactionsPage() {
  const { store, includeDemo } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [paymentTypeFilter, setPaymentTypeFilter] = useState("");
  const [reconFilter, setReconFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sortBy, setSortBy] = useState("transaction_timestamp");
  const [page, setPage] = useState(1);

  const [showCreate, setShowCreate] = useState(false);
  const [newAmount, setNewAmount] = useState("");
  const [newUtr, setNewUtr] = useState("");
  const [newNotes, setNewNotes] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: [
      "transactions",
      search,
      statusFilter,
      paymentTypeFilter,
      reconFilter,
      dateFrom,
      dateTo,
      sortBy,
      page,
      includeDemo,
    ],
    queryFn: () => {
      const params = new URLSearchParams({
        page: String(page),
        page_size: "15",
        sort_by: sortBy,
        sort_dir: "desc",
        include_demo: String(includeDemo),
      });
      if (search) params.set("search", search);
      if (statusFilter) params.set("status", statusFilter);
      if (paymentTypeFilter) params.set("payment_type", paymentTypeFilter);
      if (reconFilter) params.set("reconciliation_status", reconFilter);
      if (dateFrom) params.set("date_from", `${dateFrom}T00:00:00+05:30`);
      if (dateTo) params.set("date_to", `${dateTo}T23:59:59+05:30`);
      return apiRequest<PaginatedTransactions>(`/transactions?${params.toString()}`);
    },
    enabled: Boolean(store),
  });

  const seedDemoMutation = useMutation({
    mutationFn: () => apiRequest<{ created: number }>("/transactions/demo/seed?count=25", { method: "POST" }),
    onSuccess: (res) => {
      notify(`Seeded ${res.created} labelled DEMO transactions.`);
      qc.invalidateQueries({ queryKey: ["transactions"] });
      qc.invalidateQueries({ queryKey: ["analytics-overview"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const createManualMutation = useMutation({
    mutationFn: () =>
      apiRequest("/transactions", {
        method: "POST",
        body: JSON.stringify({
          amount: Number(newAmount).toFixed(2),
          external_utr: newUtr || null,
          status: "pending",
          evidence_source: "manual_reconciliation",
          notes: newNotes || null,
        }),
      }),
    onSuccess: () => {
      notify("Pending transaction recorded.");
      setCreateError(null);
      setShowCreate(false);
      setNewAmount("");
      setNewUtr("");
      setNewNotes("");
      qc.invalidateQueries({ queryKey: ["transactions"] });
      qc.invalidateQueries({ queryKey: ["analytics-overview"] });
    },
    onError: (e: Error) => {
      setCreateError(e.message);
      notify(e.message, "error");
    },
  });

  const handleExportCSV = async () => {
    try {
      const blob = await apiDownloadBlob(`/transactions/export/csv?include_demo=${includeDemo}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "paytrack-transactions.csv";
      a.click();
      URL.revokeObjectURL(url);
      notify("Transactions CSV downloaded.");
    } catch {
      notify("Failed to export CSV", "error");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Transactions Ledger
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Immutable payment records with duplicate UTR and idempotency enforcement.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {store?.demo_mode_enabled && (
            <Button
              variant="outline"
              onClick={() => seedDemoMutation.mutate()}
              disabled={seedDemoMutation.isPending}
            >
              <Sparkles className="h-4 w-4 text-amber-500" />
              <span>Seed Demo Data</span>
            </Button>
          )}
          <Button variant="outline" onClick={handleExportCSV}>
            <Download className="h-4 w-4" />
            <span>Export CSV</span>
          </Button>
          <Button onClick={() => setShowCreate((v) => !v)}>
            <Plus className="h-4 w-4" />
            <span>Record Pending</span>
          </Button>
        </div>
      </div>

      {showCreate && (
        <Card className="p-5">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
            Record Manual Pending Transaction
          </h3>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Manual entries start in Pending status and never count as confirmed revenue until verified against bank statement or provider evidence.
          </p>
          {createError && (
            <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-400">
              {createError}
            </div>
          )}
          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
            <Input
              type="number"
              step="0.01"
              placeholder="Amount (INR)"
              value={newAmount}
              onChange={(e) => setNewAmount(e.target.value)}
            />
            <Input
              placeholder="External UTR (optional)"
              value={newUtr}
              onChange={(e) => setNewUtr(e.target.value)}
            />
            <Input
              placeholder="Notes"
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
            />
          </div>
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setShowCreate(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createManualMutation.mutate()}
              disabled={!newAmount || createManualMutation.isPending}
            >
              Save Pending Record
            </Button>
          </div>
        </Card>
      )}

      {/* Filters */}
      <Card className="p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
          <div className="relative md:col-span-2">
            <Search className="absolute left-3 top-3 h-4 w-4 text-slate-400" />
            <Input
              className="pl-9"
              placeholder="Search by reference, UTR, or exact amount..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <Select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Statuses</option>
            <option value="pending">Pending</option>
            <option value="detected">Detected</option>
            <option value="confirmed">Confirmed</option>
            <option value="settled">Settled</option>
            <option value="failed">Failed</option>
            <option value="reversed">Reversed</option>
            <option value="refunded">Refunded</option>
          </Select>
          <Select
            aria-label="Filter by payment type"
            value={paymentTypeFilter}
            onChange={(e) => {
              setPaymentTypeFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Types</option>
            <option value="customer_payment">Customer Payment</option>
            <option value="reversal">Reversal</option>
            <option value="refund">Refund</option>
            <option value="other_incoming">Other Incoming</option>
          </Select>
          <Select
            aria-label="Filter by reconciliation status"
            value={reconFilter}
            onChange={(e) => {
              setReconFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Reconciliation</option>
            <option value="unreconciled">Unreconciled</option>
            <option value="matched">Bank Matched</option>
            <option value="manual_reviewed">Manual Reviewed</option>
            <option value="disputed">Disputed</option>
          </Select>
          <Select
            aria-label="Sort transactions"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
          >
            <option value="transaction_timestamp">Sort by Date (Newest)</option>
            <option value="amount">Sort by Amount (Highest)</option>
          </Select>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3 text-xs">
          <div className="flex items-center gap-2">
            <label htmlFor="txn-date-from" className="text-slate-500 dark:text-slate-400">
              From (IST)
            </label>
            <Input
              id="txn-date-from"
              type="date"
              className="h-8 w-40 text-xs"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="txn-date-to" className="text-slate-500 dark:text-slate-400">
              To (IST)
            </label>
            <Input
              id="txn-date-to"
              type="date"
              className="h-8 w-40 text-xs"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setPage(1);
              }}
            />
          </div>
          {(dateFrom || dateTo || statusFilter || paymentTypeFilter || reconFilter || search) && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setSearch("");
                setStatusFilter("");
                setPaymentTypeFilter("");
                setReconFilter("");
                setDateFrom("");
                setDateTo("");
                setPage(1);
              }}
            >
              Clear Filters
            </Button>
          )}
        </div>
      </Card>

      {/* Table */}
      <Card className="overflow-hidden">
        {isLoading ? (
          <div className="p-6 space-y-3">
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
            <Skeleton className="h-10" />
          </div>
        ) : !data || data.items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No matching transactions"
              description="Adjust your filters or import a bank statement CSV."
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500 dark:bg-slate-900 dark:text-slate-400">
                  <tr>
                    <th className="px-5 py-3">Internal Ref</th>
                    <th className="px-5 py-3">UTR / External Ref</th>
                    <th className="px-5 py-3">Amount</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Reconciliation</th>
                    <th className="px-5 py-3">Evidence</th>
                    <th className="px-5 py-3">Timestamp (IST)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {data.items.map((t) => (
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
                      <td className="px-5 py-3 font-mono text-xs text-slate-600 dark:text-slate-300">
                        {t.external_utr || "—"}
                      </td>
                      <td className="px-5 py-3 font-mono font-semibold tabular-nums">
                        {formatINR(t.amount)}
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge status={t.status} />
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge status={t.reconciliation_status} />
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

            <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 text-xs text-slate-500 dark:border-slate-800">
              <span>
                Showing page {data.page} of {data.total_pages} ({data.total} total)
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page >= data.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
