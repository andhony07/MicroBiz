import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  ArrowDownLeft,
  ArrowUpRight,
  Banknote,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  Smartphone,
  Wallet,
} from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type {
  ExpenseCategoryItem,
  LedgerEntry,
  LedgerSummary,
  PaginatedLedgerEntries,
} from "../../types/api";
import { formatINR } from "../../utils/format";
import {
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  Skeleton,
  StatusBadge,
} from "../../components/ui/Primitives";

const INCOME_CATEGORIES = [
  { value: "cash_sales", label: "Cash Sales" },
  { value: "digital_sales", label: "Digital Sales" },
  { value: "other_income", label: "Other Income" },
];

const EXPENSE_CATEGORIES = [
  { value: "inventory_stock", label: "Inventory / Stock" },
  { value: "supplier_payment", label: "Supplier Payment" },
  { value: "rent", label: "Shop Rent" },
  { value: "utilities", label: "Electricity & Utilities" },
  { value: "staff_wages", label: "Staff Wages" },
  { value: "transport", label: "Transport & Delivery" },
  { value: "maintenance", label: "Repairs & Maintenance" },
  { value: "other_expense", label: "Other Expense" },
];

const ALL_CATEGORIES = [...INCOME_CATEGORIES, ...EXPENSE_CATEGORIES];

