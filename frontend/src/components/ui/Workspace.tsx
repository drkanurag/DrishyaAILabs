"use client";
import { useEffect, useState } from "react";
import { request } from "@/services/api";

export function useData<T>(path: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion((n) => n + 1);

  useEffect(() => {
    let valid = true;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    request<T>("/api/v1/" + path, { signal: controller.signal })
      .then((r) => {
        if (valid) {
          setData(r);
          setError(null);
        }
      })
      .catch((err) => {
        if (!valid) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Request failed");
      })
      .finally(() => {
        if (valid) setLoading(false);
      });
    return () => {
      valid = false;
      controller.abort();
    };
  }, [path, version]);

  return { data, loading, error, refresh };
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
