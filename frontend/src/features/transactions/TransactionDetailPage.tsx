import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { apiRequest } from "../../services/api";
import { useToast } from "../../hooks/useToast";
import type { TransactionDetail } from "../../types/api";
import { formatINR, formatISTDateTime } from "../../utils/format";
import {
  Button,
  Card,
  Input,
  Skeleton,
  StatusBadge,
} from "../../components/ui/Primitives";

export function TransactionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { notify } = useToast();
  const qc = useQueryClient();
  const [utrInput, setUtrInput] = useState("");

  const { data: txn, isLoading } = useQuery({
    queryKey: ["transaction-detail", id],
    queryFn: () => apiRequest<TransactionDetail>(`/transactions/${id}`),
    enabled: Boolean(id),
  });

  const transitionMutation = useMutation({
    mutationFn: (newStatus: string) =>
      apiRequest(`/transactions/${id}/status`, {
        method: "PATCH",
        body: JSON.stringify({
          status: newStatus,
          external_utr: utrInput || undefined,
          reconciliation_status:
            newStatus === "confirmed" || newStatus === "settled"
              ? "manual_reviewed"
              : undefined,
        }),
      }),
    onSuccess: () => {
      notify("Transaction status updated.");
      qc.invalidateQueries({ queryKey: ["transaction-detail", id] });
      qc.invalidateQueries({ queryKey: ["transactions"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  if (isLoading) return <Skeleton className="h-64" />;
  if (!txn) return <div className="text-sm text-rose-500">Transaction not found.</div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Link to="/transactions">
          <Button variant="outline" size="sm">
            <ArrowLeft className="h-4 w-4" />
            <span>Back</span>
          </Button>
        </Link>
        <h2 className="font-mono text-xl font-bold text-slate-900 dark:text-white">
          {txn.internal_reference}
        </h2>
        <StatusBadge status={txn.status} />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="p-6 lg:col-span-2">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
            Payment Record
          </h3>
          <dl className="mt-4 grid grid-cols-1 gap-4 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs text-slate-500">Amount</dt>
              <dd className="mt-1 font-mono text-xl font-bold">{formatINR(txn.amount)}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Timestamp (IST)</dt>
              <dd className="mt-1">{formatISTDateTime(txn.transaction_timestamp)}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">External UTR</dt>
              <dd className="mt-1 font-mono">{txn.external_utr || "Not yet recorded"}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Evidence Source</dt>
              <dd className="mt-1 capitalize">{txn.evidence_source.replace(/_/g, " ")}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Payment Type</dt>
              <dd className="mt-1 capitalize">{txn.payment_type.replace(/_/g, " ")}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Reconciliation</dt>
              <dd className="mt-1 capitalize">{txn.reconciliation_status.replace(/_/g, " ")}</dd>
            </div>
          </dl>
          {txn.notes && (
            <div className="mt-4 rounded-lg bg-slate-100 p-3 text-xs text-slate-700 dark:bg-slate-800 dark:text-slate-300">
              {txn.notes}
            </div>
          )}
        </Card>

        <Card className="p-6">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
            Manual Verification Actions
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            Verify against your bank passbook/statement before confirming.
          </p>
          <div className="mt-4 space-y-3">
            <Input
              placeholder="Enter UTR / RRN (optional)"
              value={utrInput}
              onChange={(e) => setUtrInput(e.target.value)}
            />
            {(txn.status === "pending" || txn.status === "detected") && (
              <Button
                className="w-full"
                onClick={() => transitionMutation.mutate("confirmed")}
                disabled={transitionMutation.isPending}
              >
                Mark Confirmed
              </Button>
            )}
            {txn.status === "confirmed" && (
              <Button
                className="w-full"
                onClick={() => transitionMutation.mutate("settled")}
                disabled={transitionMutation.isPending}
              >
                Mark Settled
              </Button>
            )}
            {!["failed", "reversed", "refunded"].includes(txn.status) && (
              <Button
                variant="danger"
                className="w-full"
                onClick={() => transitionMutation.mutate("reversed")}
                disabled={transitionMutation.isPending}
              >
                Mark Reversed
              </Button>
            )}
          </div>
        </Card>
      </div>

      <Card className="p-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
          <ShieldCheck className="h-4 w-4 text-emerald-500" />
          <span>Immutable Evidence Trail</span>
        </div>
        <div className="mt-4 space-y-3">
          {txn.evidence_records.map((ev) => (
            <div
              key={ev.id}
              className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
            >
              <div className="flex items-center justify-between font-medium">
                <span>
                  {ev.evidence_type} · {ev.source_name}
                </span>
                <span className="text-slate-500">{formatISTDateTime(ev.recorded_at)}</span>
              </div>
              <pre className="mt-2 overflow-x-auto text-[11px] text-slate-500">
                {JSON.stringify(ev.payload_json, null, 2)}
              </pre>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
