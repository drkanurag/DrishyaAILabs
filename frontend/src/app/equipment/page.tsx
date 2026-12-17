"use client";

import { Boxes, Link2, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { LoadError, useData } from "@/components/ui/Workspace";
import { hours, request } from "@/services/api";

type Asset = {
  asset_id: string;
  name: string;
  asset_type: string;
  criticality: string;
  unit_name: string | null;
  console_id: string | null;
};

type Detail = {
  asset: Asset;
  alarm_tags: Array<{
    tag_name: string;
    alarm_type: string;
    default_priority: string;
    sop_reference: string | null;
  }>;
  incidents: Array<{ incident_id: string; title: string; status: string }>;
  relationships: Array<{
    relationship_id: string;
    source_asset_id: string;
    target_asset_id: string;
    relationship_type: string;
  }>;
  first_activations: Array<{
    source: string;
    target: string;
    relationship: string;
    lag_seconds: number | null;
  }>;
};

export default function EquipmentPage() {
  const { data, error: listError, refresh } = useData<{ items: Asset[] }>("assets");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");

  const assets = useMemo(() => data?.items ?? [], [data]);
  const filtered = assets.filter((asset) => {
    const text = query.trim().toLowerCase();
    if (!text) return true;
    return (
      asset.name.toLowerCase().includes(text) ||
      asset.asset_id.toLowerCase().includes(text) ||
      (asset.unit_name || "").toLowerCase().includes(text)
    );
  });

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    let live = true;
    setError("");
    request<Detail>(
      `/api/v1/assets/${encodeURIComponent(selected)}/relationships?hours=${hours}`,
    )
      .then((result) => live && setDetail(result))
      .catch(() => live && setError("Equipment details are unavailable."));
    return () => {
      live = false;
    };
  }, [selected]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <Boxes className="w-5 h-5 text-[var(--primary)]" /> Equipment
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Find equipment by name, asset ID or unit. Alarm tags, incidents and
          relationships come from the plant record.
        </p>
      </div>

      {listError && <LoadError error={listError} retry={refresh} />}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-5">
        <AnimatedCard className="lg:col-span-2">
          <label className="text-xs text-[var(--text-secondary)]">
            Search equipment
            <span className="relative block mt-1">
              <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-[var(--text-secondary)]" />
              <input
                className="field w-full"
                style={{ paddingLeft: 34 }}
                placeholder="Name, asset ID or unit"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </span>
          </label>
          <ul className="mt-3 space-y-1 max-h-[28rem] overflow-y-auto">
            {filtered.map((asset) => (
              <li key={asset.asset_id}>
                <button
                  onClick={() => setSelected(asset.asset_id)}
                  aria-pressed={selected === asset.asset_id}
                  className={`w-full text-left px-3 py-2.5 rounded-lg border text-xs min-h-11 ${
                    selected === asset.asset_id
                      ? "border-[rgba(24,215,203,0.4)] bg-[rgba(24,215,203,0.10)] text-[var(--primary)]"
                      : "border-[var(--border)] bg-[var(--surface)]"
                  }`}
                >
                  <span className="font-semibold">{asset.name}</span>
                  <span className="block text-[var(--text-secondary)] mt-0.5">
                    {asset.asset_id} · {asset.asset_type} ·{" "}
                    {asset.unit_name || "No unit"}
                  </span>
                </button>
              </li>
            ))}
            {data && filtered.length === 0 ? (
              <li className="text-xs text-[var(--text-secondary)] px-1 py-2">
                No equipment matches “{query}”. Clear the search to see the
                whole list.
              </li>
            ) : null}
          </ul>
        </AnimatedCard>

        <div className="lg:col-span-3 space-y-4">
          {!selected ? (
            <AnimatedCard>
              <h2 className="text-sm font-semibold">Select an item</h2>
              <p className="text-xs text-[var(--text-secondary)] mt-1">
                Choose equipment on the left. Use the asset graph for the visual
                view, or read the same information as lists here.
              </p>
            </AnimatedCard>
          ) : null}

          {error ? (
            <div role="alert" className="panel p-4 text-sm text-[#F05D70]">
              {error}
            </div>
          ) : null}

          {detail ? (
            <>
              <AnimatedCard>
                <h2 className="text-sm font-semibold">{detail.asset.name}</h2>
                <dl className="grid grid-cols-2 gap-2 mt-2 text-xs">
                  <div>
                    <dt className="text-[var(--text-secondary)]">Asset ID</dt>
                    <dd>{detail.asset.asset_id}</dd>
                  </div>
                  <div>
                    <dt className="text-[var(--text-secondary)]">Type</dt>
                    <dd>{detail.asset.asset_type}</dd>
                  </div>
                  <div>
                    <dt className="text-[var(--text-secondary)]">Unit</dt>
                    <dd>{detail.asset.unit_name || "Not recorded"}</dd>
                  </div>
                  <div>
                    <dt className="text-[var(--text-secondary)]">Console</dt>
                    <dd>{detail.asset.console_id || "Not recorded"}</dd>
                  </div>
                  <div>
                    <dt className="text-[var(--text-secondary)]">
                      Criticality
                    </dt>
                    <dd>{detail.asset.criticality}</dd>
                  </div>
                  <div>
                    <dt className="text-[var(--text-secondary)]">Alarm tags</dt>
                    <dd>{detail.alarm_tags.length}</dd>
                  </div>
                </dl>
                {detail.asset.asset_id ? (
                  <a
                    className="inline-block mt-3 text-xs text-[var(--primary)]"
                    href={
                      "/alarms?asset=" +
                      encodeURIComponent(detail.asset.asset_id)
                    }
                  >
                    Open alarms for this equipment →
                  </a>
                ) : null}
              </AnimatedCard>

              <AnimatedCard>
                <h2 className="text-sm font-semibold">Connected alarm tags</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left mt-2">
                    <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                      <tr>
                        <th className="py-2 pr-3">Tag</th>
                        <th className="py-2 pr-3">Type</th>
                        <th className="py-2 pr-3">Priority</th>
                        <th className="py-2">Procedure</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]">
                      {detail.alarm_tags.map((tag) => (
                        <tr key={tag.tag_name}>
                          <td className="py-2 pr-3 font-medium">
                            {tag.tag_name}
                          </td>
                          <td className="py-2 pr-3">{tag.alarm_type}</td>
                          <td className="py-2 pr-3">{tag.default_priority}</td>
                          <td className="py-2">
                            {tag.sop_reference || "Not recorded"}
                          </td>
                        </tr>
                      ))}
                      {detail.alarm_tags.length === 0 ? (
                        <tr>
                          <td
                            colSpan={4}
                            className="py-2 text-[var(--text-secondary)]"
                          >
                            No tags are recorded for this equipment.
                          </td>
                        </tr>
                      ) : null}
                    </tbody>
                  </table>
                </div>
              </AnimatedCard>

              <AnimatedCard>
                <h2 className="text-sm font-semibold flex items-center gap-2">
                  <Link2 className="w-4 h-4" /> Related equipment
                </h2>
                <ul className="text-xs space-y-1.5 mt-2">
                  {detail.relationships.map((rel) => (
                    <li key={rel.relationship_id}>
                      {rel.source_asset_id} → {rel.target_asset_id} (
                      {rel.relationship_type})
                    </li>
                  ))}
                  {detail.relationships.length === 0 ? (
                    <li className="text-[var(--text-secondary)]">
                      No relationship is recorded for this equipment.
                    </li>
                  ) : null}
                </ul>
                <a
                  className="inline-block mt-3 text-xs text-[var(--primary)]"
                  href="/asset-graph"
                >
                  Open the visual asset graph →
                </a>
              </AnimatedCard>

              <AnimatedCard>
                <h2 className="text-sm font-semibold">Incident history</h2>
                <ul className="text-xs space-y-1.5 mt-2">
                  {detail.incidents.map((incident) => (
                    <li key={incident.incident_id}>
                      {incident.title} · {incident.status}
                    </li>
                  ))}
                  {detail.incidents.length === 0 ? (
                    <li className="text-[var(--text-secondary)]">
                      No incident is recorded for this equipment.
                    </li>
                  ) : null}
                </ul>
              </AnimatedCard>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
