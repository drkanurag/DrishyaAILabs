"use client";
import { useEffect, useState } from "react";
import { request, site } from "@/services/api";

export function useData<T>(path: string) {
  const [version, setVersion] = useState(0);
  const siteId = site;
  const key = JSON.stringify([siteId, path, version]);
  const [result, setResult] = useState<{
    key: string;
    data?: T;
    error: string | null;
  }>();
  const refresh = () => setVersion((n) => n + 1);

  useEffect(() => {
    const controller = new AbortController();
    request<T>("/api/v1/" + path, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted && siteId === site)
          setResult({ key, data, error: null });
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted && siteId === site)
          setResult({
            key,
            error: err instanceof Error && err.message
              ? err.message
              : "Unable to load records",
          });
      });
    return () => controller.abort();
  }, [key, path, siteId]);

  const current = result?.key === key ? result : undefined;
  return {
    data: current?.data,
    loading: !current,
    error: current?.error ?? null,
    refresh,
  };
}

export function LoadError({
  error,
  retry,
}: {
  error: string;
  retry: () => void;
}) {
  return (
    <div className="panel" role="alert">
      <p>{error}</p>
      <button type="button" className="action" onClick={retry}>
        Retry
      </button>
    </div>
  );
}
export function Empty({ loaded = true }: { loaded?: boolean }) {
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
