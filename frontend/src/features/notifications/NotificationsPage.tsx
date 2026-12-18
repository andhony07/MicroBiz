import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  Bell,
  CheckCircle2,
  ExternalLink,
  RefreshCw,
  Send,
  Smartphone,
  Trash2,
} from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type {
  NotificationJob,
  NotificationOutboxEventItem,
  NotificationPreference,
  NotificationRecipient,
  PushSubscriptionItem,
} from "../../types/api";
import { StoreMessagingCard } from "./StoreMessagingCard";
import { formatINR, formatISTDateTime } from "../../utils/format";
import {
  Button,
  Card,
  EmptyState,
  Input,
  StatusBadge,
} from "../../components/ui/Primitives";

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

export function NotificationsPage() {
  const { store } = useAuth();
  const { notify } = useToast();
  const qc = useQueryClient();

  const [name, setName] = useState("");
  const [phone, setPhone] = useState("+91");
  const [waOptIn, setWaOptIn] = useState(false);
  const [deviceLabel, setDeviceLabel] = useState("Owner Browser");
  const [pushLoading, setPushLoading] = useState(false);
  const [permissionState, setPermissionState] = useState<string>(() =>
    typeof window !== "undefined" && "Notification" in window
      ? window.Notification.permission
      : "unsupported"
  );

  const { data: gateway } = useQuery({
    queryKey: ["gateway-status"],
    queryFn: () =>
      apiRequest<{
        push: { configured: boolean; provider: string; vapid_public_key?: string | null };
        fcm?: { configured: boolean; enabled: boolean; provider: string; vapid_public_key?: string | null };
        sms: { configured: boolean; status?: string; provider: string; reason?: string | null };
        whatsapp: { configured: boolean; status?: string; provider: string; reason?: string | null };
        celery?: { enabled: boolean; mode: string };
      }>("/notifications/gateway-status"),
    enabled: Boolean(store),
  });

  const { data: prefs } = useQuery({
    queryKey: ["notif-prefs"],
    queryFn: () => apiRequest<NotificationPreference>("/notifications/preferences"),
    enabled: Boolean(store),
  });

  const { data: pushSubs } = useQuery({
    queryKey: ["push-subscriptions"],
    queryFn: () => apiRequest<PushSubscriptionItem[]>("/notifications/push-subscriptions"),
    enabled: Boolean(store),
  });

  const { data: outboxEvents } = useQuery({
    queryKey: ["notif-events"],
    queryFn: () => apiRequest<NotificationOutboxEventItem[]>("/notifications/events"),
    enabled: Boolean(store),
    refetchOnMount: "always",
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
    refetchOnMount: "always",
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
    onError: (e: Error) => notify(e.message, "error"),
  });

  const removePushMut = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/notifications/push-subscriptions/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["push-subscriptions"] });
      notify("Push device removed.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const ackEventMut = useMutation({
    mutationFn: (eventId: string) =>
      apiRequest(`/notifications/events/${eventId}/ack`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-events"] });
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const togglePrefMut = useMutation({
    mutationFn: (patch: Partial<NotificationPreference>) =>
      apiRequest<NotificationPreference>("/notifications/preferences", {
        method: "PATCH",
        body: JSON.stringify(patch),
      }),
    onMutate: (patch) => {
      void qc.cancelQueries({ queryKey: ["notif-prefs"] });
      const prev = qc.getQueryData<NotificationPreference>(["notif-prefs"]);
      if (prev) {
        qc.setQueryData(["notif-prefs"], { ...prev, ...patch });
      }
      return { prev };
    },
    onError: (e: Error, _vars, ctx) => {
      if (ctx?.prev) {
        qc.setQueryData(["notif-prefs"], ctx.prev);
      }
      notify(e.message, "error");
    },
    onSuccess: (updated) => {
      qc.setQueryData(["notif-prefs"], updated);
      notify("Preferences updated.");
    },
  });

  const testMut = useMutation({
    mutationFn: ({
      recipientId,
      pushSubscriptionId,
      channel,
      simulateFailure,
    }: {
      recipientId?: string;
      pushSubscriptionId?: string;
      channel: "sms" | "whatsapp" | "push";
      simulateFailure: boolean;
    }) =>
      apiRequest("/notifications/test", {
        method: "POST",
        body: JSON.stringify({
          recipient_id: recipientId || null,
          push_subscription_id: pushSubscriptionId || null,
          channel,
          simulate_failure: simulateFailure,
        }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-jobs"] });
      notify("Test notification dispatched (check Delivery History below).");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const retryMut = useMutation({
    mutationFn: ({ jobId, confirmUncertain }: { jobId: string; confirmUncertain?: boolean }) =>
      apiRequest(
        `/notifications/jobs/${jobId}/retry${confirmUncertain ? "?confirm_uncertain=true" : ""}`,
        { method: "POST" }
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-jobs"] });
      notify("Retry attempted.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const resolveMut = useMutation({
    mutationFn: ({ jobId, resolution }: { jobId: string; resolution: "sent" | "cancelled" }) =>
      apiRequest(`/notifications/jobs/${jobId}/resolve?resolution=${resolution}`, {
        method: "POST",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notif-jobs"] });
      notify("Delivery uncertainty resolved.");
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const handleEnableBrowserPush = async () => {
    if (typeof window === "undefined" || !("Notification" in window) || !("serviceWorker" in navigator)) {
      notify("This browser does not support Web Push notifications.", "error");
      return;
    }
    const vapidKey = gateway?.push?.vapid_public_key;
    if (!gateway?.push?.configured || !vapidKey) {
      notify("VAPID keys are not configured on the server.", "error");
      return;
    }

    setPushLoading(true);
    try {
      const perm = await window.Notification.requestPermission();
      setPermissionState(perm);
      if (perm !== "granted") {
        notify(
          perm === "denied"
            ? "Browser notification permission was denied. Enable notifications in browser site settings."
            : "Notification permission was dismissed.",
          "error"
        );
        return;
      }

      const reg = await navigator.serviceWorker.register("/sw.js");
      await navigator.serviceWorker.ready;
      const appKey = urlBase64ToUint8Array(vapidKey);
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: appKey.buffer as ArrayBuffer,
      });
      const json = sub.toJSON();
      if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) {
        throw new Error("Browser returned incomplete push subscription keys");
      }

      await apiRequest("/notifications/push-subscriptions", {
        method: "POST",
        body: JSON.stringify({
          endpoint: json.endpoint,
          p256dh_key: json.keys.p256dh,
          auth_secret: json.keys.auth,
          device_label: deviceLabel.trim() || "Owner Browser",
          user_agent: navigator.userAgent.slice(0, 250),
        }),
      });
      if (prefs && !prefs.push_enabled) {
        await apiRequest("/notifications/preferences", {
          method: "PATCH",
          body: JSON.stringify({ push_enabled: true }),
        });
        qc.invalidateQueries({ queryKey: ["notif-prefs"] });
      }
      qc.invalidateQueries({ queryKey: ["push-subscriptions"] });
      notify("Browser push device registered.");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to enable browser push", "error");
    } finally {
      setPushLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Verified Payment Notifications
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Owner alerts fire only after explicit payment verification (such as bank statement CSV confirmation). CSV preview, raw uploads, or demo records never notify.
        </p>
      </div>

      {/* Gateway & Channel Status */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="p-5 space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-semibold">Browser Web Push (VAPID)</span>
            <StatusBadge status={gateway?.push?.configured ? "active" : "unconfigured"} />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Standard W3C Web Push (HTTPS required in production; localhost allowed for local dev). Permission is requested only when you click below.
          </p>
          <div className="text-[11px] text-slate-500">
            Browser Permission: <strong className="capitalize">{permissionState}</strong>
          </div>
        </Card>

        <Card className="p-5 space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-semibold">WhatsApp Business Cloud API</span>
            <StatusBadge status={gateway?.whatsapp.configured ? "active" : "unconfigured"} />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {gateway?.whatsapp.reason ||
              "Optional official Meta Graph API channel. Requires approved templates, Phone Number ID, Access Token, and recipient opt-in."}
          </p>
        </Card>

        <Card className="p-5 space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-semibold">Indian DLT SMS Gateway</span>
            <StatusBadge status={gateway?.sms.configured ? "active" : "unconfigured"} />
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            {gateway?.sms.reason ||
              "Optional TRAI DLT-compliant SMS adapter. Live SMS incurs provider/DLT per-message charges."}
          </p>
        </Card>
      </div>

      {gateway?.celery && !gateway.celery.enabled && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-300">
          Background Worker (Celery) is deferred in this $0 deployment (<code>CELERY_ENABLED=false</code>). Outbound notification jobs are safely queued in PostgreSQL for manual or on-demand dispatch.
        </div>
      )}

      <StoreMessagingCard />

      {/* Preferences */}
      {prefs && (
        <Card className="p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold">Owner Alert Rules & Channel Toggles</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              External channels remain disabled by default until credentials are configured and explicitly enabled. Delivery failure never alters confirmed transactions.
            </p>
          </div>
          <div className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={prefs.push_enabled}
                onChange={(e) => togglePrefMut.mutate({ push_enabled: e.target.checked })}
              />
              <span>Enable Browser Push Channel</span>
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
                checked={prefs.sms_enabled}
                onChange={(e) => togglePrefMut.mutate({ sms_enabled: e.target.checked })}
              />
              <span>Enable SMS Channel</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={prefs.notify_on_confirmed}
                onChange={(e) => togglePrefMut.mutate({ notify_on_confirmed: e.target.checked })}
              />
              <span>Alert on Verified Payment (`payment.confirmed`)</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={prefs.notify_on_failed_reversal}
                onChange={(e) => togglePrefMut.mutate({ notify_on_failed_reversal: e.target.checked })}
              />
              <span>Alert on Failed / Reversed / Refunded</span>
            </label>
          </div>
        </Card>
      )}

      {/* Browser Web Push Registration */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">Owner Browser Push Devices</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Private VAPID keys never leave the backend. Subscriptions belong strictly to your owner account and store.
            </p>
          </div>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <Input
            className="sm:max-w-xs"
            placeholder="Device Label (e.g. Counter Tablet)"
            value={deviceLabel}
            onChange={(e) => setDeviceLabel(e.target.value)}
          />
          <Button
            onClick={handleEnableBrowserPush}
            disabled={pushLoading || !gateway?.push?.configured}
          >
            <Bell className="h-4 w-4" />
            <span>
              {pushLoading
                ? "Registering..."
                : gateway?.push?.configured
                  ? "Request Push Permission & Register Device"
                  : "Push Unavailable (VAPID Keys Unconfigured)"}
            </span>
          </Button>
        </div>

        {permissionState === "denied" && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
            Browser notifications are currently blocked for this origin. Update site permissions in browser settings and retry. In-app verified alerts below remain active.
          </div>
        )}

        {pushSubs && pushSubs.length > 0 ? (
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {pushSubs.map((s) => (
              <div key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div>
                  <div className="flex items-center gap-2 font-medium">
                    <Smartphone className="h-4 w-4 text-sky-500" />
                    <span>{s.device_label}</span>
                    <StatusBadge status={s.is_active ? "active" : "failed"} />
                  </div>
                  <div className="font-mono text-xs text-slate-500">
                    {s.endpoint_preview}
                    {s.last_used_at ? ` · Last sent: ${formatISTDateTime(s.last_used_at)}` : ""}
                  </div>
                  {s.last_error && (
                    <div className="text-xs text-rose-500">{s.last_error}</div>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!s.is_active || !gateway?.push?.configured}
                    onClick={() =>
                      testMut.mutate({
                        pushSubscriptionId: s.id,
                        channel: "push",
                        simulateFailure: false,
                      })
                    }
                  >
                    <Send className="h-3.5 w-3.5" />
                    <span>Test Push</span>
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Remove push device ${s.device_label}`}
                    onClick={() => removePushMut.mutate(s.id)}
                  >
                    <Trash2 className="h-4 w-4 text-rose-500" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-xs text-slate-500 dark:text-slate-400">
            No browser push devices registered yet. Verified payments still appear immediately in the In-App Event Inbox below.
          </div>
        )}
      </Card>

      {/* Verified Payment Event Inbox */}
      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-sm font-semibold">Recent Verified Payment Events (`payment.confirmed`)</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            CSV-based notification timing depends on when you import and confirm the bank statement. Verification time and dispatch time are shown separately.
          </p>
        </div>
        {!outboxEvents || outboxEvents.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No verified payment events yet"
              description="Explicitly confirming an incoming payment in Bank Reconciliation creates one idempotent payment.confirmed alert here."
            />
          </div>
        ) : (
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {outboxEvents.map((evt) => {
              const p = evt.payload_json || {};
              const route = typeof p.route === "string" ? p.route : `/transactions/${evt.transaction_id}`;
              const amountStr = typeof p.amount_inr === "string" ? p.amount_inr : "0.00";
              return (
                <div
                  key={evt.id}
                  data-testid="outbox-event-card"
                  className="flex flex-col gap-2 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                      <span>{formatINR(amountStr)} verified</span>
                      <StatusBadge status={evt.status} />
                      {evt.acknowledged_at && (
                        <span className="inline-flex items-center gap-1 text-[11px] font-normal text-emerald-600 dark:text-emerald-400">
                          <CheckCircle2 className="h-3 w-3" />
                          Read
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-300">
                      {typeof p.store_name === "string" ? p.store_name : "Store"} · Ref:{" "}
                      <span className="font-mono">{typeof p.reference_masked === "string" ? p.reference_masked : "N/A"}</span>
                      {typeof p.receiving_account_masked === "string" ? ` · ${p.receiving_account_masked}` : ""}
                      {typeof p.source === "string" ? ` · via ${p.source}` : ""}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Payment Verified: {formatISTDateTime(evt.created_at)}
                      {evt.processed_at ? ` · Dispatched: ${formatISTDateTime(evt.processed_at)}` : " · Pending worker dispatch"}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Link to={route}>
                      <Button size="sm" variant="outline">
                        <ExternalLink className="h-3.5 w-3.5" />
                        <span>View Txn</span>
                      </Button>
                    </Link>
                    {!evt.acknowledged_at && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => ackEventMut.mutate(evt.id)}
                      >
                        Mark Read
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Recipients */}
      <Card className="p-5 space-y-4">
        <h3 className="text-sm font-semibold">Owner Phone Destinations (SMS & WhatsApp)</h3>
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
              <div className="flex flex-wrap items-center gap-2">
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
                    testMut.mutate({ recipientId: r.id, channel: "whatsapp", simulateFailure: false })
                  }
                >
                  <Send className="h-3.5 w-3.5" />
                  <span>Test WhatsApp</span>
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

      {/* Per-Channel Delivery History */}
      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-sm font-semibold">Per-Channel Delivery & Failure Tracking</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 uppercase text-slate-500 dark:bg-slate-900">
              <tr>
                <th className="px-4 py-3">Channel</th>
                <th className="px-4 py-3">Event</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Attempts</th>
                <th className="px-4 py-3">Queued / Delivered</th>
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
                  <td className="px-4 py-3 text-[11px] text-slate-500">
                    <div>Q: {formatISTDateTime(j.created_at)}</div>
                    {j.delivered_at && (
                      <div className="text-emerald-600 dark:text-emerald-400">
                        D: {formatISTDateTime(j.delivered_at)}
                      </div>
                    )}
                  </td>
                  <td className="max-w-xs truncate px-4 py-3 text-rose-500" title={j.last_error || ""}>
                    {j.last_error || "—"}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1.5">
                      {(j.status === "retrying" || j.status === "failed") && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => retryMut.mutate({ jobId: j.id })}
                        >
                          <RefreshCw className="h-3 w-3" />
                          <span>Retry</span>
                        </Button>
                      )}
                      {j.status === "delivery_uncertain" && (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => retryMut.mutate({ jobId: j.id, confirmUncertain: true })}
                          >
                            <span>Confirm Resend</span>
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => resolveMut.mutate({ jobId: j.id, resolution: "sent" })}
                          >
                            <span>Mark Sent</span>
                          </Button>
                        </>
                      )}
                    </div>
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