function formatCategoryLabel(category: string): string {
  const found = ALL_CATEGORIES.find((c) => c.value === category);
  if (found) return found.label;
  return category.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function todayISO(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

export function FinancialLedgerPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  // Filters & pagination
  const [search, setSearch] = useState("");
  const [entryTypeFilter, setEntryTypeFilter] = useState("");
  const [paymentMethodFilter, setPaymentMethodFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [includeReversed, setIncludeReversed] = useState(false);
  const [page, setPage] = useState(1);

  // Form state (create or edit)
  const [showForm, setShowForm] = useState(false);
  const [editingEntry, setEditingEntry] = useState<LedgerEntry | null>(null);
  const [entryType, setEntryType] = useState<"income" | "expense">("expense");
  const [paymentMethod, setPaymentMethod] = useState<"cash" | "digital">("cash");
  const [category, setCategory] = useState("inventory_stock");
  const [amount, setAmount] = useState("");
  const [entryDate, setEntryDate] = useState(todayISO);
  const [description, setDescription] = useState("");
  const [counterpartyName, setCounterpartyName] = useState("");
  const [externalReference, setExternalReference] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  // Reversal state
  const [reversingId, setReversingId] = useState<string | null>(null);
  const [reversalReason, setReversalReason] = useState("Entered by mistake");

  const { data: storeCategories } = useQuery({
    queryKey: ["expense-categories", false],
    queryFn: () => apiRequest<ExpenseCategoryItem[]>("/expense-categories?include_inactive=false"),
    enabled: Boolean(store),
  });

  const dynamicExpenseCategories = useMemo(() => {
    const merged = [...EXPENSE_CATEGORIES];
    if (storeCategories) {
      for (const sc of storeCategories) {
        if (!merged.some((m) => m.value === sc.slug)) {
          merged.push({ value: sc.slug, label: sc.name });
        }
      }
    }
    return merged;
  }, [storeCategories]);

  const availableCategories = useMemo(
    () => (entryType === "income" ? INCOME_CATEGORIES : dynamicExpenseCategories),
    [entryType, dynamicExpenseCategories]
  );

  const queryParams = useMemo(() => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: "15",
      include_reversed: String(includeReversed),
    });
    if (search.trim()) params.set("search", search.trim());
    if (entryTypeFilter) params.set("entry_type", entryTypeFilter);
    if (paymentMethodFilter) params.set("payment_method", paymentMethodFilter);
    if (categoryFilter) params.set("category", categoryFilter);
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    return params.toString();
  }, [
    page,
    includeReversed,
    search,
    entryTypeFilter,
    paymentMethodFilter,
    categoryFilter,
    dateFrom,
    dateTo,
  ]);

  const summaryParams = useMemo(() => {
    const params = new URLSearchParams();
    if (paymentMethodFilter) params.set("payment_method", paymentMethodFilter);
    if (categoryFilter) params.set("category", categoryFilter);
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    return params.toString();
  }, [paymentMethodFilter, categoryFilter, dateFrom, dateTo]);

  const {
    data: ledgerData,
    isLoading: listLoading,
    error: listError,
  } = useQuery({
    queryKey: ["ledger-entries", queryParams],
    queryFn: () => apiRequest<PaginatedLedgerEntries>(`/ledger?${queryParams}`),
    enabled: Boolean(store),
  });

  const { data: summary, isLoading: summaryLoading } = useQuery({
    queryKey: ["ledger-summary", summaryParams],
    queryFn: () =>
      apiRequest<LedgerSummary>(`/ledger/summary${summaryParams ? `?${summaryParams}` : ""}`),
    enabled: Boolean(store),
  });

  const openCreateForm = (type: "income" | "expense") => {
    setEditingEntry(null);
    setEntryType(type);
    setPaymentMethod("cash");
    setCategory(type === "income" ? "cash_sales" : "inventory_stock");
    setAmount("");
    setEntryDate(todayISO());
    setDescription("");
    setCounterpartyName("");
    setExternalReference("");
    setFormError(null);
    setShowForm(true);
  };

  const openEditForm = (item: LedgerEntry) => {
    setEditingEntry(item);
    setEntryType(item.entry_type);
    setPaymentMethod(item.payment_method);
    setCategory(item.category);
    setAmount(Number(item.amount).toFixed(2));
    setEntryDate(item.entry_date);
    setDescription(item.description || "");
    setCounterpartyName(item.counterparty_name || "");
    setExternalReference(item.external_reference || "");
    setFormError(null);
    setShowForm(true);
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const parsedAmount = Number(amount);
      if (!amount || Number.isNaN(parsedAmount) || parsedAmount <= 0) {
        throw new Error("Enter a valid positive amount greater than ₹0.00.");
      }
      if (!entryDate) {
        throw new Error("Select a transaction date.");
      }
      const payload = {
        entry_type: entryType,
        payment_method: paymentMethod,
        category,
        amount: parsedAmount.toFixed(2),
        entry_date: entryDate,
        description: description.trim(),
        counterparty_name: counterpartyName.trim() || null,
        external_reference: externalReference.trim() || null,
      };
      if (editingEntry) {
        return apiRequest<LedgerEntry>(`/ledger/${editingEntry.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
      }
      return apiRequest<LedgerEntry>("/ledger", {
        method: "POST",
        body: JSON.stringify({ ...payload, source_type: "manual_entry" }),
      });
    },
    onSuccess: () => {
      notify(editingEntry ? "Ledger entry updated." : "Ledger entry recorded.");
      setShowForm(false);
      setEditingEntry(null);
      setFormError(null);
      qc.invalidateQueries({ queryKey: ["ledger-entries"] });
      qc.invalidateQueries({ queryKey: ["ledger-summary"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
    },
    onError: (err: Error) => {
      setFormError(err.message);
      notify(err.message, "error");
    },
  });

  const reverseMutation = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      apiRequest<LedgerEntry>(`/ledger/${id}/reverse`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    onSuccess: () => {
      notify("Ledger entry reversed and audit-logged.");
      setReversingId(null);
      setReversalReason("Entered by mistake");
      qc.invalidateQueries({ queryKey: ["ledger-entries"] });
      qc.invalidateQueries({ queryKey: ["ledger-summary"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
    },
    onError: (err: Error) => notify(err.message, "error"),
  });

  if (!store) {
    return (
      <EmptyState
        title="Configure Your Store First"
        description="Set up your store profile before recording cash sales, expenses, or supplier payments."
        action={
          <Link to="/settings/store">
            <Button>Configure Store Profile</Button>
          </Link>
        }
      />
    );
  }

  const netMovement = Number(summary?.net_cash_movement || 0);
  const totalPages = ledgerData ? Math.max(1, Math.ceil(ledgerData.total / ledgerData.page_size)) : 1;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Financial Ledger
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Record cash &amp; digital sales, shop expenses, and supplier payments in one ledger.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Button
            variant="outline"
            onClick={() => openCreateForm("income")}
            className="border-emerald-500/40 text-emerald-700 hover:bg-emerald-50 dark:text-emerald-400 dark:hover:bg-emerald-950/40"
          >
            <Plus className="h-4 w-4" />
            Add Income
          </Button>
          <Button onClick={() => openCreateForm("expense")}>
            <Plus className="h-4 w-4" />
            Add Expense
          </Button>
        </div>
      </div>

      {/* Summary KPI Cards */}
      {summaryLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <Skeleton key={n} className="h-28 w-full" />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <span>Recorded Income</span>
              <ArrowDownLeft className="h-4 w-4 text-emerald-500" />
            </div>
            <div className="mt-2 text-2xl font-bold text-emerald-600 dark:text-emerald-400">
              {formatINR(summary?.total_recorded_income || "0")}
            </div>
            <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Cash {formatINR(summary?.cash_income || "0")} · Digital{" "}
              {formatINR(summary?.digital_income || "0")}
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <span>Recorded Expenses</span>
              <ArrowUpRight className="h-4 w-4 text-rose-500" />
            </div>
            <div className="mt-2 text-2xl font-bold text-rose-600 dark:text-rose-400">
              {formatINR(summary?.total_recorded_expenses || "0")}
            </div>
            <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Cash {formatINR(summary?.cash_expenses || "0")} · Digital{" "}
              {formatINR(summary?.digital_expenses || "0")}
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <span>Net Cash Movement</span>
              <Wallet className="h-4 w-4 text-sky-500" />
            </div>
            <div
              className={`mt-2 text-2xl font-bold ${
                netMovement >= 0
                  ? "text-slate-900 dark:text-white"
                  : "text-rose-600 dark:text-rose-400"
              }`}
            >
              {formatINR(summary?.net_cash_movement || "0")}
            </div>
            <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Recorded income minus recorded expenses
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <span>Top Expense Categories</span>
              <Banknote className="h-4 w-4 text-amber-500" />
            </div>
            {summary && summary.expense_by_category.length > 0 ? (
              <div className="mt-2 space-y-1">
                {summary.expense_by_category.slice(0, 3).map((cat) => (
                  <div key={cat.category} className="flex items-center justify-between text-xs">
                    <span className="truncate text-slate-600 dark:text-slate-300">
                      {formatCategoryLabel(cat.category)}
                    </span>
                    <span className="font-semibold text-slate-900 dark:text-white">
                      {formatINR(cat.amount)}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                No recorded expenses in the current filter.
              </p>
            )}
          </Card>
        </div>
      )}

      {/* Create / Edit Entry Form */}
      {showForm && (
        <Card className="border-sky-500/30 p-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                {editingEntry ? "Edit Ledger Entry" : "Record Financial Entry"}
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Only manually entered records can be edited or reversed. UPI QR collections remain in Transactions.
              </p>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setShowForm(false);
                setEditingEntry(null);
              }}
            >
              Cancel
            </Button>
          </div>

          {formError && (
            <div className="mb-4 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-600 dark:text-rose-400">
              {formError}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveMutation.mutate();
            }}
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
          >
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Transaction Type
              </label>
              <Select
                aria-label="Transaction Type"
                value={entryType}
                onChange={(e) => {
                  const nextType = e.target.value as "income" | "expense";
                  setEntryType(nextType);
                  setCategory(nextType === "income" ? "cash_sales" : "inventory_stock");
                }}
              >
                <option value="income">Income (Sale / Receipt)</option>
                <option value="expense">Expense / Supplier Payment</option>
              </Select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Payment Method
              </label>
              <Select
                aria-label="Payment Method"
                value={paymentMethod}
                onChange={(e) => setPaymentMethod(e.target.value as "cash" | "digital")}
              >
                <option value="cash">Cash</option>
                <option value="digital">Digital (UPI / Bank)</option>
              </Select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Category
              </label>
              <Select
                aria-label="Category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {availableCategories.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </Select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Amount (INR)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0.01"
                required
                placeholder="e.g. 1250.00"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Date
              </label>
              <Input
                type="date"
                required
                value={entryDate}
                onChange={(e) => setEntryDate(e.target.value)}
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Supplier / Counterparty (Optional)
              </label>
              <Input
                placeholder="e.g. Metro Wholesale / Walk-in"
                value={counterpartyName}
                onChange={(e) => setCounterpartyName(e.target.value)}
              />
            </div>

            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Description
              </label>
              <Input
                placeholder="e.g. Morning counter cash sales or Rice & Dal stock purchase"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Reference / Bill No. (Optional)
              </label>
              <Input
                placeholder="Invoice or UTR reference"
                value={externalReference}
                onChange={(e) => setExternalReference(e.target.value)}
              />
            </div>

            <div className="flex items-end justify-end gap-2 sm:col-span-2 lg:col-span-3">
              <Button type="submit" disabled={saveMutation.isPending}>
                {saveMutation.isPending
                  ? "Saving..."
                  : editingEntry
                    ? "Save Changes"
                    : "Record Entry"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Filters */}
      <Card className="p-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative lg:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" />
            <Input
              aria-label="Search ledger"
              placeholder="Search description, supplier, reference..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              className="pl-9"
            />
          </div>

          <Select
            aria-label="Filter by type"
            value={entryTypeFilter}
            onChange={(e) => {
              setEntryTypeFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Types</option>
            <option value="income">Income</option>
            <option value="expense">Expense</option>
          </Select>

          <Select
            aria-label="Filter by payment method"
            value={paymentMethodFilter}
            onChange={(e) => {
              setPaymentMethodFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Methods</option>
            <option value="cash">Cash</option>
            <option value="digital">Digital</option>
          </Select>

          <Select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Categories</option>
            {ALL_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </Select>

          <div className="flex items-center gap-2">
            <Input
              type="date"
              aria-label="Date from"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setPage(1);
              }}
            />
            <Input
              type="date"
              aria-label="Date to"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setPage(1);
              }}
            />
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={includeReversed}
              onChange={(e) => {
                setIncludeReversed(e.target.checked);
                setPage(1);
              }}
              className="rounded border-slate-300 text-sky-600 focus:ring-sky-500"
            />
            <span>Show reversed entries</span>
          </label>
          <button
            type="button"
            onClick={() => {
              setSearch("");
              setEntryTypeFilter("");
              setPaymentMethodFilter("");
              setCategoryFilter("");
              setDateFrom("");
              setDateTo("");
              setIncludeReversed(false);
              setPage(1);
            }}
            className="font-medium text-sky-600 hover:underline dark:text-sky-400"
          >
            Reset filters
          </button>
        </div>
      </Card>

      {/* Ledger History Table */}
      <Card className="overflow-hidden">
        {listLoading ? (
          <div className="space-y-3 p-5">
            {[1, 2, 3, 4].map((n) => (
              <Skeleton key={n} className="h-12 w-full" />
            ))}
          </div>
        ) : listError ? (
          <div className="p-6 text-sm text-rose-600 dark:text-rose-400">
            {(listError as Error).message}
          </div>
        ) : !ledgerData || ledgerData.items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No ledger entries found"
              description="Record cash sales, shop expenses, or supplier payments to track your daily cash movement."
              action={
                <div className="flex gap-2">
                  <Button variant="outline" onClick={() => openCreateForm("income")}>
                    Add Income
                  </Button>
                  <Button onClick={() => openCreateForm("expense")}>Add Expense</Button>
                </div>
              }
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50/70 text-xs uppercase text-slate-500 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Type &amp; Category</th>
                    <th className="px-4 py-3">Method</th>
                    <th className="px-4 py-3">Details</th>
                    <th className="px-4 py-3 text-right">Amount</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {ledgerData.items.map((item) => {
                    const isEligible =
                      item.source_type === "manual_entry" && item.status !== "reversed";
                    return (
                      <React.Fragment key={item.id}>
                        <tr className="hover:bg-slate-50/70 dark:hover:bg-slate-900/40">
                          <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-900 dark:text-slate-100">
                            {item.entry_date}
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-2">
                              <span
                                className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${
                                  item.entry_type === "income"
                                    ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                                    : "bg-rose-500/15 text-rose-700 dark:text-rose-400"
                                }`}
                              >
                                {item.entry_type}
                              </span>
                              <span className="font-medium text-slate-800 dark:text-slate-200">
                                {formatCategoryLabel(item.category)}
                              </span>
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 text-slate-600 dark:text-slate-300">
                            <span className="inline-flex items-center gap-1.5 capitalize">
                              {item.payment_method === "cash" ? (
                                <Banknote className="h-3.5 w-3.5 text-emerald-500" />
                              ) : (
                                <Smartphone className="h-3.5 w-3.5 text-sky-500" />
                              )}
                              {item.payment_method}
                            </span>
                          </td>
                          <td className="max-w-xs px-4 py-3">
                            <div className="truncate text-slate-900 dark:text-slate-100">
                              {item.description || "—"}
                            </div>
                            {(item.counterparty_name || item.external_reference) && (
                              <div className="truncate text-xs text-slate-500 dark:text-slate-400">
                                {[item.counterparty_name, item.external_reference]
                                  .filter(Boolean)
                                  .join(" · ")}
                              </div>
                            )}
                          </td>
                          <td
                            className={`whitespace-nowrap px-4 py-3 text-right font-semibold ${
                              item.entry_type === "income"
                                ? "text-emerald-600 dark:text-emerald-400"
                                : "text-rose-600 dark:text-rose-400"
                            }`}
                          >
                            {item.entry_type === "income" ? "+" : "-"}
                            {formatINR(item.amount)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3">
                            <StatusBadge status={item.status} />
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 text-right">
                            {isEligible ? (
                              <div className="inline-flex items-center gap-1">
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  aria-label={`Edit ${item.description || item.category}`}
                                  onClick={() => openEditForm(item)}
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                </Button>
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  aria-label={`Reverse ${item.description || item.category}`}
                                  onClick={() => {
                                    setReversingId(item.id);
                                    setReversalReason("Entered by mistake");
                                  }}
                                  className="text-rose-600 hover:bg-rose-500/10 dark:text-rose-400"
                                >
                                  <RotateCcw className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            ) : (
                              <span className="text-xs text-slate-400">Locked</span>
                            )}
                          </td>
                        </tr>
                        {reversingId === item.id && (
                          <tr className="bg-rose-500/5">
                            <td colSpan={7} className="px-4 py-3">
                              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                                <div className="flex flex-1 items-center gap-2">
                                  <span className="text-xs font-medium text-rose-700 dark:text-rose-400">
                                    Reversal reason:
                                  </span>
                                  <Input
                                    value={reversalReason}
                                    onChange={(e) => setReversalReason(e.target.value)}
                                    className="h-8 max-w-sm text-xs"
                                  />
                                </div>
                                <div className="flex items-center gap-2">
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => setReversingId(null)}
                                  >
                                    Cancel
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="danger"
                                    disabled={
                                      reverseMutation.isPending || reversalReason.trim().length < 3
                                    }
                                    onClick={() =>
                                      reverseMutation.mutate({
                                        id: item.id,
                                        reason: reversalReason.trim(),
                                      })
                                    }
                                  >
                                    Confirm Reversal
                                  </Button>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
              <span>
                Showing page {ledgerData.page} of {totalPages} ({ledgerData.total} entries)
              </span>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page >= totalPages}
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
