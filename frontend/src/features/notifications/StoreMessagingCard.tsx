import React, { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MessageSquare, Send, Wifi, WifiOff } from "lucide-react";
import { apiRequest } from "../../services/api";
import { useAuth } from "../../hooks/useAuth";
import { Button, Card, Input, StatusBadge } from "../../components/ui/Primitives";
import { formatISTDateTime } from "../../utils/format";

interface ChatMessageItem {
  id: string;
  store_id: string;
  sender_name: string;
  sender_role: string;
  client_message_id: string | null;
  body: string;
  delivery_status: string;
  delivered_at: string | null;
  created_at: string;
}

function buildWebSocketUrl(ticket: string): string {
  const apiBase = import.meta.env.VITE_API_BASE_URL || "/api/v1";
  let baseUrl: string;
  if (apiBase.startsWith("https://")) {
    baseUrl = `wss://${apiBase.slice("https://".length)}`;
  } else if (apiBase.startsWith("http://")) {
    baseUrl = `ws://${apiBase.slice("http://".length)}`;
  } else {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    baseUrl = `${proto}//${window.location.host}${apiBase}`;
  }
  return `${baseUrl}/ws/messages?ticket=${encodeURIComponent(ticket)}`;
}

export function StoreMessagingCard() {
  const { store } = useAuth();
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [draft, setDraft] = useState("");
  const [connState, setConnState] = useState<"connected" | "reconnecting" | "offline">("offline");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectAttemptRef = useRef(0);
  const reconnectTimerRef = useRef<number | null>(null);
  const unmountedRef = useRef(false);

  const { data: initialMessages, isError } = useQuery({
    queryKey: ["store-messages"],
    queryFn: () => apiRequest<ChatMessageItem[]>("/messages?limit=50"),
    enabled: Boolean(store),
  });

  useEffect(() => {
    if (initialMessages) {
      setMessages(initialMessages);
    }
  }, [initialMessages]);

  useEffect(() => {
    if (!store) return;
    unmountedRef.current = false;

    const connect = async () => {
      if (unmountedRef.current) return;
      let ticket = "";
      try {
        const res = await apiRequest<{ ticket: string; expires_in_seconds: number }>(
          "/ws/tickets",
          { method: "POST" }
        );
        ticket = res.ticket;
      } catch {
        if (unmountedRef.current) return;
        setConnState("reconnecting");
        const attempt = reconnectAttemptRef.current;
        reconnectAttemptRef.current = attempt + 1;
        const delayMs = Math.min(15000, 1000 * Math.pow(2, attempt));
        reconnectTimerRef.current = window.setTimeout(connect, delayMs);
        return;
      }
      if (!ticket || unmountedRef.current) {
        setConnState("offline");
        return;
      }

      const ws = new WebSocket(buildWebSocketUrl(ticket));
      wsRef.current = ws;

      ws.onopen = () => {
        reconnectAttemptRef.current = 0;
        setConnState("connected");
        setErrorMsg(null);
      };

      ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          if ((payload.type === "message" || payload.type === "ack") && payload.message) {
            const incoming: ChatMessageItem = payload.message;
            setMessages((prev) => {
              const idx = prev.findIndex((m) => m.id === incoming.id);
              if (idx >= 0) {
                const next = [...prev];
                next[idx] = incoming;
                return next;
              }
              return [...prev, incoming];
            });
          } else if (payload.type === "error" && payload.detail) {
            setErrorMsg(String(payload.detail));
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        wsRef.current = null;
        if (unmountedRef.current) return;
        setConnState("reconnecting");
        const attempt = reconnectAttemptRef.current;
        reconnectAttemptRef.current = attempt + 1;
        const delayMs = Math.min(15000, 1000 * Math.pow(2, attempt));
        reconnectTimerRef.current = window.setTimeout(connect, delayMs);
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();

    return () => {
      unmountedRef.current = true;
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [store]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text) return;
    setErrorMsg(null);

    const clientMessageId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "message",
          body: text,
          client_message_id: clientMessageId,
        })
      );
      setDraft("");
      return;
    }

    // HTTP fallback if WebSocket is reconnecting
    try {
      const saved = await apiRequest<ChatMessageItem>("/messages", {
        method: "POST",
        body: JSON.stringify({ body: text, client_message_id: clientMessageId }),
      });
      setMessages((prev) => (prev.some((m) => m.id === saved.id) ? prev : [...prev, saved]));
      setDraft("");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to send message.");
    }
  };

  return (
    <Card className="p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-sky-500" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
              Store Live Messaging (WebSocket)
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Messages are persisted to PostgreSQL before delivery acknowledgment and reconnect automatically.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1.5 text-xs">
          {connState === "connected" ? (
            <Wifi className="h-3.5 w-3.5 text-emerald-500" />
          ) : (
            <WifiOff className="h-3.5 w-3.5 text-amber-500" />
          )}
          <StatusBadge status={connState === "connected" ? "active" : "pending"} />
          <span className="capitalize text-slate-500">{connState}</span>
        </div>
      </div>

      {(isError || errorMsg) && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-700 dark:text-rose-300"
        >
          {errorMsg || "Failed to load message history."}
        </div>
      )}

      <div className="max-h-60 space-y-2 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900/50">
        {messages.length === 0 ? (
          <p className="text-xs text-slate-500">No store messages yet. Send a note below.</p>
        ) : (
          messages.map((m) => (
            <div
              key={m.id}
              className="rounded-md bg-white p-2.5 text-xs shadow-sm dark:bg-slate-950"
            >
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span className="font-semibold text-slate-700 dark:text-slate-200">
                  {m.sender_name} ({m.sender_role})
                </span>
                <span>
                  {formatISTDateTime(m.created_at)} ·{" "}
                  <strong className="capitalize">{m.delivery_status}</strong>
                </span>
              </div>
              <p className="mt-1 text-slate-800 dark:text-slate-100">{m.body}</p>
            </div>
          ))
        )}
      </div>

      <form onSubmit={handleSend} className="flex gap-2">
        <Input
          placeholder="Write a store note or operational message..."
          aria-label="Store chat message"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <Button type="submit" disabled={!draft.trim()}>
          <Send className="h-3.5 w-3.5" />
          <span>Send</span>
        </Button>
      </form>
    </Card>
  );
}
