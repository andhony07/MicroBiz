import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  FileText,
  IndianRupee,
  Plus,
  RotateCcw,
  Truck,
} from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type {
  SupplierBillItem,
  SupplierItem,
  SupplierPaymentItem,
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

function todayIST(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

function generateIdemKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `pay-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function SuppliersPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  // Add Supplier
  const [supName, setSupName] = useState("");
  const [supPhone, setSupPhone] = useState("");
  const [supUpi, setSupUpi] = useState("");

  // Add Bill
  const [billSupplierId, setBillSupplierId] = useState("");
  const [billNumber, setBillNumber] = useState("");
  const [billDate, setBillDate] = useState(todayIST);
  const [dueDate, setDueDate] = useState("");
  const [billAmount, setBillAmount] = useState("");

  // Record Payment
  const [payingBill, setPayingBill] = useState<SupplierBillItem | null>(null);
  const [payDate, setPayDate] = useState(todayIST);
  const [payMethod, setPayMethod] = useState<"cash" | "digital">("cash");
  const [payAmount, setPayAmount] = useState("");
  const [payRef, setPayRef] = useState("");
  const [payIdemKey, setPayIdemKey] = useState("");

  // Reverse Payment
  const [reversingPayId, setReversingPayId] = useState<string | null>(null);
  const [reverseReason, setReverseReason] = useState("Entered incorrect payment");

  const {
    data: suppliers,
    isLoading: supsLoading,
    isError: supsIsError,
    error: supsError,
  } = useQuery({
    queryKey: ["suppliers"],
    queryFn: () => apiRequest<SupplierItem[]>("/suppliers"),
    enabled: Boolean(store),
  });

  const {
    data: bills,
    isLoading: billsLoading,
    isError: billsIsError,
    error: billsError,
  } = useQuery({
    queryKey: ["supplier-bills"],
    queryFn: () => apiRequest<SupplierBillItem[]>("/suppliers/bills"),
    enabled: Boolean(store),
  });

  const {
    data: payments,
    isLoading: paymentsLoading,
    isError: paymentsIsError,
    error: paymentsError,
  } = useQuery({
    queryKey: ["supplier-payments"],
    queryFn: () => apiRequest<SupplierPaymentItem[]>("/suppliers/payments"),
    enabled: Boolean(store),
  });

  const addSupplierMutation = useMutation({
    mutationFn: () =>
      apiRequest<SupplierItem>("/suppliers", {
        method: "POST",
        body: JSON.stringify({
          name: supName.trim(),
          phone: supPhone.trim() || null,
          upi_id: supUpi.trim() || null,
        }),
      }),
    onSuccess: (s) => {
      notify(`Supplier '${s.name}' added.`);
      setSupName("");
      setSupPhone("");
      setSupUpi("");
      if (!billSupplierId) setBillSupplierId(s.id);
      qc.invalidateQueries({ queryKey: ["suppliers"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const addBillMutation = useMutation({
    mutationFn: () => {
      const targetSup = billSupplierId || suppliers?.[0]?.id;
      if (!targetSup) throw new Error("Select a supplier first.");
      const amt = Number(billAmount);
      if (!billAmount || Number.isNaN(amt) || amt <= 0) {
        throw new Error("Enter a valid positive bill amount.");
      }
      return apiRequest<SupplierBillItem>("/suppliers/bills", {
        method: "POST",
        body: JSON.stringify({
          supplier_id: targetSup,
          bill_number: billNumber.trim() || null,
          bill_date: billDate,
          due_date: dueDate || null,
          total_amount: amt.toFixed(2),
        }),
      });
    },
    onSuccess: () => {
      notify("Supplier bill recorded as payable obligation.");
      setBillNumber("");
      setDueDate("");
      setBillAmount("");
      qc.invalidateQueries({ queryKey: ["supplier-bills"] });
      qc.invalidateQueries({ queryKey: ["suppliers"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const payMutation = useMutation({
    mutationFn: () => {
      if (!payingBill) throw new Error("No bill selected.");
      const amt = Number(payAmount);
      if (!payAmount || Number.isNaN(amt) || amt <= 0) {
        throw new Error("Enter a valid positive payment amount.");
      }
      return apiRequest<SupplierPaymentItem>("/suppliers/payments", {
        method: "POST",
        body: JSON.stringify({
          bill_id: payingBill.id,
          payment_date: payDate,
          payment_method: payMethod,
          amount: amt.toFixed(2),
          reference: payRef.trim() || null,
          idempotency_key: payIdemKey || generateIdemKey(),
        }),
      });
    },
    onSuccess: () => {
      notify("Supplier payment recorded and synced to Financial Ledger.");
      setPayingBill(null);
      setPayAmount("");
      setPayRef("");
      setPayIdemKey("");
      qc.invalidateQueries({ queryKey: ["supplier-payments"] });
      qc.invalidateQueries({ queryKey: ["supplier-bills"] });
      qc.invalidateQueries({ queryKey: ["suppliers"] });
      qc.invalidateQueries({ queryKey: ["ledger-entries"] });
      qc.invalidateQueries({ queryKey: ["ledger-summary"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const reversePaymentMutation = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      apiRequest<SupplierPaymentItem>(`/suppliers/payments/${id}/reverse`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    onSuccess: () => {
      notify("Supplier payment reversed and bill balance restored.");
      setReversingPayId(null);
      qc.invalidateQueries({ queryKey: ["supplier-payments"] });
      qc.invalidateQueries({ queryKey: ["supplier-bills"] });
      qc.invalidateQueries({ queryKey: ["suppliers"] });
      qc.invalidateQueries({ queryKey: ["ledger-entries"] });
      qc.invalidateQueries({ queryKey: ["ledger-summary"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  if (!store) {
    return (
      <EmptyState
        title="Configure Store Profile First"
        description="Set up your store profile before managing suppliers and outstanding dues."
        action={
          <Link to="/settings/store">
            <Button>Configure Store Profile</Button>
          </Link>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Suppliers &amp; Outstanding Dues
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Track supplier bills (payables) separately from actual cash/digital payments. Payments automatically create one expense entry in your Financial Ledger.
        </p>
      </div>

      {/* Add Supplier + Add Bill */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-5 space-y-4">
          <div className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-white">
            <Truck className="h-4 w-4 text-sky-500" />
            <span>Add Supplier</span>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              addSupplierMutation.mutate();
            }}
            className="grid gap-3 sm:grid-cols-3"
          >
            <Input
              placeholder="Supplier name"
              aria-label="Supplier name"
              value={supName}
              onChange={(e) => setSupName(e.target.value)}
              required
            />
            <Input
              placeholder="Phone (optional)"
              value={supPhone}
              onChange={(e) => setSupPhone(e.target.value)}
            />
            <Input
              placeholder="UPI ID (optional)"
              value={supUpi}
              onChange={(e) => setSupUpi(e.target.value)}
            />
            <div className="sm:col-span-3 flex justify-end">
              <Button type="submit" disabled={addSupplierMutation.isPending}>
                <Plus className="h-4 w-4" />
                <span>{addSupplierMutation.isPending ? "Saving..." : "Add Supplier"}</span>
              </Button>
            </div>
          </form>
        </Card>

        <Card className="p-5 space-y-4">
          <div className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-white">
            <FileText className="h-4 w-4 text-amber-500" />
            <span>Record Supplier Bill (Payable)</span>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              addBillMutation.mutate();
            }}
            className="grid gap-3 sm:grid-cols-2"
          >
            <Select
              aria-label="Bill supplier"
              value={billSupplierId || suppliers?.[0]?.id || ""}
              onChange={(e) => setBillSupplierId(e.target.value)}
            >
              {!suppliers || suppliers.length === 0 ? (
                <option value="">Add a supplier first</option>
              ) : (
                suppliers.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))
              )}
            </Select>
            <Input
              placeholder="Bill / Invoice No. (optional)"
              value={billNumber}
              onChange={(e) => setBillNumber(e.target.value)}
            />
            <Input
              type="number"
              step="0.01"
              min="0.01"
              placeholder="Total bill amount (INR)"
              aria-label="Total bill amount"
              value={billAmount}
              onChange={(e) => setBillAmount(e.target.value)}
              required
            />
            <div className="grid grid-cols-2 gap-2">
              <Input
                type="date"
                aria-label="Bill date"
                value={billDate}
                onChange={(e) => setBillDate(e.target.value)}
                required
              />
              <Input
                type="date"
                aria-label="Due date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
            </div>
            <div className="sm:col-span-2 flex justify-end">
              <Button
                type="submit"
                disabled={addBillMutation.isPending || !suppliers || suppliers.length === 0}
              >
                <Plus className="h-4 w-4" />
                <span>{addBillMutation.isPending ? "Recording..." : "Record Bill"}</span>
              </Button>
            </div>
          </form>
        </Card>
      </div>

      {/* Supplier Directory */}
      <Card className="p-5 space-y-3">
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">
          Supplier Directory
        </h3>
        {supsLoading ? (
          <Skeleton className="h-16" />
        ) : supsIsError ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-300"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Failed to load suppliers:{" "}
              {supsError instanceof Error ? supsError.message : "Unknown error"}
            </span>
          </div>
        ) : !suppliers || suppliers.length === 0 ? (
          <p className="text-sm text-slate-500">No suppliers added yet.</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {suppliers.map((s) => (
              <div
                key={s.id}
                className="rounded-lg border border-slate-200 p-3.5 text-sm dark:border-slate-800"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-900 dark:text-white">{s.name}</div>
                    <div className="text-xs text-slate-500">
                      {[s.phone, s.upi_id].filter(Boolean).join(" · ") || "No contact details"}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-mono text-xs font-bold text-amber-600 dark:text-amber-400">
                      {formatINR(s.outstanding_dues)}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {s.open_bills_count} open {s.open_bills_count === 1 ? "bill" : "bills"}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Payment Modal / Inline Panel */}
      {payingBill && (
        <Card className="border-sky-500/30 bg-sky-500/5 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Record Payment for {payingBill.supplier_name}{" "}
                {payingBill.bill_number ? `(${payingBill.bill_number})` : ""}
              </h3>
              <p className="text-xs text-slate-500">
                Remaining outstanding balance: {formatINR(payingBill.outstanding_amount)}
              </p>
            </div>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setPayingBill(null);
                setPayIdemKey("");
              }}
            >
              Cancel
            </Button>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              payMutation.mutate();
            }}
            className="grid gap-3 sm:grid-cols-4"
          >
            <Input
              type="number"
              step="0.01"
              min="0.01"
              max={payingBill.outstanding_amount}
              aria-label="Payment amount"
              value={payAmount}
              onChange={(e) => setPayAmount(e.target.value)}
              required
            />
            <Select
              aria-label="Payment method"
              value={payMethod}
              onChange={(e) => setPayMethod(e.target.value as "cash" | "digital")}
            >
              <option value="cash">Cash</option>
              <option value="digital">Digital (UPI / Bank)</option>
            </Select>
            <Input
              type="date"
              aria-label="Payment date"
              value={payDate}
              onChange={(e) => setPayDate(e.target.value)}
              required
            />
            <Input
              placeholder="Reference / UTR (optional)"
              value={payRef}
              onChange={(e) => setPayRef(e.target.value)}
            />
            <div className="sm:col-span-4 flex justify-end">
              <Button type="submit" disabled={payMutation.isPending}>
                <IndianRupee className="h-4 w-4" />
                <span>{payMutation.isPending ? "Recording..." : "Confirm Payment"}</span>
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Supplier Bills Table */}
      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            Supplier Bills &amp; Payables
          </h3>
        </div>
        {billsLoading ? (
          <div className="p-5">
            <Skeleton className="h-16" />
          </div>
        ) : billsIsError ? (
          <div className="p-5">
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-300"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                Failed to load supplier bills:{" "}
                {billsError instanceof Error ? billsError.message : "Unknown error"}
              </span>
            </div>
          </div>
        ) : !bills || bills.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No supplier bills recorded"
              description="Record a supplier bill above to track payables and partial/full payments."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 dark:bg-slate-900/60 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-3">Supplier</th>
                  <th className="px-4 py-3">Bill No.</th>
                  <th className="px-4 py-3">Bill / Due Date</th>
                  <th className="px-4 py-3 text-right">Total</th>
                  <th className="px-4 py-3 text-right">Paid</th>
                  <th className="px-4 py-3 text-right">Outstanding</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {bills.map((b) => (
                  <tr key={b.id}>
                    <td className="px-4 py-3 font-medium text-slate-900 dark:text-white">
                      {b.supplier_name}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">{b.bill_number || "—"}</td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      <div>{b.bill_date}</div>
                      {b.due_date && <div className="text-[11px]">Due: {b.due_date}</div>}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs">
                      {formatINR(b.total_amount)}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs text-emerald-600 dark:text-emerald-400">
                      {formatINR(b.paid_amount)}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs font-semibold text-amber-600 dark:text-amber-400">
                      {formatINR(b.outstanding_amount)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={b.status} />
                    </td>
                    <td className="px-4 py-3 text-right">
                      {b.status !== "paid" && b.status !== "cancelled" ? (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            setPayingBill(b);
                            setPayAmount(Number(b.outstanding_amount).toFixed(2));
                            setPayIdemKey(generateIdemKey());
                          }}
                        >
                          Record Payment
                        </Button>
                      ) : (
                        <span className="text-xs text-slate-400">Settled</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Supplier Payment History */}
      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            Supplier Payment History
          </h3>
        </div>
        {paymentsLoading ? (
          <div className="p-5">
            <Skeleton className="h-16" />
          </div>
        ) : paymentsIsError ? (
          <div className="p-5">
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-300"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                Failed to load supplier payments:{" "}
                {paymentsError instanceof Error ? paymentsError.message : "Unknown error"}
              </span>
            </div>
          </div>
        ) : !payments || payments.length === 0 ? (
          <div className="p-6 text-sm text-slate-500">No supplier payments recorded yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 dark:bg-slate-900/60 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Supplier</th>
                  <th className="px-4 py-3">Method</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {payments.map((p) => (
                  <React.Fragment key={p.id}>
                    <tr>
                      <td className="px-4 py-3 text-xs">{p.payment_date}</td>
                      <td className="px-4 py-3 font-medium text-slate-900 dark:text-white">
                        {p.supplier_name}
                        {p.bill_number ? ` (${p.bill_number})` : ""}
                      </td>
                      <td className="px-4 py-3 text-xs capitalize">{p.payment_method}</td>
                      <td className="px-4 py-3 text-right font-mono text-xs font-semibold">
                        {formatINR(p.amount)}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={p.status} />
                      </td>
                      <td className="px-4 py-3 text-right">
                        {p.status === "recorded" ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            className="text-rose-600 hover:bg-rose-500/10"
                            onClick={() => setReversingPayId(p.id)}
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                            <span>Reverse</span>
                          </Button>
                        ) : (
                          <span className="text-xs text-slate-400">Reversed</span>
                        )}
                      </td>
                    </tr>
                    {reversingPayId === p.id && (
                      <tr className="bg-rose-500/5">
                        <td colSpan={6} className="px-4 py-3">
                          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                            <Input
                              aria-label="Payment reversal reason"
                              value={reverseReason}
                              onChange={(e) => setReverseReason(e.target.value)}
                              className="h-8 max-w-sm text-xs"
                            />
                            <div className="flex gap-2">
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setReversingPayId(null)}
                              >
                                Cancel
                              </Button>
                              <Button
                                size="sm"
                                variant="danger"
                                disabled={
                                  reversePaymentMutation.isPending || reverseReason.trim().length < 3
                                }
                                onClick={() =>
                                  reversePaymentMutation.mutate({
                                    id: p.id,
                                    reason: reverseReason.trim(),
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
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
