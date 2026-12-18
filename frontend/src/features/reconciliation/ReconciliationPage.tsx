import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, Eye, Upload } from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type {
  CSVPreviewResult,
  ReceivingAccount,
  ReconciliationBatch,
  ReconciliationRecord,
} from "../../types/api";
import { formatINR, formatISTDateTime } from "../../utils/format";
import { Button, Card, EmptyState, Input, Select, StatusBadge } from "../../components/ui/Primitives";

const EXPENSE_CLASSIFY_CATEGORIES = [
  { value: "inventory_stock", label: "Inventory / Stock" },
  { value: "supplier_payment", label: "Supplier Payment" },
  { value: "rent", label: "Shop Rent" },
  { value: "utilities", label: "Electricity & Utilities" },
  { value: "staff_wages", label: "Staff Wages" },
  { value: "transport", label: "Transport & Delivery" },
  { value: "maintenance", label: "Repairs & Maintenance" },
  { value: "other_expense", label: "Other Expense" },
];

const INCOME_CLASSIFY_CATEGORIES = [
  { value: "digital_sales", label: "Digital Sales" },
  { value: "other_income", label: "Other Income" },
];

type RecordFilterKey =
  | "all"
  | "matched"
  | "unmatched"
  | "duplicates"
  | "credits"
  | "debits"
  | "awaiting_review"
  | "classified"
  | "excluded";

const RECORD_FILTER_TABS: Array<{ key: RecordFilterKey; label: string }> = [
  { key: "all", label: "All" },
  { key: "awaiting_review", label: "Awaiting Review" },
  { key: "matched", label: "Matched" },
  { key: "unmatched", label: "Unmatched" },
  { key: "duplicates", label: "Duplicates" },
  { key: "credits", label: "Incoming Credits" },
  { key: "debits", label: "Outgoing Debits" },
  { key: "classified", label: "Classified into Ledger" },
  { key: "excluded", label: "Excluded" },
];

