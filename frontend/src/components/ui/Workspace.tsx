"use client";
import { useCallback, useState } from "react";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import { request } from "@/services/api";

export function useData<T>(path: string) {
  const { siteId, user } = useSession();
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((n) => n + 1), []);
  const scopeKey = JSON.stringify([user?.user_id ?? null, siteId || "", path]);

  const loader = useCallback(
    (signal: AbortSignal) => {
      const origin =
        typeof window !== "undefined" ? window.location.origin : "http://localhost";
      const url = new URL("/api/v1/" + path, origin);
      if (siteId && !url.searchParams.has("site_id")) {
        url.searchParams.set("site_id", siteId);
      }
      return request<T>(url.pathname + url.search, {
        signal,
        suppressGlobalError: true,
      });
    },
    [path, siteId],
  );

  const result = useScopedResource(scopeKey, true, loader, version);

  return {
    data: result.data ?? undefined,
    loading: result.pending,
    refreshing: result.refreshing,
    stale: result.stale,
    refreshedAt: result.refreshedAt,
    error: result.error,
    refresh,
  };
}

export function ErrorBanner({
  error,
  onRetry,
}: {
  error: string;
  onRetry?: () => void;
}) {
  return (
    <div className="panel" role="alert" aria-live="assertive">
      <span>{error}</span>
      {onRetry ? (
        <button type="button" onClick={onRetry} style={{ marginLeft: 12 }}>
          Retry
        </button>
      ) : null}
    </div>
  );
}

export function Empty({
  loaded = true,
  error = null,
  onRetry,
}: {
  loaded?: boolean;
  error?: string | null;
  onRetry?: () => void;
}) {
  if (error) {
    return <ErrorBanner error={error} onRetry={onRetry} />;
  }
  return (
    <div className="panel" role="status">
      {loaded ? "No matching records for this site." : "Loading records…"}
    </div>
  );
}

export function Facts({ items }: { items: Record<string, unknown> }) {
  return (
    <dl className="facts">
      {Object.entries(items).map(([key, val]) => (
        <div key={key}>
          <dt>{key.replaceAll("_", " ")}</dt>
          <dd>
            {val == null ? (
              "Unavailable"
            ) : typeof val === "object" ? (
              <details>
                <summary>
                  {Array.isArray(val)
                    ? val.length + " entries"
                    : "View details"}
                </summary>
                <Facts items={val as Record<string, unknown>} />
              </details>
            ) : (
              String(val)
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}
