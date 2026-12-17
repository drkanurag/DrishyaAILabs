"use client";
import { useRef, useState } from "react";
import { post } from "@/services/api";
import { LoadError, Empty, useData } from "@/components/ui/Workspace";
type Alert = {
  notification_id: string;
  category: string;
  message: string;
  priority: string;
  created_at: string;
  seen: string | null;
};
export default function Notifications() {
  const [offset, setOffset] = useState(0);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [retry, setRetry] = useState<(() => Promise<void>) | null>(null);
  const [pending, setPending] = useState(false);
  const mutationInFlight = useRef(false);
  const { data, error, refresh } = useData<{ items: Alert[]; muted: string[] }>(
    "notifications?limit=25&offset=" + offset,
  );
  async function mutate(operation: () => Promise<unknown>) {
    if (mutationInFlight.current) return;
    mutationInFlight.current = true;
    setPending(true);
    setMutationError(null);
    try {
      await operation();
      setRetry(null);
      refresh();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unable to save notification change";
      setMutationError(message);
      setRetry(() => async () => mutate(operation));
      refresh();
    } finally {
      mutationInFlight.current = false;
      setPending(false);
    }
  }
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Notifications</h1>
      <section className="panel">
        <h2>Show categories</h2>
        <p>
          Critical alerts always appear. Preferences apply across your sites.
        </p>
        {data &&
          [
            "ALARM",
            "INCIDENT",
            "APPROVAL",
            "HANDOVER",
            "FLOOD",
            "CHATTERING",
          ].map((c) => (
            <label className="mr-4 inline-flex gap-2" key={c}>
              <input
                type="checkbox"
                checked={!data.muted.includes(c)}
                disabled={pending}
                onChange={(e) => {
                  const muted = e.target.checked
                    ? data.muted.filter((x) => x !== c)
                    : [...data.muted, c];
                  void mutate(() => post("preferences", muted));
                }}
              />
              {c}
            </label>
          ))}
      </section>
      {mutationError && (
        <div className="panel" role="alert">
          <p>Could not save this notification change: {mutationError}</p>
          {retry && (
            <button className="action" disabled={pending} onClick={() => void retry()}>
              Retry
            </button>
          )}
        </div>
      )}
      <div className="flex gap-3 text-sm">
        <button disabled={!offset} onClick={() => setOffset(offset - 25)}>
          Previous
        </button>
        <button
          disabled={!data || data.items.length < 25}
          onClick={() => setOffset(offset + 25)}
        >
          Next
        </button>
      </div>
      {error ? (
        <LoadError error={error} retry={refresh} />
      ) : !data?.items.length && (
        <Empty loaded={!!data} />
      )}
      {data?.items.map((n) => (
        <article className="panel" key={n.notification_id}>
          <small>
            {n.priority} · {n.category} ·{" "}
            {new Date(n.created_at).toLocaleString()}
          </small>
          <h2>{n.message}</h2>
          {n.seen ? (
            "Read"
          ) : (
            <button
              className="action"
              disabled={pending}
              onClick={() =>
                void mutate(() => post("notifications/" + n.notification_id + "/read"))
              }
            >
              Mark read
            </button>
          )}
        </article>
      ))}
    </div>
  );
}
