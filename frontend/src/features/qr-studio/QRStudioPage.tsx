import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { AlertTriangle, Download, QrCode } from "lucide-react";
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
} from "../../components/ui/Primitives";

export function QRStudioPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const { data: accounts } = useQuery({
    queryKey: ["receiving-accounts"],
    queryFn: () => apiRequest<ReceivingAccount[]>("/stores/current/accounts"),
    enabled: Boolean(store),
  });

  const { data: savedConfigs } = useQuery({
    queryKey: ["qr-configs"],
    queryFn: () => apiRequest<QRConfiguration[]>("/qr/configs"),
    enabled: Boolean(store),
  });

  const [accountId, setAccountId] = useState("");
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
    if (accounts && accounts.length > 0 && !accountId) {
      const primary = accounts.find((a) => a.is_primary) || accounts[0];
      setAccountId(primary.id);
    }
  }, [accounts, accountId]);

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
          <div className="space-y-1.5">
            <label className="block text-sm font-medium">Receiving Account</label>
            <Select value={accountId} onChange={(e) => setAccountId(e.target.value)}>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.account_label} — {a.upi_id} ({a.account_holder_name})
                </option>
              ))}
            </Select>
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
      {savedConfigs && savedConfigs.length > 0 && (
        <Card className="p-5">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
            Saved QR Configurations
          </h3>
          <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
            {savedConfigs.slice(0, 6).map((cfg) => (
              <div
                key={cfg.id}
                className="flex items-center justify-between rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
              >
                <div>
                  <div className="font-semibold">{cfg.label}</div>
                  <div className="text-slate-500">
                    {cfg.qr_mode === "fixed_amount" ? `Fixed ₹${cfg.fixed_amount}` : "Static QR"}
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => downloadLayout(cfg.id, "counter_stand")}
                >
                  Stand
                </Button>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
