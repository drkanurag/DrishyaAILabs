"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useReducedMotion } from "motion/react";
import { useTwinSnapshot } from "@/hooks/useTwinSnapshot";

const TwinCanvas = dynamic(() => import("./TwinCanvas"), { ssr: false });

export function TwinWorkspace({ siteId }: { siteId: string }) {
  const reduced = Boolean(useReducedMotion());
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [show3d, setShow3d] = useState(false);
  const [visible, setVisible] = useState(true);
  const [gpuAvailable, setGpuAvailable] = useState<boolean | null>(null);
  const sceneRegion = useRef<HTMLDivElement>(null);
  const snapshot = useTwinSnapshot(siteId, offset, 24);
  const { data, loading, error, refresh } = snapshot;
  const stale = Boolean(error && data);
  const selectedAsset = data?.assets.find((asset) => asset.asset_id === selected);

  useEffect(() => {
    const probe = document.createElement("canvas");
    const context = probe.getContext("webgl2");
    setGpuAvailable(Boolean(context));
    context?.getExtension("WEBGL_lose_context")?.loseContext();
  }, []);

  useEffect(() => {
    if (!show3d) return;
    const target = sceneRegion.current;
    if (!target) return;
    let intersects = true;
    const update = () => setVisible(intersects && !document.hidden);
    const observer = new IntersectionObserver(([entry]) => {
      intersects = entry.isIntersecting;
      update();
    }, { rootMargin: "100px" });
    observer.observe(target);
    document.addEventListener("visibilitychange", update);
    update();
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", update);
    };
  }, [show3d]);

  const selectAsset = useCallback((assetId: string) => setSelected(assetId), []);

  return (
    <div className="space-y-4">
      <header className="panel">
        <h1 className="text-xl font-semibold">Equipment Digital Twin</h1>
        <p>Registry schematic · Read-only · Not an as-built plant model</p>
        {data && (
          <p className="text-xs">
            {data.environment} · Snapshot generated {new Date(data.generated_at).toLocaleString()}
            {stale ? " · LAST KNOWN — refresh failed" : ""}
          </p>
        )}
        <div className="flex flex-wrap gap-2 mt-3">
          <button type="button" className="action" onClick={refresh}>Refresh snapshot</button>
          <button
            type="button"
            className="action"
            disabled={gpuAvailable !== true || !data?.assets.length}
            aria-pressed={show3d}
            onClick={() => setShow3d((value) => !value)}
          >
            {show3d ? "Close 3D schematic" : "Open 3D schematic"}
          </button>
          <Link href="/asset-graph" className="action">Open 2D asset graph</Link>
        </div>
        {gpuAvailable === false && <p>WebGL unavailable. The equipment list and graph remain usable.</p>}
      </header>

      {error && (
        <div role="alert" className="panel">
          {error} {stale ? "Showing last known snapshot." : ""}
          <button type="button" onClick={refresh}>Retry</button>
        </div>
      )}
      {loading && !data && <p role="status">Loading equipment snapshot…</p>}
      {!loading && data?.assets.length === 0 && <p role="status">No registered equipment in this view.</p>}

      {show3d && data && data.assets.length > 0 && (
        <section ref={sceneRegion} className="panel" aria-label="Optional 3D schematic">
          <p className="text-xs mb-2">
            Spheres indicate recorded activation priority. Gray does not imply equipment health.
            Lines are registered links; no flow is inferred.
          </p>
          <div className="h-[360px] md:h-[510px] min-w-0 overflow-hidden rounded-lg">
            {visible ? (
              <TwinCanvas
                snapshot={data}
                selected={selected}
                stale={stale}
                onSelect={selectAsset}
              />
            ) : (
              <p>3D rendering paused while not visible.</p>
            )}
          </div>
          {reduced && <p className="text-xs">Reduced motion: static 3D controls enabled.</p>}
        </section>
      )}

      {data && (
        <section className="panel" aria-label="Equipment list">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr>
                  <th scope="col">Equipment</th>
                  <th scope="col">Recorded state</th>
                  <th scope="col">Open</th>
                  <th scope="col">Unacknowledged</th>
                </tr>
              </thead>
              <tbody>
                {data.assets.map((asset) => (
                  <tr key={asset.asset_id}>
                    <td>
                      <button type="button" aria-pressed={selected === asset.asset_id} onClick={() => selectAsset(asset.asset_id)}>
                        {asset.name} · {asset.asset_id}
                      </button>
                    </td>
                    <td>{stale ? "Last known: " : ""}
                      {asset.critical_count > 0
                        ? "Critical activation"
                        : asset.high_count > 0
                          ? "High-priority activation"
                          : asset.active_count > 0
                            ? "Open activation"
                            : "No open activations"}
                    </td>
                    <td>{asset.active_count}</td>
                    <td>{asset.unacknowledged_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center flex-wrap gap-2 mt-3">
            <button type="button" disabled={offset === 0 || loading} onClick={() => { setSelected(null); setOffset((value) => Math.max(0, value - 24)); }}>
              Previous
            </button>
            <span>
              {data.total === 0 ? 0 : offset + 1}–{Math.min(offset + data.assets.length, data.total)} of {data.total}
            </span>
            <button type="button" disabled={offset + 24 >= data.total || loading} onClick={() => { setSelected(null); setOffset((value) => value + 24); }}>
              Next
            </button>
          </div>
        </section>
      )}

      {selectedAsset && (
        <section className="panel" aria-label="Selected equipment inspector">
          <h2 className="font-semibold">{selectedAsset.name}</h2>
          <dl className="facts">
            <div><dt>Asset ID</dt><dd>{selectedAsset.asset_id}</dd></div>
            <div><dt>Registry type</dt><dd>{selectedAsset.asset_type ?? "Unknown"}</dd></div>
            <div><dt>Registry criticality</dt><dd>{selectedAsset.criticality ?? "Unknown"}</dd></div>
            <div><dt>Critical / high</dt><dd>{selectedAsset.critical_count} / {selectedAsset.high_count}</dd></div>
          </dl>
          <p>Registered relationships are evidence of association, not causation.</p>
        </section>
      )}
    </div>
  );
}
