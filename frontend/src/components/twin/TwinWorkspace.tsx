"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useReducedMotion } from "motion/react";
import {
  Component,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useTwinSnapshot } from "@/hooks/useTwinSnapshot";
import { AssetTiming } from "./AssetTiming";
import { recordedAlarmState } from "./twinSemantics";

const TwinCanvas = dynamic(() => import("./TwinCanvas"), {
  ssr: false,
  loading: () => <p role="status">Loading schematic renderer…</p>,
});

class CanvasBoundary extends Component<
  { children: ReactNode; fallback: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

export function TwinWorkspace({ siteId }: { siteId: string }) {
  const reduced = Boolean(useReducedMotion());
  const [offset, setOffset] = useState(0);
  const [unitFilter, setUnitFilter] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [show3d, setShow3d] = useState(false);
  const [failed, setFailed] = useState(false);
  const [visible, setVisible] = useState(true);
  const [gpuAvailable, setGpuAvailable] = useState<boolean | null>(null);
  const sceneRegion = useRef<HTMLDivElement>(null);
  const snapshot = useTwinSnapshot(siteId, offset, 24, unitFilter);
  const { data, loading, error, refresh } = snapshot;

  const onFailure = useCallback(() => {
    setFailed(true);
    setShow3d(false);
  }, []);

  useEffect(() => {
    // Only probe WebGL on the dedicated /twin route, never on login/operations.
    try {
      const probe = document.createElement("canvas");
      const context = probe.getContext("webgl2");
      setGpuAvailable(Boolean(context));
      context?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch {
      setGpuAvailable(false);
    }
  }, []);

  useEffect(() => {
    if (!data) return;
    if (data.total === 0 && offset > 0) {
      setOffset(0);
    } else if (data.total > 0 && offset >= data.total) {
      setOffset(0);
    }
  }, [data, offset]);

  useEffect(() => {
    if (!show3d) return;
    const target = sceneRegion.current;
    if (!target) return;
    let intersects = true;
    const update = () => setVisible(intersects && !document.hidden);
    if (typeof IntersectionObserver !== "undefined") {
      const observer = new IntersectionObserver(
        ([entry]) => {
          intersects = entry.isIntersecting;
          update();
        },
        { rootMargin: "100px" },
      );
      observer.observe(target);
      document.addEventListener("visibilitychange", update);
      update();
      return () => {
        observer.disconnect();
        document.removeEventListener("visibilitychange", update);
      };
    }
    document.addEventListener("visibilitychange", update);
    update();
    return () => document.removeEventListener("visibilitychange", update);
  }, [show3d]);

  const selectAsset = useCallback((assetId: string) => setSelected(assetId), []);
  const stale = Boolean(error && data);
  const selectedAsset = data?.assets.find((asset) => asset.asset_id === selected);

  return (
    <div className="space-y-4">
      <header className="panel">
        <h1 className="text-xl font-semibold">Equipment Digital Twin</h1>
        <p>Registry schematic · Read-only · Not an as-built plant model</p>
        {data && (
          <p className="text-xs">
            {data.environment} · Snapshot generated{" "}
            {new Date(data.generated_at).toLocaleString()}
            {stale ? " · LAST KNOWN — refresh failed" : ""}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2 mt-3">
          <button type="button" className="action" onClick={refresh}>
            Refresh snapshot
          </button>
          <button
            type="button"
            className="action"
            disabled={gpuAvailable !== true || !data?.assets.length}
            aria-pressed={show3d}
            onClick={() => {
              setFailed(false);
              setShow3d((value) => !value);
            }}
          >
            {show3d ? "Close 3D schematic" : "Open 3D schematic"}
          </button>
          <Link href="/asset-graph" className="action">
            Open 2D asset graph
          </Link>
          <label className="flex items-center gap-2 text-xs">
            <span>Unit ID</span>
            <input
              type="text"
              className="field max-w-44"
              value={unitFilter}
              placeholder="All units"
              maxLength={128}
              onChange={(event) => {
                setSelected(null);
                setOffset(0);
                setUnitFilter(event.target.value);
              }}
            />
          </label>
        </div>
        {gpuAvailable === false && (
          <p className="mt-2 text-xs">
            WebGL unavailable. The equipment list and graph remain usable.
          </p>
        )}
        {failed && (
          <p role="status" className="mt-2 text-xs">
            The 3D renderer stopped. Use the list, or retry 3D.
          </p>
        )}
      </header>

      {error && (
        <div role="alert" className="panel flex flex-wrap items-center gap-3">
          <span>
            {error} {stale ? "Showing last known snapshot." : ""}
          </span>
          <button
            type="button"
            className="px-3 py-1 rounded border border-[var(--border)] text-xs"
            onClick={refresh}
          >
            Retry
          </button>
        </div>
      )}
      {loading && !data && <p role="status">Loading equipment snapshot…</p>}
      {!loading && data?.assets.length === 0 && (
        <p role="status">No registered equipment in this view.</p>
      )}

      {show3d && data && data.assets.length > 0 && (
        <section
          ref={sceneRegion}
          className="panel"
          aria-label="Optional 3D schematic"
        >
          <p className="text-xs mb-2">
            Spheres indicate recorded activation priority. Gray does not imply
            equipment health. Lines are registered links; no flow is inferred.
            {data.relationships_truncated
              ? " Relationship overlay capped at 500 links."
              : ""}
          </p>
          <div className="h-[360px] md:h-[510px] min-w-0 overflow-hidden rounded-lg">
            {visible ? (
              <CanvasBoundary
                key={siteId + ":" + offset + ":" + String(failed)}
                fallback={<p>3D unavailable. Select equipment in the list.</p>}
              >
                <TwinCanvas
                  snapshot={data}
                  selected={selectedAsset?.asset_id ?? null}
                  stale={stale}
                  reduced={reduced}
                  onSelect={selectAsset}
                  onFailure={onFailure}
                />
              </CanvasBoundary>
            ) : (
              <p>3D rendering paused while not visible.</p>
            )}
          </div>
          {reduced && (
            <p className="text-xs mt-2">
              Reduced motion: static 3D controls enabled.
            </p>
          )}
        </section>
      )}

      {data && (
        <section className="panel" aria-label="Equipment list">
          <div className="responsive-table">
            <table className="w-full text-sm text-left" aria-label="Equipment registry">
              <thead>
                <tr className="border-b border-[var(--border)] text-[var(--text-secondary)]">
                  <th scope="col" className="py-2 pr-3">Equipment</th>
                  <th scope="col" className="py-2 pr-3">Recorded state</th>
                  <th scope="col" className="py-2 pr-3">Open</th>
                  <th scope="col" className="py-2">Unacknowledged</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {data.assets.map((asset) => {
                  const state = recordedAlarmState(asset, stale);
                  return (
                    <tr key={asset.asset_id}>
                      <td className="py-2 pr-3">
                        <button
                          type="button"
                          aria-pressed={selected === asset.asset_id}
                          className={`text-left hover:underline ${selected === asset.asset_id ? "text-[var(--primary)] font-semibold" : ""}`}
                          onClick={() => selectAsset(asset.asset_id)}
                        >
                          {asset.name} · {asset.asset_id}
                        </button>
                      </td>
                      <td className="py-2 pr-3">{state.label}</td>
                      <td className="py-2 pr-3 tabular-nums">{asset.active_count}</td>
                      <td className="py-2 tabular-nums">{asset.unacknowledged_count}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="flex items-center flex-wrap gap-2 mt-3 text-xs">
            <button
              type="button"
              className="px-3 py-1.5 rounded border border-[var(--border)] disabled:opacity-50"
              disabled={offset === 0 || loading}
              onClick={() => {
                setSelected(null);
                setOffset((value) => Math.max(0, value - 24));
              }}
            >
              Previous
            </button>
            <span className="tabular-nums">
              {data.total === 0 ? 0 : offset + 1}–
              {Math.min(offset + data.assets.length, data.total)} of {data.total}
            </span>
            <button
              type="button"
              className="px-3 py-1.5 rounded border border-[var(--border)] disabled:opacity-50"
              disabled={offset + 24 >= data.total || loading}
              onClick={() => {
                setSelected(null);
                setOffset((value) => value + 24);
              }}
            >
              Next
            </button>
            {data.relationships_truncated && (
              <span className="text-[var(--warning)]">
                Relationships truncated at 500 entries.
              </span>
            )}
          </div>
        </section>
      )}

      {selectedAsset && (
        <section className="panel space-y-3" aria-label="Selected equipment inspector">
          <h2 className="font-semibold">{selectedAsset.name}</h2>
          <dl className="facts">
            <div><dt>Asset ID</dt><dd>{selectedAsset.asset_id}</dd></div>
            <div><dt>Registry type</dt><dd>{selectedAsset.asset_type ?? "Unknown"}</dd></div>
            <div><dt>Registry criticality</dt><dd>{selectedAsset.criticality ?? "Unknown"}</dd></div>
            <div><dt>Critical / high</dt><dd className="tabular-nums">{selectedAsset.critical_count} / {selectedAsset.high_count}</dd></div>
          </dl>
          <p className="text-xs text-[var(--text-secondary)]">
            Registered relationships are evidence of association, not causation.
          </p>
          <ul className="text-xs space-y-1">
            {data?.relationships
              .filter(
                (r) =>
                  r.source_asset_id === selectedAsset.asset_id ||
                  r.target_asset_id === selectedAsset.asset_id,
              )
              .map((r) => (
                <li key={r.relationship_id}>
                  {r.source_asset_id} · {r.relationship_type} · {r.target_asset_id}{" "}
                  — {r.provenance ?? "Provenance not provided"}
                </li>
              ))}
          </ul>
          <AssetTiming key={selectedAsset.asset_id} asset={selectedAsset.asset_id} />
          <div className="flex flex-wrap gap-3 text-xs">
            <Link
              href={"/alarms?asset=" + encodeURIComponent(selectedAsset.asset_id)}
              className="hover:underline"
            >
              Inspect alarm history
            </Link>
            <Link
              href={"/copilot?asset=" + encodeURIComponent(selectedAsset.asset_id)}
              className="hover:underline"
            >
              Investigate dependencies
            </Link>
            <Link
              href={"/predictions?asset=" + encodeURIComponent(selectedAsset.asset_id)}
              className="hover:underline"
            >
              Review observed recurrence
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
