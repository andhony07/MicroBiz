import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Plus } from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type { ReceivingAccount } from "../../types/api";
import { Button, Card, Input, StatusBadge } from "../../components/ui/Primitives";

export function StoreProfilePage() {
  const { store, refreshStore } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const [storeName, setStoreName] = useState(store?.name || "Sri Lakshmi Kirana Store");
  const [address, setAddress] = useState(store?.address || "");
  const [demoEnabled, setDemoEnabled] = useState(store?.demo_mode_enabled ?? true);

  const [accLabel, setAccLabel] = useState("Mother's Primary Bank Account");
  const [holderName, setHolderName] = useState("");
  const [upiId, setUpiId] = useState("");
  const [bankName, setBankName] = useState("");
  const [last4, setLast4] = useState("");
  const [ifsc, setIfsc] = useState("");
  const [mcc, setMcc] = useState("");

  useEffect(() => {
    if (store) {
      setStoreName(store.name);
      setAddress(store.address || "");
      setDemoEnabled(store.demo_mode_enabled);
    }
  }, [store]);

  const { data: accounts } = useQuery({
    queryKey: ["receiving-accounts"],
    queryFn: () => apiRequest<ReceivingAccount[]>("/stores/current/accounts"),
    enabled: Boolean(store),
  });

  const saveStoreMut = useMutation({
    mutationFn: () =>
      apiRequest("/stores/current", {
        method: store ? "PATCH" : "POST",
        body: JSON.stringify({
          name: storeName,
          address: address || null,
          demo_mode_enabled: demoEnabled,
        }),
      }),
    onSuccess: async () => {
      await refreshStore();
      notify("Store profile saved.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const addAccountMut = useMutation({
    mutationFn: () =>
      apiRequest("/stores/current/accounts", {
        method: "POST",
        body: JSON.stringify({
          account_label: accLabel,
          account_holder_name: holderName,
          upi_id: upiId,
          bank_name: bankName,
          account_number_last4: last4,
          ifsc_code: ifsc,
          merchant_category_code: mcc || null,
          is_primary: !accounts || accounts.length === 0,
        }),
      }),
    onSuccess: () => {
      setHolderName("");
      setUpiId("");
      setBankName("");
      setLast4("");
      setIfsc("");
      setMcc("");
      qc.invalidateQueries({ queryKey: ["receiving-accounts"] });
      notify("Receiving account added.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const verifyAccountMut = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/stores/current/accounts/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_verified: true }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["receiving-accounts"] });
      notify("Receiving account marked verified.");
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Store Profile & Receiving Accounts
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Configure your store details and the owner-verified receiving bank/UPI account (e.g., mother's account).
        </p>
      </div>

      <Card className="p-6 space-y-4">
        <h3 className="text-sm font-semibold">Store Details</h3>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label className="block text-xs font-medium">Store Name</label>
            <Input value={storeName} onChange={(e) => setStoreName(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <label className="block text-xs font-medium">Address</label>
            <Input value={address} onChange={(e) => setAddress(e.target.value)} />
          </div>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={demoEnabled}
            onChange={(e) => setDemoEnabled(e.target.checked)}
          />
          <span>Enable Demonstration Mode (for synthetic testing)</span>
        </label>
        <Button onClick={() => saveStoreMut.mutate()} disabled={saveStoreMut.isPending}>
          {store ? "Save Store Profile" : "Create Store Profile"}
        </Button>
      </Card>

      {store && (
        <Card className="p-6 space-y-4">
          <h3 className="text-sm font-semibold">Add Receiving Bank / UPI Account</h3>
          <p className="text-xs text-slate-500">
            PayTrack never fabricates UPI IDs or stores UPI PINs/passwords. Enter the exact verified UPI ID linked to the receiving bank account.
          </p>
          <div className="rounded-lg border border-sky-500/25 bg-sky-500/5 px-3 py-2 text-xs text-slate-600 dark:text-slate-300">
            <strong>Operational Prerequisite:</strong> If the receiving bank account belongs to another family member (for example, the owner&apos;s mother), confirm explicit account-holder consent and ensure the bank&apos;s account terms allow store collections. Reconcile credits using that account&apos;s bank statement CSV.
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Input placeholder="Account Label" value={accLabel} onChange={(e) => setAccLabel(e.target.value)} />
            <Input placeholder="Verified Beneficiary Name" value={holderName} onChange={(e) => setHolderName(e.target.value)} />
            <Input placeholder="UPI ID (e.g. name@okaxis)" value={upiId} onChange={(e) => setUpiId(e.target.value)} />
            <Input placeholder="Bank Name" value={bankName} onChange={(e) => setBankName(e.target.value)} />
            <Input placeholder="Last 4 Digits" maxLength={4} value={last4} onChange={(e) => setLast4(e.target.value)} />
            <Input placeholder="IFSC Code (optional)" value={ifsc} onChange={(e) => setIfsc(e.target.value)} />
          </div>
          <Button
            onClick={() => addAccountMut.mutate()}
            disabled={!holderName || !upiId || addAccountMut.isPending}
          >
            <Plus className="h-4 w-4" />
            <span>Add Receiving Account</span>
          </Button>

          <div className="mt-4 divide-y divide-slate-200 dark:divide-slate-800">
            {accounts?.map((acc) => (
              <div key={acc.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div>
                  <div className="font-semibold">
                    {acc.account_label} · <span className="font-mono text-sky-500">{acc.upi_id}</span>
                  </div>
                  <div className="text-xs text-slate-500">
                    Beneficiary: {acc.account_holder_name} · {acc.bank_name} ({acc.account_number_last4 || "****"})
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={acc.is_verified ? "confirmed" : "pending"} />
                  {!acc.is_verified && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => verifyAccountMut.mutate(acc.id)}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>Mark Verified</span>
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
