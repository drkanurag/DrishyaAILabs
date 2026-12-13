"use client";

import { Bell, CheckCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/StateComponents";
import { useAuthSite } from "@/context/AuthSiteContext";
import { api, ApiError } from "@/services/api";
import type { NotificationRecord } from "@/types/plant";

export default function NotificationsPage() {
  const { activeSiteId, refreshNotifications } = useAuthSite();
  const [items, setItems] = useState<NotificationRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; status?: number } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getNotifications(activeSiteId);
      setItems(res.items);
    } catch (err) {
      setError({ message: err instanceof Error ? err.message : "Failed to load notifications", status: err instanceof ApiError ? err.status : undefined });
    } finally {
      setLoading(false);
    }
  }, [activeSiteId]);

  useEffect(() => {
    void load();
  }, [load]);

  const markRead = async (id: string) => {
    await api.markNotificationRead(id);
    await load();
    await refreshNotifications();
  };

  const markAll = async () => {
    await api.markAllNotificationsRead(activeSiteId);
    await load();
    await refreshNotifications();
  };

  if (loading) return <LoadingState label="Loading Smart Notification Center..." />;
  if (error) return <ErrorState message={error.message} status={error.status} onRetry={load} />;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <Bell className="w-6 h-6 text-[var(--primary)]" />
            Smart Notification Center
          </h1>
          <p className="text-sm text-[var(--text-secondary)]">Site-isolated operational alerts for {activeSiteId}.</p>
        </div>
        {items.some((i) => !i.is_read) && (
          <button
            onClick={markAll}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border)] text-xs hover:bg-[var(--surface-elevated)]"
          >
            <CheckCheck className="w-4 h-4" />
            Mark all read
          </button>
        )}
      </div>

      {!items.length ? (
        <EmptyState title="No notifications" description="No active operational alerts for this site." />
      ) : (
        <div className="space-y-3">
          {items.map((n) => (
            <div
              key={n.notification_id}
              className={`glass-card rounded-xl p-4 flex items-start justify-between gap-4 ${
                n.is_read ? "opacity-70" : "border-[var(--primary)]/40"
              }`}
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="text-[10px] px-2 py-0.5 rounded bg-[var(--primary)]/15 text-[var(--primary)] font-semibold">
                    {n.category}
                  </span>
                  <span className="text-[10px] text-[var(--text-secondary)]">{n.priority}</span>
                </div>
                <div className="text-sm font-semibold">{n.title}</div>
                <div className="text-xs text-[var(--text-secondary)]">{n.message}</div>
              </div>
              {!n.is_read && (
                <button
                  onClick={() => markRead(n.notification_id)}
                  className="px-2.5 py-1 rounded border border-[var(--border)] text-xs hover:bg-[var(--surface-elevated)] shrink-0"
                >
                  Mark Read
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
