"use client";

import { useEffect, useState } from "react";

export type ScopedResource<T> = {
  key: string;
  data: T | null;
  pending: boolean;
  refreshing: boolean;
  stale: boolean;
  refreshedAt: string | null;
  error: string | null;
};

/**
 * Fetch a single resource keyed by scope, aborting obsolete requests on scope
 * change or unmount and preserving only the *same scope's* last good data on
 * failure.
 */
export function useScopedResource<T>(
  scopeKey: string,
  enabled: boolean,
  loader: (signal: AbortSignal) => Promise<T>,
  refreshTick = 0,
): ScopedResource<T> {
  const [state, setState] = useState<ScopedResource<T>>({
    key: scopeKey,
    data: null,
    pending: enabled,
    refreshing: false,
    stale: false,
    refreshedAt: null,
    error: null,
  });

  useEffect(() => {
    if (!enabled) {
      setState((prev) => ({
        key: scopeKey,
        data: prev.key === scopeKey ? prev.data : null,
        pending: false,
        refreshing: false,
        stale: false,
        refreshedAt: prev.key === scopeKey ? prev.refreshedAt : null,
        error: null,
      }));
      return;
    }
    const controller = new AbortController();
    let current = true;
    setState((prev) => {
      const sameScope = prev.key === scopeKey;
      const hasData = sameScope && prev.data !== null;
      return {
        key: scopeKey,
        data: sameScope ? prev.data : null,
        pending: true,
        refreshing: hasData,
        stale: sameScope ? prev.stale : false,
        refreshedAt: sameScope ? prev.refreshedAt : null,
        error: null,
      };
    });
    void loader(controller.signal)
      .then((data) => {
        if (current && !controller.signal.aborted) {
          setState({
            key: scopeKey,
            data,
            pending: false,
            refreshing: false,
            stale: false,
            refreshedAt: new Date().toISOString(),
            error: null,
          });
        }
      })
      .catch((err: unknown) => {
        if (
          current &&
          !controller.signal.aborted &&
          !(err instanceof DOMException && err.name === "AbortError")
        ) {
          const message =
            err instanceof Error ? err.message : "Unable to load records";
          setState((prev) => {
            const sameScope = prev.key === scopeKey;
            const hasData = sameScope && prev.data !== null;
            return {
              key: scopeKey,
              data: sameScope ? prev.data : null,
              pending: false,
              refreshing: false,
              stale: hasData,
              refreshedAt: sameScope ? prev.refreshedAt : null,
              error: message,
            };
          });
        }
      });
    return () => {
      current = false;
      controller.abort();
    };
  }, [scopeKey, enabled, loader, refreshTick]);

  const same = state.key === scopeKey;
  return {
    key: scopeKey,
    data: same ? state.data : null,
    pending: same ? state.pending : enabled,
    refreshing: same ? state.refreshing : false,
    stale: same ? state.stale : false,
    refreshedAt: same ? state.refreshedAt : null,
    error: same ? state.error : null,
  };
}
