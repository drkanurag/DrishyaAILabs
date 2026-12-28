"use client";

import Link from "next/link";
import { useSession } from "@/components/layout/SessionGate";
import { useData } from "@/components/ui/Workspace";

type Activation = { event_id: string; occurred_at: string; tag_name: string };

type RelationshipTimingResponse = {
  first_activations: {
    source: string;
    target: string;
    relationship: string;
    source_event: Activation | null;
    target_event: Activation | null;
    lag_seconds: number | null;
  }[];
};

export function AssetTiming({ asset }: { asset: string }) {
  const { hours } = useSession();
  const { data, loading, error, refresh } = useData<RelationshipTimingResponse>(
    "assets/" + encodeURIComponent(asset) + "/relationships?hours=" + hours,
  );

  if (error) {
    return (
      <div role="alert" className="text-xs space-y-1.5">
        <p className="text-[var(--danger)]">Timing unavailable: {error}</p>
        <button
          type="button"
          onClick={refresh}
          className="px-2 py-1 rounded border border-[var(--border)] text-[var(--text-primary)]"
        >
          Retry
        </button>
      </div>
    );
  }
  if (loading && !data) {
    return <p role="status" className="text-xs">Loading event order...</p>;
  }
  if (!data) {
    return <p role="status" className="text-xs">Event order unavailable.</p>;
  }

  return (
    <div className="space-y-2 text-xs">
      <h3 className="font-semibold">First activations in {hours}h</h3>
      {!data.first_activations.length && (
        <p className="text-[var(--text-secondary)]">No registered neighbors.</p>
      )}
      {data.first_activations.map((pair, i) => (
        <details key={`${pair.source}-${pair.target}-${i}`}>
          <summary className="text-[var(--primary)] cursor-pointer">
            {pair.source} {pair.relationship.replaceAll("_", " ").toLowerCase()}{" "}
            {pair.target}
          </summary>
          <p className="text-[var(--text-secondary)] mt-1">
            {pair.lag_seconds === null
              ? "Missing one or both activations"
              : pair.lag_seconds === 0
                ? "Same timestamp"
                : (pair.lag_seconds > 0 ? pair.source : pair.target) +
                  " first by " +
                  Math.abs(pair.lag_seconds) +
                  " seconds"}
          </p>
          {[pair.source_event, pair.target_event].map(
            (e) =>
              e && (
                <Link
                  className="block text-[var(--primary)] hover:underline"
                  key={e.event_id}
                  href={"/alarms?tag=" + encodeURIComponent(e.tag_name)}
                >
                  {e.tag_name} &middot;{" "}
                  {new Date(e.occurred_at).toLocaleString()}
                </Link>
              ),
          )}
        </details>
      ))}
    </div>
  );
}
