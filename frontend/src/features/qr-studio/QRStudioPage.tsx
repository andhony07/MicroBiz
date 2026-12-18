import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link } from "react-router-dom";
import { AlertTriangle, Download, Pencil, QrCode, X } from "lucide-react";
import { apiDownloadBlob, apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type { QRConfiguration, QRValidation, ReceivingAccount } from "../../types/api";
import {
  Button,
  Card,
  EmptyState,
  Input,
  Select,
  StatusBadge,
} from "../../components/ui/Primitives";

const UPI_VPA_REGEX = /^[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z0-9]{2,32}$/;
const IFSC_REGEX = /^[A-Z]{4}0[A-Z0-9]{6}$/;

const editAccountSchema = z.object({
  account_label: z.string().trim().min(2, "Account label must be at least 2 characters").max(120),
  account_holder_name: z
    .string()
    .trim()
    .min(2, "Beneficiary name must be at least 2 characters")
    .max(150),
  upi_id: z
    .string()
    .trim()
    .regex(UPI_VPA_REGEX, "Invalid UPI ID format (expected handle@bank, e.g. name@okaxis)"),
  bank_name: z.string().trim().max(120).optional().or(z.literal("")),
  account_number_last4: z
    .string()
    .trim()
    .refine((v) => v === "" || (/^\d{4}$/.test(v)), "Must be exactly 4 digits")
    .optional()
    .or(z.literal("")),
  ifsc_code: z
    .string()
    .trim()
    .transform((v) => v.toUpperCase())
    .refine((v) => v === "" || IFSC_REGEX.test(v), "Invalid IFSC format (e.g. SBIN0001234)")
    .optional()
    .or(z.literal("")),
  merchant_category_code: z
    .string()
    .trim()
    .refine((v) => v === "" || /^\d{4}$/.test(v), "MCC must be a 4-digit bank-issued code")
    .optional()
    .or(z.literal("")),
  is_primary: z.boolean(),
});

type EditAccountForm = z.infer<typeof editAccountSchema>;

export function QRStudioPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const { data: accounts } = useQuery({
    queryKey: ["receiving-accounts"],
    queryFn: () => apiRequest<ReceivingAccount[]>("/stores/current/accounts"),
    enabled: Boolean(store),
  });

  const [showInactiveHistory, setShowInactiveHistory] = useState(false);

  const { data: savedConfigs } = useQuery({
    queryKey: ["qr-configs", showInactiveHistory],
    queryFn: () =>
      apiRequest<QRConfiguration[]>(
        `/qr/configs?include_inactive=${showInactiveHistory}`
      ),
    enabled: Boolean(store),
  });

  const [accountId, setAccountId] = useState("");
  const [isEditingAccount, setIsEditingAccount] = useState(false);
  const [editServerError, setEditServerError] = useState<string | null>(null);

  const [label, setLabel] = useState("Counter Main QR");
  const [qrMode, setQrMode] = useState<"static" | "fixed_amount">("static");
  const [fixedAmount, setFixedAmount] = useState("");
  const [note, setNote] = useState("Grocery Payment");
  const [brandColor, setBrandColor] = useState("#0F172A");
  const [includeLogo, setIncludeLogo] = useState(true);

  const [lastResult, setLastResult] = useState<{
    validation: QRValidation;
    config: QRConfiguration | null;
  } | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    if (accounts && accounts.length > 0) {
      const stillExists = accounts.some((a) => a.id === accountId);
      if (!accountId || !stillExists) {
        const primary = accounts.find((a) => a.is_primary) || accounts[0];
        setAccountId(primary.id);
      }
    }
  }, [accounts, accountId]);

  const selectedAccount = accounts?.find((a) => a.id === accountId) || null;

  const {
    register,
    handleSubmit,
    reset,
    watch,
    formState: { errors: editErrors, isDirty },
  } = useForm<EditAccountForm>({
    resolver: zodResolver(editAccountSchema),
  });

  const watchedHolder = watch("account_holder_name");
  const watchedUpi = watch("upi_id");

  const openEditPanel = () => {
    if (!selectedAccount) return;
    setEditServerError(null);
    reset({
      account_label: selectedAccount.account_label,
      account_holder_name: selectedAccount.account_holder_name,
      upi_id: selectedAccount.upi_id,
      bank_name: selectedAccount.bank_name || "",
      account_number_last4: selectedAccount.account_number_last4 || "",
      ifsc_code: selectedAccount.ifsc_code || "",
      merchant_category_code: selectedAccount.merchant_category_code || "",
      is_primary: selectedAccount.is_primary,
    });
    setIsEditingAccount(true);
  };

  const cancelEdit = () => {
    setIsEditingAccount(false);
    setEditServerError(null);
    reset();
  };

  const loadPreview = async (configId: string) => {
    try {
      const blob = await apiDownloadBlob(`/qr/${configId}/download?layout=qr_png`);
      setPreviewUrl((old) => {
        if (old) URL.revokeObjectURL(old);
        return URL.createObjectURL(blob);
      });
    } catch {
      // ignore
    }
  };

  const generateMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ validation: QRValidation; config: QRConfiguration | null }>("/qr/generate", {
        method: "POST",
        body: JSON.stringify({
          receiving_account_id: accountId,
          label,
          qr_mode: qrMode,
          fixed_amount: qrMode === "fixed_amount" ? Number(fixedAmount).toFixed(2) : null,
          transaction_note: note,
          include_logo: includeLogo,
          brand_color: brandColor,
          save_config: true,
        }),
      }),
    onSuccess: (res) => {
      setLastResult(res);
      qc.invalidateQueries({ queryKey: ["qr-configs"] });
      if (res.config) {
        loadPreview(res.config.id);
      }
      notify("Valid UPI QR generated.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const updateAccountMutation = useMutation({
    mutationFn: (formData: EditAccountForm) =>
      apiRequest<ReceivingAccount>(`/stores/current/accounts/${accountId}`, {
        method: "PATCH",
        body: JSON.stringify({
          account_label: formData.account_label,
          account_holder_name: formData.account_holder_name,
          upi_id: formData.upi_id,
          bank_name: formData.bank_name || "",
          account_number_last4: formData.account_number_last4 || "",
          ifsc_code: formData.ifsc_code || "",
          merchant_category_code: formData.merchant_category_code || null,
          is_primary: formData.is_primary,
        }),
      }),
    onSuccess: async (updated) => {
      await qc.invalidateQueries({ queryKey: ["receiving-accounts"] });
      await qc.invalidateQueries({ queryKey: ["qr-configs"] });
      setIsEditingAccount(false);
      setEditServerError(null);
      notify(
        updated.is_verified
          ? "Receiving account updated."
          : "Receiving account updated. Please re-verify before printing."
      );
      // Refresh or clear stale QR preview if one was visible
      if (lastResult) {
        generateMutation.mutate();
      } else {
        setPreviewUrl((old) => {
          if (old) URL.revokeObjectURL(old);
          return null;
        });
      }
    },
    onError: (err: Error) => {
      setEditServerError(err.message);
      notify(err.message, "error");
    },
  });

  const downloadLayout = async (configId: string, layout: "qr_png" | "a4_poster" | "counter_stand") => {
    try {
      const blob = await apiDownloadBlob(`/qr/${configId}/download?layout=${layout}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `paytrack-${layout}.png`;
      a.click();
      URL.revokeObjectURL(url);
      notify(`Downloaded ${layout.replace("_", " ")} PNG.`);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Download failed", "error");
    }
  };

  if (!accounts || accounts.length === 0) {
    return (
      <div className="space-y-6">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            QR Studio
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Generate standard NPCI UPI intent QR codes using only your verified receiving account details.
          </p>
        </div>
        <EmptyState
          title="No Receiving UPI Account Configured"
          description="Add and verify your receiving bank/UPI account (for example, your mother's bank account) in Store Profile before generating QR codes."
          action={
            <Link to="/settings/store">
              <Button>Configure Receiving Account</Button>
            </Link>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          QR Studio
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Generate standard NPCI UPI intent QR codes using only your verified receiving account details.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-6 space-y-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label htmlFor="receiving-account-select" className="block text-sm font-medium">
                Receiving Account
              </label>
              {selectedAccount && (
                <StatusBadge status={selectedAccount.is_verified ? "confirmed" : "pending"} />
              )}
            </div>

            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Select
                id="receiving-account-select"
                value={accountId}
                onChange={(e) => {
                  setAccountId(e.target.value);
                  setIsEditingAccount(false);
                  setLastResult(null);
                  setPreviewUrl((old) => {
                    if (old) URL.revokeObjectURL(old);
                    return null;
                  });
                }}
                className="flex-1"
              >
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.account_label} — {a.upi_id} ({a.account_holder_name})
                  </option>
                ))}
              </Select>
              <Button
                type="button"
                variant="outline"
                size="md"
                onClick={isEditingAccount ? cancelEdit : openEditPanel}
                disabled={!selectedAccount}
              >
                {isEditingAccount ? <X className="h-4 w-4" /> : <Pencil className="h-4 w-4" />}
                <span>{isEditingAccount ? "Close" : "Edit Account"}</span>
              </Button>
            </div>

            {selectedAccount && !selectedAccount.is_verified && !isEditingAccount && (
              <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-amber-700 dark:text-amber-300">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>
                  This receiving account is currently unverified. Confirm with a ₹1 test transfer and mark it verified in Store Profile.
                </span>
              </div>
            )}

            <div className="rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs text-slate-600 dark:border-slate-800 dark:bg-slate-900/50 dark:text-slate-300">
              Generating a QR displays payment instructions only — verify actual funds received in <strong>Bank Reconciliation</strong> using the receiving account holder&apos;s bank statement CSV, with explicit account-holder consent and bank-term compliance.
            </div>

            {isEditingAccount && selectedAccount && (
              <form
                onSubmit={handleSubmit((vals) => updateAccountMutation.mutate(vals))}
                className="mt-3 space-y-3 rounded-xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-950/60"
              >
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                    Edit Receiving Account
                  </h3>
                  <span className="text-[11px] text-slate-500">
                    Never enter UPI PINs or bank passwords
                  </span>
                </div>

                {editServerError && (
                  <div
                    role="alert"
                    className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-400"
                  >
                    {editServerError}
                  </div>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <label htmlFor="edit-account-label" className="block text-xs font-medium">
                      Account Label
                    </label>
                    <Input id="edit-account-label" {...register("account_label")} />
                    {editErrors.account_label && (
                      <p className="text-[11px] text-rose-500">{editErrors.account_label.message}</p>
                    )}
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="edit-holder-name" className="block text-xs font-medium">
                      Beneficiary Name
                    </label>
                    <Input id="edit-holder-name" {...register("account_holder_name")} />
                    {editErrors.account_holder_name && (
                      <p className="text-[11px] text-rose-500">
                        {editErrors.account_holder_name.message}
                      </p>
                    )}
                  </div>
                  <div className="space-y-1 sm:col-span-2">
                    <label htmlFor="edit-upi-id" className="block text-xs font-medium">
                      UPI ID (VPA)
                    </label>
                    <Input id="edit-upi-id" className="font-mono" {...register("upi_id")} />
                    {editErrors.upi_id && (
                      <p className="text-[11px] text-rose-500">{editErrors.upi_id.message}</p>
                    )}
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="edit-bank-name" className="block text-xs font-medium">
                      Bank Name
                    </label>
                    <Input id="edit-bank-name" {...register("bank_name")} />
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="edit-last4" className="block text-xs font-medium">
                      Account Last 4 Digits
                    </label>
                    <Input id="edit-last4" maxLength={4} {...register("account_number_last4")} />
                    {editErrors.account_number_last4 && (
                      <p className="text-[11px] text-rose-500">
                        {editErrors.account_number_last4.message}
                      </p>
                    )}
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="edit-ifsc" className="block text-xs font-medium">
                      IFSC Code
                    </label>
                    <Input id="edit-ifsc" className="font-mono uppercase" {...register("ifsc_code")} />
                    {editErrors.ifsc_code && (
                      <p className="text-[11px] text-rose-500">{editErrors.ifsc_code.message}</p>
                    )}
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="edit-mcc" className="block text-xs font-medium">
                      MCC (Bank-issued only)
                    </label>
                    <Input id="edit-mcc" maxLength={4} {...register("merchant_category_code")} />
                    {editErrors.merchant_category_code && (
                      <p className="text-[11px] text-rose-500">
                        {editErrors.merchant_category_code.message}
                      </p>
                    )}
                  </div>
                </div>

                <label className="flex items-center gap-2 text-xs">
                  <input type="checkbox" {...register("is_primary")} />
                  <span>Set as primary receiving account</span>
                </label>

                <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs dark:border-slate-800 dark:bg-slate-900">
                  <div className="font-medium text-slate-800 dark:text-slate-200">
                    Beneficiary Preview: {watchedHolder || "—"} ·{" "}
                    <span className="font-mono">{watchedUpi || "—"}</span>
                  </div>
                  <div className="mt-0.5 text-[11px] text-amber-600 dark:text-amber-400">
                    Changing UPI ID or beneficiary details resets verification status and requires re-verification.
                  </div>
                </div>

                <div className="flex justify-end gap-2">
                  <Button type="button" variant="outline" size="sm" onClick={cancelEdit}>
                    Cancel
                  </Button>
                  <Button
                    type="submit"
                    size="sm"
                    disabled={!isDirty || updateAccountMutation.isPending}
                  >
                    {updateAccountMutation.isPending ? "Saving..." : "Save Changes"}
                  </Button>
                </div>
              </form>
            )}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="block text-sm font-medium">QR Label</label>
              <Input value={label} onChange={(e) => setLabel(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <label className="block text-sm font-medium">QR Mode</label>
              <Select
                value={qrMode}
                onChange={(e) => setQrMode(e.target.value as "static" | "fixed_amount")}
              >
                <option value="static">Static (Customer enters amount)</option>
                <option value="fixed_amount">Fixed Amount (INR)</option>
              </Select>
            </div>
          </div>

          {qrMode === "fixed_amount" && (
            <div className="space-y-1.5">
              <label className="block text-sm font-medium">Fixed Amount (INR)</label>
              <Input
                type="number"
                step="0.01"
                placeholder="e.g. 250.00"
                value={fixedAmount}
                onChange={(e) => setFixedAmount(e.target.value)}
              />
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="block text-sm font-medium">Transaction Note</label>
              <Input value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <label className="block text-sm font-medium">Brand Color</label>
              <Input
                type="color"
                value={brandColor}
                onChange={(e) => setBrandColor(e.target.value)}
                className="h-10 p-1"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={includeLogo}
              onChange={(e) => setIncludeLogo(e.target.checked)}
            />
            <span>Embed store logo (uses High Error Correction)</span>
          </label>

          <Button
            className="w-full"
            onClick={() => generateMutation.mutate()}
            disabled={generateMutation.isPending || !accountId}
          >
            <QrCode className="h-4 w-4" />
            <span>{generateMutation.isPending ? "Generating..." : "Generate & Validate QR"}</span>
          </Button>
        </Card>

        {/* Preview & Warnings */}
        <Card className="flex flex-col items-center justify-center p-6 text-center">
          {previewUrl && lastResult?.config ? (
            <>
              <img
                src={previewUrl}
                alt="Generated UPI QR Code"
                className="h-60 w-60 rounded-xl border border-slate-200 bg-white p-2 shadow-sm"
              />
              <div className="mt-4 text-sm font-semibold text-slate-900 dark:text-white">
                {lastResult.validation.beneficiary_name} · {lastResult.validation.receiving_upi_id}
              </div>
              <div className="mt-1 break-all font-mono text-[11px] text-slate-500">
                {lastResult.validation.upi_uri}
              </div>

              {lastResult.validation.warnings.length > 0 && (
                <div className="mt-4 w-full space-y-1 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-left text-xs text-amber-700 dark:text-amber-300">
                  {lastResult.validation.warnings.map((w, idx) => (
                    <div key={idx} className="flex items-start gap-2">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              <div className="mt-5 flex flex-wrap justify-center gap-2">
                <Button
                  size="sm"
                  onClick={() => downloadLayout(lastResult.config!.id, "qr_png")}
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>PNG</span>
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => downloadLayout(lastResult.config!.id, "a4_poster")}
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>A4 Poster</span>
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => downloadLayout(lastResult.config!.id, "counter_stand")}
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Counter Stand</span>
                </Button>
              </div>
            </>
          ) : (
            <EmptyState
              title="QR Preview"
              description="Configure your receiving account and click Generate & Validate QR to preview and download printable layouts."
            />
          )}
        </Card>
      </div>

      {/* Saved Configs */}
      {(savedConfigs && savedConfigs.length > 0) || showInactiveHistory ? (
        <Card className="p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                Saved QR Configurations
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Invalidated QRs remain in history for audit traceability and cannot be downloaded or presented as active.
              </p>
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
              <input
                type="checkbox"
                checked={showInactiveHistory}
                onChange={(e) => setShowInactiveHistory(e.target.checked)}
                className="rounded border-slate-300 text-sky-600"
              />
              <span>Show Inactive History</span>
            </label>
          </div>
          {!savedConfigs || savedConfigs.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">No saved QR configurations found.</p>
          ) : (
            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
              {savedConfigs.slice(0, 9).map((cfg) => (
                <div
                  key={cfg.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 font-semibold">
                      <span className="truncate">{cfg.label}</span>
                      {!cfg.is_active && (
                        <span className="rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-medium text-rose-600 dark:text-rose-400">
                          Inactive
                        </span>
                      )}
                    </div>
                    <div className="text-slate-500">
                      {cfg.qr_mode === "fixed_amount" ? `Fixed ₹${cfg.fixed_amount}` : "Static QR"}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!cfg.is_active}
                    title={
                      cfg.is_active
                        ? "Download printable counter stand"
                        : "Inactive QR invalidated after account edit"
                    }
                    onClick={() => downloadLayout(cfg.id, "counter_stand")}
                  >
                    {cfg.is_active ? "Stand" : "Locked"}
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Card>
      ) : null}
    </div>
  );
}
