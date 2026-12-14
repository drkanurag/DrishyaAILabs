"use client";
import { useState } from "react";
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
  const { data, error, refresh } = useData<{ items: Alert[]; muted: string[] }>(
    "notifications?limit=25&offset=" + offset,
  );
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
                onChange={async (e) => {
                  await post(
                    "preferences",
                    e.target.checked
                      ? data.muted.filter((x) => x !== c)
                      : [...data.muted, c],
                  );
                  refresh();
                }}
              />
              {c}
            </label>
          ))}
      </section>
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
              onClick={async () => {
                await post("notifications/" + n.notification_id + "/read");
                refresh();
              }}
            >
              Mark read
            </button>
          )}
        </article>
      ))}
    </div>
  );
}
