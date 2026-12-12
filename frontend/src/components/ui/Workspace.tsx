"use client";
import { useEffect, useState } from "react";
import { request } from "@/services/api";
export function useData<T>(path: string) {
  const [data, setData] = useState<T>();
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion((n) => n + 1);
  useEffect(() => {
    let valid = true;
    request<T>("/api/v1/" + path)
      .then((r) => {
        if (valid) setData(r);
      })
      .catch(() => {});
    return () => {
      valid = false;
    };
  }, [path, version]);
  return { data, refresh };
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
