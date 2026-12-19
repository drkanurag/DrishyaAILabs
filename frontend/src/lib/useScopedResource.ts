"use client";

import { useEffect, useState } from "react";

export type ScopedResource<T> = {
  key: string;
  data: T | null;
  pending: boolean;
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
    error: null,
  });

  useEffect(() => {
    if (!enabled) {
      setState((prev) => ({
        key: scopeKey,
        data: prev.key === scopeKey ? prev.data : null,
        pending: false,
        error: null,
      }));
      return;
    }
    const controller = new AbortController();
    let current = true;
    setState((prev) => ({
      key: scopeKey,
      data: prev.key === scopeKey ? prev.data : null,
      pending: true,
      error: null,
    }));
    void loader(controller.signal)
      .then((data) => {
        if (current && !controller.signal.aborted) {
          setState({ key: scopeKey, data, pending: false, error: null });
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
          setState((prev) => ({
            key: scopeKey,
            data: prev.key === scopeKey ? prev.data : null,
            pending: false,
            error: message,
          }));
        }
      });
    return () => {
      current = false;
      controller.abort();
    };
  }, [scopeKey, enabled, loader, refreshTick]);

  return {
    key: scopeKey,
    data: state.key === scopeKey ? state.data : null,
    pending: state.key === scopeKey ? state.pending : enabled,
    error: state.key === scopeKey ? state.error : null,
  };
}
