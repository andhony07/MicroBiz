import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Archive,
  Calculator,
  CheckCircle2,
  FolderPlus,
  RotateCcw,
  Trash2,
} from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type {
  DailyCashClosingItem,
  DailyCashPreview,
  ExpenseCategoryItem,
} from "../../types/api";
import { formatINR } from "../../utils/format";
import {
  Button,
  Card,
  EmptyState,
  Input,
  Skeleton,
  StatusBadge,
} from "../../components/ui/Primitives";

function todayIST(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

export function CashOperationsPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  // Daily Cash Closing state
  const [businessDate, setBusinessDate] = useState(todayIST);
  const [openingCash, setOpeningCash] = useState("0.00");
  const [openingCashDirty, setOpeningCashDirty] = useState(false);
  const [actualCounted, setActualCounted] = useState("");
  const [closingNotes, setClosingNotes] = useState("");
  const [reopeningId, setReopeningId] = useState<string | null>(null);
  const [reopenReason, setReopenReason] = useState("Count correction");

  // Expense Category state
  const [showInactiveCats, setShowInactiveCats] = useState(false);
  const [newCatName, setNewCatName] = useState("");
  const [newCatDesc, setNewCatDesc] = useState("");

  const {
    data: preview,
    isLoading: previewLoading,
    isError: previewIsError,
    error: previewError,
  } = useQuery({
    queryKey: ["cash-closing-preview", businessDate],
    queryFn: () =>
      apiRequest<DailyCashPreview>(`/cash-closings/preview?business_date=${businessDate}`),
    enabled: Boolean(store) && Boolean(businessDate),
  });

  useEffect(() => {
    if (!openingCashDirty && preview && preview.suggested_opening_cash) {
      setOpeningCash(Number(preview.suggested_opening_cash).toFixed(2));
    }
  }, [preview, openingCashDirty]);

  const {
    data: closings,
    isLoading: closingsLoading,
    isError: closingsIsError,
    error: closingsError,
  } = useQuery({
    queryKey: ["cash-closings"],
    queryFn: () => apiRequest<DailyCashClosingItem[]>("/cash-closings"),
    enabled: Boolean(store),
  });

  const {
    data: categories,
    isLoading: catsLoading,
    isError: catsIsError,
    error: catsError,
  } = useQuery({
    queryKey: ["expense-categories", showInactiveCats],
    queryFn: () =>
      apiRequest<ExpenseCategoryItem[]>(
        `/expense-categories?include_inactive=${showInactiveCats}`
      ),
    enabled: Boolean(store),
  });

  const closeDayMutation = useMutation({
    mutationFn: () => {
      const openVal = Number(openingCash || 0);
      const actVal = Number(actualCounted);
      if (Number.isNaN(openVal) || openVal < 0) {
        throw new Error("Opening cash must be ₹0.00 or more.");
      }
      if (!actualCounted || Number.isNaN(actVal) || actVal < 0) {
        throw new Error("Enter the actual counted cash in drawer.");
      }
      return apiRequest<DailyCashClosingItem>("/cash-closings", {
        method: "POST",
        body: JSON.stringify({
          business_date: businessDate,
          opening_cash: openVal.toFixed(2),
          actual_counted_cash: actVal.toFixed(2),
          notes: closingNotes.trim() || null,
        }),
      });
    },
    onSuccess: () => {
      notify("Daily cash closing recorded.");
      setActualCounted("");
      setClosingNotes("");
      qc.invalidateQueries({ queryKey: ["cash-closings"] });
      qc.invalidateQueries({ queryKey: ["cash-closing-preview"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const reopenMutation = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      apiRequest<DailyCashClosingItem>(`/cash-closings/${id}/reopen`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    onSuccess: () => {
      notify("Cash closing reopened for adjustment.");
      setReopeningId(null);
      qc.invalidateQueries({ queryKey: ["cash-closings"] });
      qc.invalidateQueries({ queryKey: ["cash-closing-preview"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const addCatMutation = useMutation({
    mutationFn: () =>
      apiRequest<ExpenseCategoryItem>("/expense-categories", {
        method: "POST",
        body: JSON.stringify({
          name: newCatName.trim(),
          description: newCatDesc.trim(),
        }),
      }),
    onSuccess: () => {
      notify("Expense category added.");
      setNewCatName("");
      setNewCatDesc("");
      qc.invalidateQueries({ queryKey: ["expense-categories"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const toggleCatMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      apiRequest<ExpenseCategoryItem>(`/expense-categories/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active }),
      }),
    onSuccess: () => {
      notify("Expense category updated.");
      qc.invalidateQueries({ queryKey: ["expense-categories"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const deleteCatMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest<void>(`/expense-categories/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      notify("Unused expense category deleted.");
      qc.invalidateQueries({ queryKey: ["expense-categories"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  if (!store) {
    return (
      <EmptyState
        title="Configure Store Profile First"
        description="Set up your store profile before managing daily cash closings or expense categories."
        action={
          <Link to="/settings/store">
            <Button>Configure Store Profile</Button>
          </Link>
        }
      />
    );
  }

  const cashInNum = Number(preview?.cash_income || 0);
  const cashOutNum = Number(preview?.cash_expenses || 0);
  const openNum = Number(openingCash || 0);
  const expectedClosing = openNum + cashInNum - cashOutNum;
  const actualNum = actualCounted ? Number(actualCounted) : null;
  const liveVariance = actualNum !== null && !Number.isNaN(actualNum) ? actualNum - expectedClosing : null;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Daily Cash Closing &amp; Expense Categories
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Reconcile your physical cash drawer against recorded cash sales &amp; expenses (Asia/Kolkata IST), and manage reusable expense categories.
        </p>
      </div>

      {/* Section 1: Daily Cash Closing */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-1 space-y-4">
          <div className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-white">
            <Calculator className="h-4 w-4 text-sky-500" />
            <span>Close Business Day</span>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              closeDayMutation.mutate();
            }}
            className="space-y-3"
          >
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Business Date (IST)
              </label>
              <Input
                type="date"
                aria-label="Business Date"
                value={businessDate}
                onChange={(e) => {
                  setBusinessDate(e.target.value);
                  setOpeningCashDirty(false);
                }}
                required
              />
            </div>

            {previewLoading ? (
              <Skeleton className="h-20 w-full" />
            ) : previewIsError ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>
                  Failed to load daily cash preview:{" "}
                  {previewError instanceof Error ? previewError.message : "Unknown error"}
                </span>
              </div>
            ) : (
              <div className="rounded-lg bg-slate-50 p-3 text-xs space-y-1 dark:bg-slate-900/60">
                <div className="flex justify-between">
                  <span className="text-slate-500">Cash Income (Recorded):</span>
                  <span className="font-mono font-semibold text-emerald-600 dark:text-emerald-400">
                    +{formatINR(preview?.cash_income || "0")}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Cash Expenses (Recorded):</span>
                  <span className="font-mono font-semibold text-rose-600 dark:text-rose-400">
                    -{formatINR(preview?.cash_expenses || "0")}
                  </span>
                </div>
                <div className="flex justify-between border-t border-slate-200 pt-1 dark:border-slate-800">
                  <span className="font-medium text-slate-700 dark:text-slate-200">
                    Expected Closing Cash:
                  </span>
                  <span className="font-mono font-bold text-slate-900 dark:text-white">
                    {formatINR(expectedClosing)}
                  </span>
                </div>
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Opening Cash Balance (INR)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                aria-label="Opening Cash Balance"
                value={openingCash}
                onChange={(e) => {
                  setOpeningCashDirty(true);
                  setOpeningCash(e.target.value);
                }}
                required
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Actual Counted Cash (INR)
              </label>
              <Input
                type="number"
                step="0.01"
                min="0"
                aria-label="Actual Counted Cash"
                placeholder="e.g. 4250.00"
                value={actualCounted}
                onChange={(e) => setActualCounted(e.target.value)}
                required
              />
            </div>

            {liveVariance !== null && (
              <div
                className={`rounded-lg border px-3 py-2 text-xs font-medium ${
                  liveVariance === 0
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                }`}
              >
                Cash Variance: {liveVariance >= 0 ? "+" : ""}
                {formatINR(liveVariance)} (Actual − Expected)
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Notes (Optional)
              </label>
              <Input
                placeholder="e.g. End of shift drawer count"
                value={closingNotes}
                onChange={(e) => setClosingNotes(e.target.value)}
              />
            </div>

            {preview?.already_closed ? (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
                This business date is already closed. Reopen it from the history table to adjust.
              </div>
            ) : (
              <Button
                type="submit"
                className="w-full"
                disabled={closeDayMutation.isPending}
              >
                <CheckCircle2 className="h-4 w-4" />
                <span>{closeDayMutation.isPending ? "Closing..." : "Submit Daily Cash Closing"}</span>
              </Button>
            )}
          </form>
        </Card>

        <Card className="overflow-hidden lg:col-span-2">
          <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Cash Closing History
            </h3>
            <p className="text-xs text-slate-500">
              Closed snapshots are locked against silent historical edits. Reopen explicitly with a reason if needed.
            </p>
          </div>
          {closingsLoading ? (
            <div className="p-5 space-y-3">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          ) : closingsIsError ? (
            <div className="p-5">
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-300"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>
                  Failed to load cash closing history:{" "}
                  {closingsError instanceof Error ? closingsError.message : "Unknown error"}
                </span>
              </div>
            </div>
          ) : !closings || closings.length === 0 ? (
            <div className="p-6">
              <EmptyState
                title="No daily cash closings yet"
                description="Submit your first end-of-day cash drawer count on the left."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500 dark:bg-slate-900/60 dark:text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3 text-right">Opening</th>
                    <th className="px-4 py-3 text-right">Expected</th>
                    <th className="px-4 py-3 text-right">Actual</th>
                    <th className="px-4 py-3 text-right">Variance</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {closings.map((c) => (
                    <React.Fragment key={c.id}>
                      <tr>
                        <td className="px-4 py-3 font-medium text-slate-900 dark:text-white">
                          {c.business_date}
                        </td>
                        <td className="px-4 py-3 text-right font-mono text-xs">
                          {formatINR(c.opening_cash)}
                        </td>
                        <td className="px-4 py-3 text-right font-mono text-xs">
                          {formatINR(c.expected_closing_cash)}
                        </td>
                        <td className="px-4 py-3 text-right font-mono text-xs font-semibold">
                          {formatINR(c.actual_counted_cash)}
                        </td>
                        <td
                          className={`px-4 py-3 text-right font-mono text-xs font-semibold ${
                            Number(c.cash_variance) === 0
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-amber-600 dark:text-amber-400"
                          }`}
                        >
                          {Number(c.cash_variance) > 0 ? "+" : ""}
                          {formatINR(c.cash_variance)}
                        </td>
                        <td className="px-4 py-3">
                          <StatusBadge status={c.status} />
                        </td>
                        <td className="px-4 py-3 text-right">
                          {c.status === "closed" ? (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => {
                                setReopeningId(c.id);
                                setReopenReason("Drawer recount adjustment");
                              }}
                            >
                              <RotateCcw className="h-3.5 w-3.5" />
                              <span>Reopen</span>
                            </Button>
                          ) : (
                            <span className="text-xs text-amber-600 dark:text-amber-400">
                              Reopened
                            </span>
                          )}
                        </td>
                      </tr>
                      {reopeningId === c.id && (
                        <tr className="bg-amber-500/5">
                          <td colSpan={7} className="px-4 py-3">
                            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                              <Input
                                aria-label="Reopen reason"
                                value={reopenReason}
                                onChange={(e) => setReopenReason(e.target.value)}
                                className="h-8 max-w-sm text-xs"
                              />
                              <div className="flex gap-2">
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => setReopeningId(null)}
                                >
                                  Cancel
                                </Button>
                                <Button
                                  size="sm"
                                  variant="danger"
                                  disabled={
                                    reopenMutation.isPending || reopenReason.trim().length < 3
                                  }
                                  onClick={() =>
                                    reopenMutation.mutate({
                                      id: c.id,
                                      reason: reopenReason.trim(),
                                    })
                                  }
                                >
                                  Confirm Reopen
                                </Button>
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      {/* Section 2: Expense Category Management */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Expense Categories
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Categories used by ledger entries cannot be deleted — archive/deactivate them instead to preserve history.
            </p>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <input
              type="checkbox"
              checked={showInactiveCats}
              onChange={(e) => setShowInactiveCats(e.target.checked)}
              className="rounded border-slate-300 text-sky-600"
            />
            <span>Show archived categories</span>
          </label>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (newCatName.trim().length >= 2) addCatMutation.mutate();
          }}
          className="grid gap-3 sm:grid-cols-3"
        >
          <Input
            placeholder="New category name (e.g. Cold Storage)"
            value={newCatName}
            onChange={(e) => setNewCatName(e.target.value)}
            required
          />
          <Input
            placeholder="Description (optional)"
            value={newCatDesc}
            onChange={(e) => setNewCatDesc(e.target.value)}
          />
          <Button type="submit" disabled={addCatMutation.isPending}>
            <FolderPlus className="h-4 w-4" />
            <span>{addCatMutation.isPending ? "Adding..." : "Add Category"}</span>
          </Button>
        </form>

        {catsLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : catsIsError ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-300"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Failed to load expense categories:{" "}
              {catsError instanceof Error ? catsError.message : "Unknown error"}
            </span>
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {categories?.map((cat) => (
              <div
                key={cat.id}
                className="flex items-center justify-between rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2 font-medium text-slate-900 dark:text-white">
                    <span className="truncate">{cat.name}</span>
                    {!cat.is_active && (
                      <span className="rounded bg-slate-200 px-1.5 py-0.5 text-[10px] text-slate-600 dark:bg-slate-800 dark:text-slate-400">
                        Archived
                      </span>
                    )}
                  </div>
                  <div className="truncate text-xs text-slate-500">
                    {cat.usage_count} ledger {cat.usage_count === 1 ? "entry" : "entries"}
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={cat.is_active ? `Archive ${cat.name}` : `Activate ${cat.name}`}
                    onClick={() =>
                      toggleCatMutation.mutate({ id: cat.id, is_active: !cat.is_active })
                    }
                  >
                    <Archive className="h-3.5 w-3.5" />
                  </Button>
                  {(cat.can_delete ?? (cat.usage_count === 0 && !cat.is_default)) && (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Delete ${cat.name}`}
                      onClick={() => deleteCatMutation.mutate(cat.id)}
                      className="text-rose-600 hover:bg-rose-500/10"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
