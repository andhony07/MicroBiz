import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type { ReconciliationBatch, ReconciliationRecord } from "../../types/api";
import { formatINR } from "../../utils/format";
import { Button, Card, EmptyState, StatusBadge } from "../../components/ui/Primitives";

export function ReconciliationPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);

  const { data: batches } = useQuery({
    queryKey: ["recon-batches"],
    queryFn: () => apiRequest<ReconciliationBatch[]>("/reconciliation/batches"),
    enabled: Boolean(store),
  });

  const activeBatchId = selectedBatchId || batches?.[0]?.id || null;

  const { data: records } = useQuery({
    queryKey: ["recon-records", activeBatchId],
    queryFn: () =>
      apiRequest<ReconciliationRecord[]>(`/reconciliation/batches/${activeBatchId}/records`),
    enabled: Boolean(activeBatchId),
  });

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error("Select a CSV statement file first");
      const form = new FormData();
      form.append("file", file);
      return apiRequest<ReconciliationBatch>("/reconciliation/import", {
        method: "POST",
        body: form,
      });
    },
    onSuccess: (batch) => {
      setSelectedBatchId(batch.id);
      setFile(null);
      qc.invalidateQueries({ queryKey: ["recon-batches"] });
      notify(`Imported ${batch.total_rows} rows (${batch.matched_count} auto-matched).`);
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const reviewMutation = useMutation({
    mutationFn: ({
      recordId,
      action,
      classification,
    }: {
      recordId: string;
      action: string;
      classification?: string;
    }) =>
      apiRequest(`/reconciliation/batches/${activeBatchId}/records/${recordId}/review`, {
        method: "POST",
        body: JSON.stringify({ action, classification }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recon-records", activeBatchId] });
      qc.invalidateQueries({ queryKey: ["transactions"] });
      qc.invalidateQueries({ queryKey: ["analytics-overview"] });
      notify("Reconciliation row reviewed.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Bank Statement Reconciliation
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Upload bank statement CSVs to match UTRs, isolate non-customer transfers, and confirm verified revenue safely.
        </p>
      </div>

      <Card className="p-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <input
              type="file"
              accept=".csv"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="text-sm text-slate-600 dark:text-slate-300"
            />
          </div>
          <Button
            onClick={() => uploadMutation.mutate()}
            disabled={!file || uploadMutation.isPending}
          >
            <Upload className="h-4 w-4" />
            <span>{uploadMutation.isPending ? "Importing..." : "Upload & Reconcile CSV"}</span>
          </Button>
        </div>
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

      {!records || records.length === 0 ? (
        <EmptyState
          title="No statement records selected"
          description="Upload a bank statement CSV above to preview and reconcile incoming UPI credits."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 dark:bg-slate-900 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-3">Row</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">UTR</th>
                  <th className="px-4 py-3">Amount</th>
                  <th className="px-4 py-3">Classification</th>
                  <th className="px-4 py-3">Match</th>
                  <th className="px-4 py-3">Review Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {records.map((r) => (
                  <tr key={r.id}>
                    <td className="px-4 py-3 text-xs text-slate-500">{r.row_number}</td>
                    <td className="max-w-xs truncate px-4 py-3 text-xs" title={r.description}>
                      {r.description}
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
                      {r.match_status === "unmatched" || r.match_status === "suggested_match" ? (
                        <div className="flex flex-wrap gap-1.5">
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
                          ) : (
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
                          )}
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
                        </div>
                      ) : (
                        <span className="text-xs text-slate-400">Reviewed</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
