import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, RefreshCw, Send, Trash2 } from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type {
  NotificationJob,
  NotificationPreference,
  NotificationRecipient,
} from "../../types/api";
import { formatISTDateTime } from "../../utils/format";
import { Button, Card, Input, StatusBadge } from "../../components/ui/Primitives";

export function NotificationsPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const [name, setName] = useState("");
  const [phone, setPhone] = useState("+91");
  const [waOptIn, setWaOptIn] = useState(false);

  const { data: gateway } = useQuery({
    queryKey: ["gateway-status"],
    queryFn: () =>
      apiRequest<{
        sms: { configured: boolean; provider: string };
        whatsapp: { configured: boolean; provider: string };
      }>("/notifications/gateway-status"),
    enabled: Boolean(store),
  });

  const { data: prefs } = useQuery({
    queryKey: ["notif-prefs"],
    queryFn: () => apiRequest<NotificationPreference>("/notifications/preferences"),
    enabled: Boolean(store),
  });

  const { data: recipients } = useQuery({
    queryKey: ["notif-recipients"],
    queryFn: () => apiRequest<NotificationRecipient[]>("/notifications/recipients"),
    enabled: Boolean(store),
  });

  const { data: jobs } = useQuery({
    queryKey: ["notif-jobs"],
    queryFn: () => apiRequest<NotificationJob[]>("/notifications/jobs"),
    enabled: Boolean(store),
  });

  const addRecipientMut = useMutation({
    mutationFn: () =>
      apiRequest("/notifications/recipients", {
        method: "POST",
        body: JSON.stringify({
          name,
          phone_e164: phone,
          channel_sms_enabled: true,
          channel_whatsapp_enabled: true,
          whatsapp_opted_in: waOptIn,
        }),
      }),
    onSuccess: () => {
      setName("");
      setPhone("+91");
      qc.invalidateQueries({ queryKey: ["notif-recipients"] });
      notify("Notification recipient added.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const deleteRecipientMut = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/notifications/recipients/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-recipients"] });
      notify("Recipient removed.");
    },
  });

  const togglePrefMut = useMutation({
    mutationFn: (patch: Partial<NotificationPreference>) =>
      apiRequest("/notifications/preferences", {
        method: "PATCH",
        body: JSON.stringify(patch),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-prefs"] });
      notify("Preferences updated.");
    },
  });

  const testMut = useMutation({
    mutationFn: ({
      recipientId,
      channel,
      simulateFailure,
    }: {
      recipientId: string;
      channel: "sms" | "whatsapp";
      simulateFailure: boolean;
    }) =>
      apiRequest("/notifications/test", {
        method: "POST",
        body: JSON.stringify({
          recipient_id: recipientId,
          channel,
          simulate_failure: simulateFailure,
        }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-jobs"] });
      notify("Test notification dispatched (check Delivery Logs).");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const retryMut = useMutation({
    mutationFn: (jobId: string) =>
      apiRequest(`/notifications/jobs/${jobId}/retry`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-jobs"] });
      notify("Retry attempted.");
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          SMS & WhatsApp Notifications
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          DLT-compliant SMS and official Meta WhatsApp Business Cloud API alerts. Demo records never trigger real messages.
        </p>
      </div>

      {/* Gateway Status */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="font-semibold">Indian DLT SMS Gateway</span>
            <StatusBadge status={gateway?.sms.configured ? "active" : "unconfigured"} />
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Configure SMS_API_URL, SMS_API_KEY, and SMS_DLT_ENTITY_ID in environment secrets to enable live SMS.
          </p>
        </Card>
        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="font-semibold">WhatsApp Business Cloud API</span>
            <StatusBadge status={gateway?.whatsapp.configured ? "active" : "unconfigured"} />
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Requires approved Meta templates, Phone Number ID, Access Token, and recipient opt-in.
          </p>
        </Card>
      </div>

      {/* Preferences */}
      {prefs && (
        <Card className="p-5">
          <h3 className="text-sm font-semibold">Alert Rules & Channels</h3>
          <div className="mt-4 grid grid-cols-1 gap-3 text-sm sm:grid-cols-3">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={prefs.sms_enabled}
                onChange={(e) => togglePrefMut.mutate({ sms_enabled: e.target.checked })}
              />
              <span>Enable SMS Channel</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={prefs.whatsapp_enabled}
                onChange={(e) => togglePrefMut.mutate({ whatsapp_enabled: e.target.checked })}
              />
              <span>Enable WhatsApp Channel</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={prefs.notify_on_confirmed}
                onChange={(e) => togglePrefMut.mutate({ notify_on_confirmed: e.target.checked })}
              />
              <span>Alert on Confirmed Payment</span>
            </label>
          </div>
        </Card>
      )}

      {/* Recipients */}
      <Card className="p-5 space-y-4">
        <h3 className="text-sm font-semibold">Recipient Phone Numbers</h3>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <Input placeholder="Recipient Name (e.g. Owner)" value={name} onChange={(e) => setName(e.target.value)} />
          <Input placeholder="+919876543210" value={phone} onChange={(e) => setPhone(e.target.value)} />
          <label className="flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              checked={waOptIn}
              onChange={(e) => setWaOptIn(e.target.checked)}
            />
            <span>WhatsApp Opted-In</span>
          </label>
          <Button onClick={() => addRecipientMut.mutate()} disabled={!name || !phone}>
            Add Recipient
          </Button>
        </div>

        <div className="divide-y divide-slate-200 dark:divide-slate-800">
          {recipients?.map((r) => (
            <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <div>
                <div className="font-medium">{r.name}</div>
                <div className="font-mono text-xs text-slate-500">
                  {r.phone_e164} · WA Opt-in: {r.whatsapp_opted_in ? "Yes" : "No"}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    testMut.mutate({ recipientId: r.id, channel: "sms", simulateFailure: false })
                  }
                >
                  <Send className="h-3.5 w-3.5" />
                  <span>Test SMS</span>
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    testMut.mutate({ recipientId: r.id, channel: "sms", simulateFailure: true })
                  }
                >
                  <span>Simulate Failure</span>
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label="Delete recipient"
                  onClick={() => deleteRecipientMut.mutate(r.id)}
                >
                  <Trash2 className="h-4 w-4 text-rose-500" />
                </Button>
              </div>
            </div>
          ))}
        </div>
      </Card>

      {/* Delivery Logs */}
      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-sm font-semibold">Delivery & Failure Tracking</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 uppercase text-slate-500 dark:bg-slate-900">
              <tr>
                <th className="px-4 py-3">Channel</th>
                <th className="px-4 py-3">Event</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Attempts</th>
                <th className="px-4 py-3">Error</th>
                <th className="px-4 py-3">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {jobs?.map((j) => (
                <tr key={j.id}>
                  <td className="px-4 py-3 uppercase font-medium">{j.channel}</td>
                  <td className="px-4 py-3">{j.event_type}</td>
                  <td className="px-4 py-3">
                    <StatusBadge status={j.status} />
                  </td>
                  <td className="px-4 py-3">
                    {j.attempt_count}/{j.max_attempts}
                  </td>
                  <td className="max-w-xs truncate px-4 py-3 text-rose-500">
                    {j.last_error || "—"}
                  </td>
                  <td className="px-4 py-3">
                    {(j.status === "retrying" || j.status === "failed") && (
                      <Button size="sm" variant="outline" onClick={() => retryMut.mutate(j.id)}>
                        <RefreshCw className="h-3 w-3" />
                        <span>Retry</span>
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
