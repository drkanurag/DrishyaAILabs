"use client";

import { AlertTriangle, Boxes, Cpu, GitBranch, ShieldAlert } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/StateComponents";
import { useAuthSite } from "@/context/AuthSiteContext";
import { api, ApiError } from "@/services/api";

export default function DigitalTwinPage() {
  const { activeSiteId } = useAuthSite();
  const [assets, setAssets] = useState<Array<Record<string, unknown>>>([]);
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [intel, setIntel] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [intelLoading, setIntelLoading] = useState(false);
  const [error, setError] = useState<{ message: string; status?: number } | null>(null);

  const loadAssets = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAssets(activeSiteId);
      setAssets(res.items);
      if (res.items.length && !selectedAssetId) {
        const firstId = String(res.items[0].asset_id);
        setSelectedAssetId(firstId);
      }
    } catch (err) {
      setError({ message: err instanceof Error ? err.message : "Failed to load assets", status: err instanceof ApiError ? err.status : undefined });
    } finally {
      setLoading(false);
    }
  }, [activeSiteId, selectedAssetId]);

  useEffect(() => {
    void loadAssets();
  }, [loadAssets]);

  useEffect(() => {
    if (!selectedAssetId) return;
    setIntelLoading(true);
    api
      .getAssetIntelligence(selectedAssetId)
      .then((res) => setIntel(res))
      .catch(() => setIntel(null))
      .finally(() => setIntelLoading(false));
  }, [selectedAssetId]);

  if (loading) return <LoadingState label="Loading Plant Digital Twin registry..." />;
  if (error) return <ErrorState message={error.message} status={error.status} onRetry={loadAssets} />;
  if (!assets.length) return <EmptyState title="No registered assets" description="No authorized equipment assets found for this site." />;

  const assetMeta = (intel?.asset || {}) as Record<string, unknown>;
  const rels = (intel?.relationships || []) as Array<Record<string, unknown>>;
  const currentAlarms = (intel?.current_alarms || []) as Array<Record<string, unknown>>;
  const incidents = (intel?.incidents || []) as Array<Record<string, unknown>>;
  const predictions = (intel?.predictions || []) as Array<Record<string, unknown>>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <Boxes className="w-6 h-6 text-[var(--primary)]" />
          Plant Digital Twin
        </h1>
        <p className="text-sm text-[var(--text-secondary)]">
          Authorized equipment topology, live alarm overlays, dependency propagation, and asset intelligence for {activeSiteId}.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
            Equipment Registry ({assets.length})
          </div>
          {assets.map((a) => {
            const aid = String(a.asset_id);
            const active = selectedAssetId === aid;
            return (
              <button
                key={aid}
                onClick={() => setSelectedAssetId(aid)}
                className={`w-full text-left glass-card rounded-xl p-4 transition-colors ${
                  active ? "border-[var(--primary)] glow-teal" : "hover:bg-[var(--surface-elevated)]"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-sm">{String(a.name)}</span>
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded font-semibold ${
                      a.criticality === "CRITICAL" ? "bg-rose-500/20 text-rose-300" : "bg-amber-500/20 text-amber-300"
                    }`}
                  >
                    {String(a.criticality)}
                  </span>
                </div>
                <div className="text-xs text-[var(--text-secondary)] mt-1">
                  {aid} · {String(a.asset_type)} · {String(a.console_id || "UNASSIGNED")}
                </div>
              </button>
            );
          })}
        </div>

        <div className="lg:col-span-2 glass-card rounded-xl p-6 space-y-5">
          {intelLoading ? (
            <LoadingState label="Loading asset intelligence..." />
          ) : (
            <>
              <div className="flex items-start justify-between gap-4 border-b border-[var(--border)] pb-4">
                <div>
                  <h2 className="text-lg font-bold">{String(assetMeta.name || selectedAssetId)}</h2>
                  <p className="text-xs text-[var(--text-secondary)]">{String(assetMeta.description || "")}</p>
                </div>
                <span className="px-2.5 py-1 rounded bg-[var(--primary)]/15 text-[var(--primary)] text-xs font-semibold">
                  {String(assetMeta.criticality || "STANDARD")}
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="p-4 rounded-lg bg-[#08131F] border border-[var(--border)] space-y-2">
                  <div className="text-xs font-semibold flex items-center gap-1.5 text-rose-300">
                    <AlertTriangle className="w-4 h-4" />
                    Active Alarms ({currentAlarms.length})
                  </div>
                  {currentAlarms.length ? (
                    currentAlarms.slice(0, 5).map((al) => (
                      <div key={String(al.event_id)} className="text-xs text-[var(--text-secondary)]">
                        <span className="font-medium text-[var(--text-primary)]">{String(al.tag_name)}</span> ({String(al.priority)}) — {String(al.message || "")}
                      </div>
                    ))
                  ) : (
                    <div className="text-xs text-[var(--text-secondary)]">No active alarms on this asset.</div>
                  )}
                </div>

                <div className="p-4 rounded-lg bg-[#08131F] border border-[var(--border)] space-y-2">
                  <div className="text-xs font-semibold flex items-center gap-1.5 text-[var(--secondary)]">
                    <GitBranch className="w-4 h-4" />
                    Authorized Dependencies ({rels.length})
                  </div>
                  {rels.length ? (
                    rels.map((r) => (
                      <div key={String(r.relationship_id)} className="text-xs text-[var(--text-secondary)]">
                        {String(r.source_asset_id)} <span className="text-[var(--primary)]">{String(r.relationship_type)}</span> {String(r.target_asset_id)}
                      </div>
                    ))
                  ) : (
                    <div className="text-xs text-[var(--text-secondary)]">No registered upstream/downstream links.</div>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="p-4 rounded-lg bg-[#08131F] border border-[var(--border)] space-y-2">
                  <div className="text-xs font-semibold flex items-center gap-1.5 text-amber-300">
                    <ShieldAlert className="w-4 h-4" />
                    Incident History ({incidents.length})
                  </div>
                  {incidents.length ? (
                    incidents.map((inc) => (
                      <div key={String(inc.incident_id)} className="text-xs text-[var(--text-secondary)]">
                        [{String(inc.status)}] {String(inc.title)}
                      </div>
                    ))
                  ) : (
                    <div className="text-xs text-[var(--text-secondary)]">No incidents recorded for this asset.</div>
                  )}
                </div>

                <div className="p-4 rounded-lg bg-[#08131F] border border-[var(--border)] space-y-2">
                  <div className="text-xs font-semibold flex items-center gap-1.5 text-[var(--primary)]">
                    <Cpu className="w-4 h-4" />
                    Tag Predictions ({predictions.length})
                  </div>
                  {predictions.length ? (
                    predictions.map((p) => (
                      <div key={String(p.tag_name)} className="text-xs text-[var(--text-secondary)]">
                        <span className="text-[var(--text-primary)] font-medium">{String(p.tag_name)}</span>: {String(p.prediction)} (p={String(p.confidence)})
                      </div>
                    ))
                  ) : (
                    <div className="text-xs text-[var(--text-secondary)]">No monitored tags linked.</div>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
