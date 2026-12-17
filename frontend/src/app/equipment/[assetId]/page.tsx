"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { request } from "@/services/api";

type Detail = {
  asset: { asset_id: string; name: string; asset_type: string; criticality: string };
  alarm_tags: Array<{ tag_name: string; alarm_type: string; default_priority: string; sop_reference: string | null }>;
  incidents: Array<{ incident_id: string; title: string; status: string }>;
  relationships: Array<{ relationship_id: string; source_asset_id: string; target_asset_id: string; relationship_type: string }>;
};

export default function AssetLookupPage() {
  const params = useParams<{ assetId: string }>();
  const assetId = decodeURIComponent(params?.assetId || "");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!assetId) return;
    let live = true;
    setLoading(true);
    request<Detail>(`/api/v1/assets/${encodeURIComponent(assetId)}/relationships`)
      .then((result) => {
        if (live) setDetail(result);
      })
      .catch(() => {
        if (live) setError("Equipment details are unavailable.");
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [assetId]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">Equipment lookup</h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Asset {assetId}. Opened from a QR code or a direct link. Read-only
          view of the plant record.
        </p>
      </div>
      {loading ? <AnimatedCard>Loading…</AnimatedCard> : null}
      {error ? <AnimatedCard>{error}</AnimatedCard> : null}
      {detail ? (
        <>
          <AnimatedCard>
            <h2 className="text-sm font-semibold">{detail.asset.name}</h2>
            <p className="text-xs text-[var(--text-secondary)] mt-1">
              {detail.asset.asset_id} · {detail.asset.asset_type} · {detail.asset.criticality}
            </p>
          </AnimatedCard>
          <AnimatedCard>
            <h2 className="text-sm font-semibold">Alarm tags</h2>
            <ul className="mt-2 space-y-1 text-xs">
              {detail.alarm_tags.map((tag) => (
                <li key={tag.tag_name}>
                  {tag.tag_name} · {tag.alarm_type} · {tag.default_priority}
                  {tag.sop_reference ? ` · SOP ${tag.sop_reference}` : ""}
                </li>
              ))}
              {detail.alarm_tags.length === 0 ? <li className="text-[var(--text-secondary)]">No alarm tags.</li> : null}
            </ul>
          </AnimatedCard>
          <AnimatedCard>
            <h2 className="text-sm font-semibold">Open incidents</h2>
            <ul className="mt-2 space-y-1 text-xs">
              {detail.incidents.map((incident) => (
                <li key={incident.incident_id}>
                  {incident.incident_id} · {incident.title} · {incident.status}
                </li>
              ))}
              {detail.incidents.length === 0 ? <li className="text-[var(--text-secondary)]">No incidents.</li> : null}
            </ul>
          </AnimatedCard>
          <AnimatedCard>
            <h2 className="text-sm font-semibold">Relationships</h2>
            <ul className="mt-2 space-y-1 text-xs">
              {detail.relationships.map((rel) => (
                <li key={rel.relationship_id}>
                  {rel.source_asset_id} → {rel.target_asset_id} ({rel.relationship_type})
                </li>
              ))}
              {detail.relationships.length === 0 ? <li className="text-[var(--text-secondary)]">No relationships.</li> : null}
            </ul>
          </AnimatedCard>
        </>
      ) : null}
    </div>
  );
}