export function ReconciliationPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(null);
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [dateFormat, setDateFormat] = useState<string>("auto_dmy");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<CSVPreviewResult | null>(null);
  const [detectedHeaders, setDetectedHeaders] = useState<string[]>([]);
  const [columnMap, setColumnMap] = useState<Record<string, string>>({});
  const [ambiguousChoices, setAmbiguousChoices] = useState<Record<string, string>>({});
  const [recordFilter, setRecordFilter] = useState<RecordFilterKey>("all");
  const [ledgerActionTarget, setLedgerActionTarget] = useState<{
    record: ReconciliationRecord;
    decision: "approve_expense" | "approve_income" | "exclude" | "resolve_duplicate";
  } | null>(null);
  const [ledgerCategory, setLedgerCategory] = useState("supplier_payment");
  const [ledgerCounterparty, setLedgerCounterparty] = useState("");
  const [ledgerDescription, setLedgerDescription] = useState("");
  const [ledgerReason, setLedgerReason] = useState("");

  const { data: accounts } = useQuery({
    queryKey: ["receiving-accounts"],
    queryFn: () => apiRequest<ReceivingAccount[]>("/stores/current/accounts"),
    enabled: Boolean(store),
  });

  useEffect(() => {
    if (!selectedAccountId && accounts && accounts.length > 0) {
      const primary = accounts.find((a) => a.is_primary) || accounts[0];
      setSelectedAccountId(primary.id);
    }
  }, [accounts, selectedAccountId]);

  const { data: batches } = useQuery({
    queryKey: ["recon-batches"],
    queryFn: () => apiRequest<ReconciliationBatch[]>("/reconciliation/batches"),
    enabled: Boolean(store),
  });

  const activeBatchId = selectedBatchId || batches?.[0]?.id || null;
  const activeBatch = batches?.find((b) => b.id === activeBatchId) || null;

  const { data: records } = useQuery({
    queryKey: ["recon-records", activeBatchId],
    queryFn: () =>
      apiRequest<ReconciliationRecord[]>(`/reconciliation/batches/${activeBatchId}/records`),
    enabled: Boolean(activeBatchId),
  });

  const previewMutation = useMutation({
    mutationFn: async (customMap?: Record<string, string>) => {
      if (!file) throw new Error("Select a CSV statement file first");
      const form = new FormData();
      form.append("file", file);
      form.append("date_format", dateFormat);
      if (customMap && Object.values(customMap).some(Boolean)) {
        form.append("column_mapping_json", JSON.stringify(customMap));
      }
      return apiRequest<CSVPreviewResult>("/reconciliation/preview", {
        method: "POST",
        body: form,
      });
    },
    onSuccess: (res) => {
      setPreview(res);
      setDetectedHeaders(res.headers);
      const initial: Record<string, string> = {};
      for (const [k, v] of Object.entries(res.detected_mapping)) {
        if (v) initial[k] = v;
      }
      setColumnMap(initial);
    },
    onError: async (e: Error) => {
      notify(e.message, "error");
      if (file) {
        try {
          const form = new FormData();
          form.append("file", file);
          const hdrRes = await apiRequest<{ headers: string[] }>("/reconciliation/preview-headers", {
            method: "POST",
            body: form,
          });
          setDetectedHeaders(hdrRes.headers);
        } catch {
          // ignore secondary header fetch failure
        }
      }
    },
  });

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error("Select a CSV statement file first");
      const form = new FormData();
      form.append("file", file);
      form.append("date_format", dateFormat);
      if (selectedAccountId) {
        form.append("receiving_account_id", selectedAccountId);
      }
      if (Object.values(columnMap).some(Boolean)) {
        form.append("column_mapping_json", JSON.stringify(columnMap));
      }
      return apiRequest<ReconciliationBatch>("/reconciliation/import", {
        method: "POST",
        body: form,
      });
    },
    onSuccess: (batch) => {
      setSelectedBatchId(batch.id);
      setFile(null);
      setPreview(null);
      setDetectedHeaders([]);
      setColumnMap({});
      qc.invalidateQueries({ queryKey: ["recon-batches"] });
      qc.invalidateQueries({ queryKey: ["analytics-overview"] });
      notify(`Imported ${batch.total_rows} rows (${batch.matched_count} exact UTR matches).`);
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const reviewMutation = useMutation({
    mutationFn: ({
      recordId,
      action,
      classification,
      matched_transaction_id,
    }: {
      recordId: string;
      action: string;
      classification?: string;
      matched_transaction_id?: string;
    }) =>
      apiRequest(`/reconciliation/batches/${activeBatchId}/records/${recordId}/review`, {
        method: "POST",
        body: JSON.stringify({ action, classification, matched_transaction_id }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recon-records", activeBatchId] });
      qc.invalidateQueries({ queryKey: ["recon-batches"] });
      qc.invalidateQueries({ queryKey: ["transactions"] });
      qc.invalidateQueries({ queryKey: ["analytics-overview"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
      qc.invalidateQueries({ queryKey: ["analytics-full"] });
      qc.invalidateQueries({ queryKey: ["notif-events"] });
      qc.invalidateQueries({ queryKey: ["notif-jobs"] });
      notify("Reconciliation row reviewed.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const classifyMutation = useMutation({
    mutationFn: ({
      recordId,
      decision,
      category,
      counterparty_name,
      description,
      reason,
    }: {
      recordId: string;
      decision: "approve_expense" | "approve_income" | "exclude" | "resolve_duplicate";
      category?: string;
      counterparty_name?: string;
      description?: string;
      reason?: string;
    }) =>
      apiRequest(`/reconciliation/batches/${activeBatchId}/records/${recordId}/classify-ledger`, {
        method: "POST",
        body: JSON.stringify({
          decision,
          category,
          counterparty_name: counterparty_name || null,
          description: description || null,
          reason: reason || null,
        }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recon-records", activeBatchId] });
      qc.invalidateQueries({ queryKey: ["recon-batches"] });
      qc.invalidateQueries({ queryKey: ["ledger-entries"] });
      qc.invalidateQueries({ queryKey: ["ledger-summary"] });
      qc.invalidateQueries({ queryKey: ["microbiz-dashboard"] });
      setLedgerActionTarget(null);
      notify("Statement record updated in Financial Ledger.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const openLedgerAction = (
    record: ReconciliationRecord,
    decision: "approve_expense" | "approve_income" | "exclude" | "resolve_duplicate"
  ) => {
    setLedgerActionTarget({ record, decision });
    setLedgerCategory(decision === "approve_income" ? "other_income" : "supplier_payment");
    setLedgerCounterparty("");
    setLedgerDescription(record.description || "");
    setLedgerReason(
      decision === "resolve_duplicate" ? "Duplicate confirmed and skipped" : "Personal or non-business transfer"
    );
  };

  const filteredRecords = (records || []).filter((r) => {
    const lStatus = r.ledger_status || "awaiting_review";
    switch (recordFilter) {
      case "matched":
        return r.match_status === "matched" || r.match_status === "confirmed" || r.match_status === "suggested_match";
      case "unmatched":
        return r.match_status === "unmatched" || r.match_status === "ambiguous";
      case "duplicates":
        return r.match_status === "duplicate" || lStatus === "duplicate_skipped";
      case "credits":
        return r.direction === "credit";
      case "debits":
        return r.direction === "debit";
      case "awaiting_review":
        return lStatus === "awaiting_review";
      case "classified":
        return lStatus === "classified";
      case "excluded":
        return lStatus === "excluded" || r.match_status === "ignored";
      default:
        return true;
    }
  });

  const isReviewable = (st: string) =>
    st === "unmatched" || st === "suggested_match" || st === "matched" || st === "ambiguous";

  const batchErrors =
    (activeBatch?.summary?.errors as Array<{ row_number: number; message: string }> | undefined) || [];

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Bank Statement Reconciliation
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Preview bank CSV columns, detect balances & UTRs, isolate non-sale credits, and confirm verified revenue one-to-one.
        </p>
      </div>

      <Card className="p-5 space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="recon-account-select" className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              Receiving Bank Account
            </label>
            <Select
              id="recon-account-select"
              value={selectedAccountId}
              onChange={(e) => setSelectedAccountId(e.target.value)}
            >
              <option value="">All Store Receiving Accounts</option>
              {accounts?.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.account_label} — {acc.upi_id} ({acc.account_holder_name})
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label htmlFor="recon-date-format" className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              Statement Date Format
            </label>
            <Select
              id="recon-date-format"
              value={dateFormat}
              onChange={(e) => {
                setDateFormat(e.target.value);
                setPreview(null);
              }}
            >
              <option value="auto_dmy">Indian Bank Standard (DD/MM/YYYY priority)</option>
              <option value="dmy">Strict DD/MM/YYYY</option>
              <option value="mdy">Strict MM/DD/YYYY</option>
              <option value="ymd">ISO YYYY-MM-DD</option>
            </Select>
          </div>
        </div>

        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <input
              type="file"
              accept=".csv"
              onChange={async (e) => {
                const f = e.target.files?.[0] || null;
                setFile(f);
                setPreview(null);
                setDetectedHeaders([]);
                setColumnMap({});
                if (f) {
                  try {
                    const form = new FormData();
                    form.append("file", f);
                    const hdrRes = await apiRequest<{ headers: string[] }>(
                      "/reconciliation/preview-headers",
                      { method: "POST", body: form }
                    );
                    setDetectedHeaders(hdrRes.headers);
                  } catch {
                    // handled on explicit preview click
                  }
                }
              }}
              className="text-sm text-slate-600 dark:text-slate-300"
            />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={() => previewMutation.mutate(undefined)}
              disabled={!file || previewMutation.isPending}
            >
              <Eye className="h-4 w-4" />
              <span>{previewMutation.isPending ? "Previewing..." : "Preview CSV"}</span>
            </Button>
            <Button
              onClick={() => uploadMutation.mutate()}
              disabled={!file || uploadMutation.isPending}
            >
              <Upload className="h-4 w-4" />
              <span>{uploadMutation.isPending ? "Importing..." : "Upload & Reconcile CSV"}</span>
            </Button>
          </div>
        </div>

        {(preview || detectedHeaders.length > 0) && (
          <div className="space-y-4 border-t border-slate-200 pt-4 dark:border-slate-800">
            {preview ? (
              <div className="space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900 dark:text-white">
                    Preview: {preview.total_rows} valid row(s) detected
                    {preview.delimiter ? ` · Delimiter: "${preview.delimiter === "\t" ? "TAB" : preview.delimiter}"` : ""}
                  </div>
                  <div className="flex flex-wrap items-center gap-4 text-slate-500">
                    {preview.total_credits && (
                      <span>Credits: {formatINR(preview.total_credits)}</span>
                    )}
                    {preview.total_debits && (
                      <span>Debits: {formatINR(preview.total_debits)}</span>
                    )}
                    {preview.opening_balance && (
                      <span>Opening Balance: {formatINR(preview.opening_balance)}</span>
                    )}
                    {preview.closing_balance && (
                      <span>Closing Balance: {formatINR(preview.closing_balance)}</span>
                    )}
                    {preview.balance_consistent === true && (
                      <span className="inline-flex items-center gap-1 font-medium text-emerald-600 dark:text-emerald-400">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Balance Consistent
                      </span>
                    )}
                    {preview.balance_consistent === false && (
                      <span className="inline-flex items-center gap-1 font-medium text-amber-600 dark:text-amber-400">
                        <AlertTriangle className="h-3.5 w-3.5" />
                        Discrepancy: {preview.balance_discrepancy ? formatINR(preview.balance_discrepancy) : "Check totals"}
                      </span>
                    )}
                  </div>
                </div>
                {(preview.ambiguous_date_rows ?? 0) > 0 && (
                  <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 px-3 py-2 text-sky-700 dark:text-sky-300">
                    {preview.ambiguous_date_rows} row(s) contain dates where day and month are both ≤ 12. Confirm the Statement Date Format selector above before importing.
                  </div>
                )}
              </div>
            ) : (
              <div className="text-xs font-medium text-amber-600 dark:text-amber-400">
                Custom headers detected — map Date and Description columns below to preview rows.
              </div>
            )}

            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-5">
              {[
                ["date_col", "Txn Date"],
                ["value_date_col", "Value Date"],
                ["description_col", "Description"],
                ["credit_col", "Credit"],
                ["debit_col", "Debit"],
                ["amount_col", "Single Amount"],
                ["type_col", "Dr/Cr Type"],
                ["utr_col", "UTR / Ref"],
                ["balance_col", "Balance"],
              ].map(([key, label]) => (
                <div key={key} className="space-y-1">
                  <label className="block text-[11px] text-slate-500">{label}</label>
                  <Select
                    aria-label={label}
                    className="h-8 text-xs"
                    value={columnMap[key] || ""}
                    onChange={(e) => {
                      const next = { ...columnMap, [key]: e.target.value };
                      setColumnMap(next);
                      if (next.date_col && next.description_col) {
                        previewMutation.mutate(next);
                      }
                    }}
                  >
                    <option value="">(None / Auto)</option>
                    {(preview?.headers || detectedHeaders).map((h) => (
                      <option key={h} value={h}>
                        {h}
                      </option>
                    ))}
                  </Select>
                </div>
              ))}
            </div>

            {preview && preview.errors.length > 0 && (
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-700 dark:text-amber-300">
                <div className="font-semibold flex items-center gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  <span>{preview.errors.length} row(s) had parse warnings/errors:</span>
                </div>
                <ul className="mt-1 list-disc pl-5">
                  {preview.errors.slice(0, 5).map((err, i) => (
                    <li key={i}>
                      Row {err.row_number}: {err.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {preview && (
            <div className="max-h-48 overflow-auto rounded-lg border border-slate-200 dark:border-slate-800">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] uppercase text-slate-500 dark:bg-slate-900">
                  <tr>
                    <th className="px-3 py-2">Row</th>
                    <th className="px-3 py-2">Date (IST)</th>
                    <th className="px-3 py-2">Description</th>
                    <th className="px-3 py-2">Direction</th>
                    <th className="px-3 py-2">Amount</th>
                    <th className="px-3 py-2">UTR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {preview.preview_rows.slice(0, 8).map((r) => (
                    <tr key={r.row_number}>
                      <td className="px-3 py-1.5">{r.row_number}</td>
                      <td className="px-3 py-1.5">
                        {r.transaction_date ? formatISTDateTime(r.transaction_date) : "—"}
                      </td>
                      <td className="max-w-xs truncate px-3 py-1.5">{r.description}</td>
                      <td className="px-3 py-1.5 capitalize">{r.direction}</td>
                      <td className="px-3 py-1.5 font-mono">{formatINR(r.amount)}</td>
                      <td className="px-3 py-1.5 font-mono">{r.utr_reference || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </div>
        )}
      </Card>

      {batches && batches.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {batches.map((b) => (
            <Button
              key={b.id}
              size="sm"
              variant={b.id === activeBatchId ? "primary" : "outline"}
              onClick={() => setSelectedBatchId(b.id)}
            >
              {b.filename} ({b.matched_count}/{b.total_rows})
            </Button>
          ))}
        </div>
      )}

      {activeBatch && (
        <Card className="p-4 text-xs space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-4">
              <span>Total: <strong>{activeBatch.total_rows}</strong></span>
              <span>UTR Matched: <strong>{activeBatch.matched_count}</strong></span>
              <span>Unmatched Credits: <strong>{activeBatch.unmatched_credits_count}</strong></span>
              <span>Ambiguous: <strong>{activeBatch.ambiguous_count || 0}</strong></span>
              <span>Duplicates: <strong>{activeBatch.duplicate_count}</strong></span>
              <span>Reversals: <strong>{activeBatch.reversal_count}</strong></span>
              <span>Parse Errors: <strong>{activeBatch.error_count || 0}</strong></span>
            </div>
            <StatusBadge status={activeBatch.status === "previewed" ? "pending" : activeBatch.status} />
          </div>
          {activeBatch.summary && (
            <div className="flex flex-wrap gap-4 text-[11px] text-slate-500">
              {typeof activeBatch.summary.total_credits === "string" && (
                <span>Valid Credits: {formatINR(activeBatch.summary.total_credits)}</span>
              )}
              {typeof activeBatch.summary.total_debits === "string" && (
                <span>Valid Debits: {formatINR(activeBatch.summary.total_debits)}</span>
              )}
              {typeof activeBatch.summary.opening_balance === "string" && (
                <span>Opening: {formatINR(activeBatch.summary.opening_balance)}</span>
              )}
              {typeof activeBatch.summary.closing_balance === "string" && (
                <span>Closing: {formatINR(activeBatch.summary.closing_balance)}</span>
              )}
              {activeBatch.summary.balance_consistent === true && (
                <span className="text-emerald-600 dark:text-emerald-400">Opening/Closing balance verified</span>
              )}
              {activeBatch.summary.balance_consistent === false && (
                <span className="text-amber-600 dark:text-amber-400">
                  Balance mismatch ({typeof activeBatch.summary.balance_discrepancy === "string" ? formatINR(activeBatch.summary.balance_discrepancy) : "review"})
                </span>
              )}
            </div>
          )}
          {batchErrors.length > 0 && (
            <div className="mt-2 rounded bg-amber-500/10 px-3 py-2 text-amber-700 dark:text-amber-300">
              {batchErrors.slice(0, 3).map((e, i) => (
                <div key={i}>Row {e.row_number}: {e.message}</div>
              ))}
            </div>
          )}
        </Card>
      )}

      {!records || records.length === 0 ? (
        <EmptyState
          title="No statement records selected"
          description="Upload a bank statement CSV above to preview and reconcile incoming UPI credits and outgoing debits."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap gap-1.5 border-b border-slate-200 bg-slate-50/70 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/50">
            {RECORD_FILTER_TABS.map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setRecordFilter(tab.key)}
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  recordFilter === tab.key
                    ? "bg-sky-600 text-white shadow-sm"
                    : "bg-white text-slate-600 hover:bg-slate-100 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {ledgerActionTarget && (
            <div className="border-b border-sky-500/30 bg-sky-500/5 p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-sm font-semibold text-slate-900 dark:text-white">
                    {ledgerActionTarget.decision === "approve_expense" &&
                      "Confirm Expense Classification into Financial Ledger"}
                    {ledgerActionTarget.decision === "approve_income" &&
                      "Confirm Income Classification into Financial Ledger"}
                    {ledgerActionTarget.decision === "exclude" &&
                      "Confirm Exclusion from Financial Ledger"}
                    {ledgerActionTarget.decision === "resolve_duplicate" &&
                      "Confirm Duplicate Resolution"}
                  </div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">
                    Row #{ledgerActionTarget.record.row_number} ·{" "}
                    {ledgerActionTarget.record.direction.toUpperCase()} ·{" "}
                    {formatINR(ledgerActionTarget.record.amount)} ·{" "}
                    {ledgerActionTarget.record.description}
                  </div>
                </div>
                <Button size="sm" variant="ghost" onClick={() => setLedgerActionTarget(null)}>
                  Cancel
                </Button>
              </div>

              {(ledgerActionTarget.decision === "approve_expense" ||
                ledgerActionTarget.decision === "approve_income") ? (
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                      Ledger Category
                    </label>
                    <Select
                      aria-label="Ledger Category"
                      value={ledgerCategory}
                      onChange={(e) => setLedgerCategory(e.target.value)}
                    >
                      {(ledgerActionTarget.decision === "approve_expense"
                        ? EXPENSE_CLASSIFY_CATEGORIES
                        : INCOME_CLASSIFY_CATEGORIES
                      ).map((c) => (
                        <option key={c.value} value={c.value}>
                          {c.label}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                      Counterparty / Supplier (Optional)
                    </label>
                    <Input
                      placeholder="e.g. Wholesale Supplier"
                      value={ledgerCounterparty}
                      onChange={(e) => setLedgerCounterparty(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                      Description
                    </label>
                    <Input
                      value={ledgerDescription}
                      onChange={(e) => setLedgerDescription(e.target.value)}
                    />
                  </div>
                  <div className="flex justify-end sm:col-span-3">
                    <Button
                      size="sm"
                      disabled={classifyMutation.isPending}
                      onClick={() =>
                        classifyMutation.mutate({
                          recordId: ledgerActionTarget.record.id,
                          decision: ledgerActionTarget.decision,
                          category: ledgerCategory,
                          counterparty_name: ledgerCounterparty,
                          description: ledgerDescription,
                        })
                      }
                    >
                      {classifyMutation.isPending ? "Saving..." : "Confirm & Record in Ledger"}
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                  <div className="flex-1">
                    <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                      Reason (required)
                    </label>
                    <Input
                      value={ledgerReason}
                      onChange={(e) => setLedgerReason(e.target.value)}
                    />
                  </div>
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={classifyMutation.isPending || ledgerReason.trim().length < 3}
                    onClick={() =>
                      classifyMutation.mutate({
                        recordId: ledgerActionTarget.record.id,
                        decision: ledgerActionTarget.decision,
                        reason: ledgerReason.trim(),
                      })
                    }
                  >
                    {classifyMutation.isPending ? "Confirming..." : "Confirm Action"}
                  </Button>
                </div>
              )}
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 dark:bg-slate-900 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-3">Row</th>
                  <th className="px-4 py-3">Date / Val Date</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">UTR</th>
                  <th className="px-4 py-3">Amount</th>
                  <th className="px-4 py-3">Classification</th>
                  <th className="px-4 py-3">Match</th>
                  <th className="px-4 py-3">Ledger Status</th>
                  <th className="px-4 py-3">Review Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {filteredRecords.map((r) => {
                  const candidates = r.candidate_transaction_ids || [];
                  const pickedCandidate = ambiguousChoices[r.id] || candidates[0] || "";
                  const lStatus = r.ledger_status || "awaiting_review";
                  return (
                    <tr key={r.id}>
                      <td className="px-4 py-3 text-xs text-slate-500">{r.row_number}</td>
                      <td className="px-4 py-3 text-xs text-slate-500">
                        <div>{r.transaction_date ? formatISTDateTime(r.transaction_date) : "—"}</div>
                        {r.value_date && (
                          <div className="text-[11px] text-slate-400">
                            Val: {formatISTDateTime(r.value_date)}
                          </div>
                        )}
                      </td>
                      <td className="max-w-xs px-4 py-3 text-xs" title={r.description}>
                        <div className="truncate font-medium text-slate-900 dark:text-slate-100">
                          {r.description}
                        </div>
                        {r.match_reason && (
                          <div className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                            {r.match_reason}
                          </div>
                        )}
                        {r.matched_transaction_id && (
                          <Link
                            to={`/transactions/${r.matched_transaction_id}`}
                            className="mt-0.5 inline-block text-[11px] text-sky-600 hover:underline dark:text-sky-400"
                          >
                            View linked txn {r.matched_transaction_id.slice(0, 8)}...
                          </Link>
                        )}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs">{r.utr_reference || "—"}</td>
                      <td className="px-4 py-3 font-mono font-semibold tabular-nums">
                        {r.direction === "debit" ? "-" : "+"}
                        {formatINR(r.amount)}
                      </td>
                      <td className="px-4 py-3 text-xs capitalize">
                        {r.classification.replace(/_/g, " ")}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={r.match_status} />
                      </td>
                      <td className="px-4 py-3">
                        <div className="space-y-1">
                          <StatusBadge status={lStatus} />
                          {r.ledger_entry_id && (
                            <div>
                              <Link
                                to="/ledger"
                                className="text-[11px] text-sky-600 hover:underline dark:text-sky-400"
                              >
                                View in Ledger
                              </Link>
                            </div>
                          )}
                          {r.exclusion_reason && (
                            <div className="max-w-[160px] truncate text-[11px] text-slate-400" title={r.exclusion_reason}>
                              {r.exclusion_reason}
                            </div>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        {isReviewable(r.match_status) ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            {r.match_status === "ambiguous" && candidates.length > 0 && (
                              <Select
                                aria-label={`Select candidate transaction for row ${r.row_number}`}
                                className="h-8 w-36 text-xs"
                                value={pickedCandidate}
                                onChange={(e) =>
                                  setAmbiguousChoices((prev) => ({
                                    ...prev,
                                    [r.id]: e.target.value,
                                  }))
                                }
                              >
                                {candidates.map((cid) => (
                                  <option key={cid} value={cid}>
                                    Txn {cid.slice(0, 8)}...
                                  </option>
                                ))}
                              </Select>
                            )}
                            {r.matched_transaction_id ? (
                              <Button
                                size="sm"
                                onClick={() =>
                                  reviewMutation.mutate({
                                    recordId: r.id,
                                    action: "confirm_match",
                                  })
                                }
                              >
                                Confirm Match
                              </Button>
                            ) : r.match_status === "ambiguous" && pickedCandidate ? (
                              <Button
                                size="sm"
                                onClick={() =>
                                  reviewMutation.mutate({
                                    recordId: r.id,
                                    action: "confirm_match",
                                    matched_transaction_id: pickedCandidate,
                                  })
                                }
                              >
                                Link Selected
                              </Button>
                            ) : r.classification === "reversal" || r.classification === "refund" ? (
                              <Button
                                size="sm"
                                variant="danger"
                                onClick={() =>
                                  reviewMutation.mutate({
                                    recordId: r.id,
                                    action: "confirm_new",
                                    classification: r.classification,
                                  })
                                }
                              >
                                Record {r.classification}
                              </Button>
                            ) : r.direction === "credit" ? (
                              <Button
                                size="sm"
                                onClick={() =>
                                  reviewMutation.mutate({
                                    recordId: r.id,
                                    action: "confirm_new",
                                    classification: "customer_payment",
                                  })
                                }
                              >
                                Confirm Sale
                              </Button>
                            ) : null}
                            {r.direction === "credit" && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() =>
                                  reviewMutation.mutate({
                                    recordId: r.id,
                                    action: "mark_other_incoming",
                                    classification: "other_incoming",
                                  })
                                }
                              >
                                Non-Sale
                              </Button>
                            )}
                            {(r.match_status === "matched" ||
                              r.match_status === "suggested_match" ||
                              r.match_status === "ambiguous") && (
                              <Button
                                size="sm"
                                variant="danger"
                                onClick={() =>
                                  reviewMutation.mutate({
                                    recordId: r.id,
                                    action: "reject",
                                  })
                                }
                              >
                                Reject
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => openLedgerAction(r, "exclude")}
                            >
                              Exclude
                            </Button>
                            {r.direction === "debit" && lStatus === "awaiting_review" && (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => openLedgerAction(r, "approve_expense")}
                              >
                                Classify Expense
                              </Button>
                            )}
                            {r.direction === "credit" &&
                              !r.matched_transaction_id &&
                              lStatus === "awaiting_review" && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => openLedgerAction(r, "approve_income")}
                                >
                                  Classify Income
                                </Button>
                              )}
                          </div>
                        ) : r.match_status === "duplicate" && lStatus === "duplicate_skipped" ? (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => openLedgerAction(r, "resolve_duplicate")}
                          >
                            Resolve Duplicate
                          </Button>
                        ) : (
                          <span className="text-xs text-slate-400">
                            {r.match_status === "duplicate"
                              ? "Duplicate skipped"
                              : r.match_status === "rejected"
                                ? "Rejected"
                                : "Reviewed"}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
