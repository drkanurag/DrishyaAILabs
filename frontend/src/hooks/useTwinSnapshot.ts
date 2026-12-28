"use client";

import { useCallback, useEffect, useState } from "react";
import { request } from "@/services/api";
import type { TwinSnapshot } from "@/types/twin";

type SnapshotState = {
  key: string;
  data?: TwinSnapshot;
  loading: boolean;
  error?: string;
};

export function useTwinSnapshot(
  siteId: string,
  offset: number,
  limit = 24,
  unitId = "",
) {
  const normalizedUnit = unitId.trim();
  const key = JSON.stringify([siteId, offset, limit, normalizedUnit]);
  const [state, setState] = useState<SnapshotState>({ key, loading: true });
  const [retry, setRetry] = useState(0);
  const refresh = useCallback(() => setRetry((value) => value + 1), []);

  useEffect(() => {
    let alive = true;
    let busy = false;
    const controller = new AbortController();
    const params = new URLSearchParams({
      site_id: siteId,
      offset: String(offset),
      limit: String(limit),
    });
    if (normalizedUnit) params.set("unit_id", normalizedUnit);

    setState((previous) =>
      previous.key === key
        ? { ...previous, loading: true, error: undefined }
        : { key, loading: true },
    );

    async function load() {
      if (!siteId || busy || !alive) return;
      busy = true;
      try {
        const data = await request<TwinSnapshot>(
          "/api/v1/assets/twin?" + params.toString(),
          {
            signal: controller.signal,
            failureScope: "local",
            timeoutMs: 15_000,
          },
        );
        if (data.site_id !== siteId) throw new Error("Snapshot site mismatch");
        if (
          !Array.isArray(data.assets) ||
          !Array.isArray(data.relationships) ||
          typeof data.total !== "number" ||
          !Number.isFinite(data.total)
        ) {
          throw new Error("Invalid twin snapshot");
        }
        if (alive) setState({ key, data, loading: false });
      } catch (error) {
        if (alive && !controller.signal.aborted) {
          setState((previous) => ({
            key,
            data: previous.key === key ? previous.data : undefined,
            loading: false,
            error:
              error instanceof Error ? error.message : "Snapshot unavailable",
          }));
        }
      } finally {
        busy = false;
      }
    }

    const onUpdate = () => {
      if (!document.hidden) void load();
    };
    void load();
    const interval = window.setInterval(onUpdate, 30_000);
    window.addEventListener("alarm-update", onUpdate);
    document.addEventListener("visibilitychange", onUpdate);
    return () => {
      alive = false;
      controller.abort();
      window.clearInterval(interval);
      window.removeEventListener("alarm-update", onUpdate);
      document.removeEventListener("visibilitychange", onUpdate);
    };
  }, [siteId, offset, limit, normalizedUnit, key, retry]);

  return {
    ...(state.key === key ? state : { key, loading: true }),
    refresh,
  };
}
