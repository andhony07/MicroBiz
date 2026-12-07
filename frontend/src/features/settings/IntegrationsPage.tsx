import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type { PaymentProvider } from "../../types/api";
import { Button, Card, Input, StatusBadge } from "../../components/ui/Primitives";

export function IntegrationsPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const [apiUrl, setApiUrl] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");

  const { data: providers } = useQuery({
    queryKey: ["providers"],
    queryFn: () => apiRequest<PaymentProvider[]>("/providers"),
    enabled: Boolean(store),
  });

  const configureBankMut = useMutation({
    mutationFn: () =>
      apiRequest("/providers/configure", {
        method: "PUT",
        body: JSON.stringify({
          provider_code: "bank_api",
          status: "active",
          config_metadata: { api_base_url: apiUrl },
          secrets: {
            client_id: clientId,
            client_secret: clientSecret,
            webhook_secret: webhookSecret,
          },
        }),
      }),
    onSuccess: () => {
      setClientSecret("");
      setWebhookSecret("");
      qc.invalidateQueries({ queryKey: ["providers"] });
      notify("Official Bank API configuration encrypted and saved.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Payment Integration Settings
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          PayTrack only uses official APIs and bank statement CSV imports. Scraping or storing UPI PINs is strictly prohibited.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {providers?.map((p) => (
          <Card key={p.id} className="p-5">
            <div className="flex items-center justify-between">
              <div className="font-semibold">{p.display_name}</div>
              <StatusBadge status={p.status} />
            </div>
            <div className="mt-2 text-xs text-slate-500">
              Code: <span className="font-mono">{p.provider_code}</span>
            </div>
            {p.configured_keys.length > 0 && (
              <div className="mt-2 text-xs text-emerald-500">
                Encrypted secrets: {p.configured_keys.join(", ")}
              </div>
            )}
          </Card>
        ))}
      </div>

      <Card className="p-6 space-y-4">
        <h3 className="text-sm font-semibold">Configure Official Bank / Aggregator API</h3>
        <p className="text-xs text-slate-500">
          Secrets are encrypted at rest with Fernet and never returned in API responses. Leave unconfigured if using Bank Statement CSV Reconciliation.
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Input placeholder="Official API Base URL" value={apiUrl} onChange={(e) => setApiUrl(e.target.value)} />
          <Input placeholder="Client ID" value={clientId} onChange={(e) => setClientId(e.target.value)} />
          <Input type="password" placeholder="Client Secret" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} />
          <Input type="password" placeholder="Webhook Signing Secret" value={webhookSecret} onChange={(e) => setWebhookSecret(e.target.value)} />
        </div>
        <Button
          onClick={() => configureBankMut.mutate()}
          disabled={!apiUrl || !webhookSecret || configureBankMut.isPending}
        >
          Save Encrypted Credentials
        </Button>
      </Card>
    </div>
  );
}
