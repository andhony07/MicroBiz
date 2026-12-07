import React, { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { useToast } from "../../hooks/useToast";
import type { AuditLogItem } from "../../types/api";
import { formatISTDateTime } from "../../utils/format";
import { Button, Card, ConfirmDialog, Input } from "../../components/ui/Primitives";

export function SecurityAuditPage() {
  const { store, logout } = useAuth();
  const { notify } = useToast();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmRevoke, setConfirmRevoke] = useState(false);

  const { data: logs } = useQuery({
    queryKey: ["audit-logs"],
    queryFn: () => apiRequest<AuditLogItem[]>("/audit/logs?limit=100"),
    enabled: Boolean(store),
  });

  const changePwdMut = useMutation({
    mutationFn: () =>
      apiRequest("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      }),
    onSuccess: async () => {
      notify("Password updated. Please sign in again.");
      await logout();
    },
    onError: (e: Error) => notify(e.message, "error"),
  });

  const revokeAllMut = useMutation({
    mutationFn: () => apiRequest("/auth/revoke-all", { method: "POST" }),
    onSuccess: async () => {
      setConfirmRevoke(false);
      notify("All sessions revoked.");
      await logout();
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Security & Audit Logs
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Manage credentials, revoke active JWT sessions, and inspect immutable financial/security audit events.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-6 space-y-4">
          <h3 className="text-sm font-semibold">Change Owner Password</h3>
          <Input
            type="password"
            placeholder="Current Password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
          />
          <Input
            type="password"
            placeholder="New Password (min 10 chars)"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
          />
          <Button
            onClick={() => changePwdMut.mutate()}
            disabled={!currentPassword || newPassword.length < 10 || changePwdMut.isPending}
          >
            Update Password
          </Button>
        </Card>

        <Card className="p-6 space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-rose-500">
            <ShieldAlert className="h-4 w-4" />
            <span>Session Revocation</span>
          </div>
          <p className="text-xs text-slate-500">
            Immediately invalidate all active access and refresh tokens across all devices.
          </p>
          <Button variant="danger" onClick={() => setConfirmRevoke(true)}>
            Revoke All Sessions
          </Button>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-4 dark:border-slate-800">
          <h3 className="text-sm font-semibold">Immutable Audit Trail</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 uppercase text-slate-500 dark:bg-slate-900">
              <tr>
                <th className="px-4 py-3">Timestamp (IST)</th>
                <th className="px-4 py-3">Action</th>
                <th className="px-4 py-3">Resource</th>
                <th className="px-4 py-3">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {logs?.map((l) => (
                <tr key={l.id}>
                  <td className="px-4 py-3 text-slate-500">{formatISTDateTime(l.created_at)}</td>
                  <td className="px-4 py-3 font-mono font-medium">{l.action}</td>
                  <td className="px-4 py-3">{l.resource_type}</td>
                  <td className="max-w-md truncate px-4 py-3 font-mono text-[11px] text-slate-500">
                    {JSON.stringify(l.details)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <ConfirmDialog
        open={confirmRevoke}
        title="Revoke All Active Sessions?"
        message="You will be signed out of this device and all other devices immediately."
        confirmLabel="Revoke All"
        onConfirm={() => revokeAllMut.mutate()}
        onCancel={() => setConfirmRevoke(false)}
      />
    </div>
  );
}
