"use client";

import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { GitBranch, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, site, hours } from "@/services/api";

const TYPE_COLORS: Record<string, string> = {
  plant: "#18D7CB",
  unit: "#36A9F5",
  asset: "#22C98A",
  tag: "#FFB547",
  incident: "#F05D70",
};

import { usePathname } from "next/navigation";
import { Facts, useData } from "@/components/ui/Workspace";
type Activation = { event_id: string; occurred_at: string; tag_name: string };
function Timing({ asset }: { asset: string }) {
  const { data } = useData<{
    first_activations: {
      source: string;
      target: string;
      relationship: string;
      source_event: Activation | null;
      target_event: Activation | null;
      lag_seconds: number | null;
    }[];
  }>("assets/" + encodeURIComponent(asset) + "/relationships?hours=" + hours);
  if (!data) return <p role="status">Loading event order...</p>;
  return (
    <div className="space-y-3">
      <h3 className="font-semibold">First activations in {hours}h</h3>
      {!data.first_activations.length && <p>No registered neighbors.</p>}
      {data.first_activations.map((pair, i) => (
        <details key={i}>
          <summary className="text-teal-300">
            {pair.source} {pair.relationship.replaceAll("_", " ").toLowerCase()}{" "}
            {pair.target}
          </summary>
          <p>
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
                <a
                  className="block text-teal-300"
                  key={e.event_id}
                  href={"/alarms?tag=" + encodeURIComponent(e.tag_name)}
                >
                  {e.tag_name} &middot;{" "}
                  {new Date(e.occurred_at).toLocaleString()}
                </a>
              ),
          )}
        </details>
      ))}
    </div>
  );
}
export default function AssetGraphPage() {
  const twin = usePathname() === "/twin";
  const [rawNodes, setRawNodes] = useState<Array<Record<string, unknown>>>([]);
  const [rawEdges, setRawEdges] = useState<Array<Record<string, unknown>>>([]);
  const [selectedNode, setSelectedNode] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [search, setSearch] = useState("");
  const [relation, setRelation] = useState("");
  const [typeFilter, setTypeFilter] = useState("ALL");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setError(null);
    setRawNodes([]);
    setRawEdges([]);
    api.getPlantGraph(site, { signal: controller.signal, failureScope: "local" })
      .then((graph) => {
        if (!active) return;
        setRawNodes(graph.nodes);
        setRawEdges(graph.edges);
      })
      .catch((failure) => {
        if (!active || controller.signal.aborted) return;
        setError(failure instanceof Error ? failure.message : "Asset graph unavailable");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [site, retryTick]);

  const { nodes, edges } = useMemo(() => {
    const colX: Record<string, number> = {
      plant: 40,
      unit: 280,
      asset: 540,
      tag: 820,
      incident: 1100,
    };
    const counts: Record<string, number> = {};

    const filtered = rawNodes.filter((n) => {
      if (twin && ["tag", "incident", "plant"].includes(String(n.type)))
        return false;
      const t = String(n.type || "asset");
      const label = (String(n.id) + " " + String(n.label || "")).toLowerCase();
      return (
        (typeFilter === "ALL" || t === typeFilter) &&
        (!search || label.includes(search.toLowerCase()))
      );
    });

    const visibleIds = new Set(filtered.map((n) => String(n.id)));

    const flowNodes: Node[] = filtered.map((n) => {
      const t = String(n.type || "asset");
      counts[t] = (counts[t] || 0) + 1;
      const color = TYPE_COLORS[t] || "#36A9F5";
      return {
        id: String(n.id),
        position: { x: colX[t] ?? 500, y: (counts[t] - 1) * 95 + 30 },
        data: { label: `${t.toUpperCase()}: ${String(n.label)}`, raw: n },
        style: {
          background: "#0D1B28",
          color: "#F3F7FA",
          border: `1.5px solid ${color}`,
          borderRadius: 10,
          padding: "8px 12px",
          fontSize: 11,
          width: 210,
        },
      };
    });

    const flowEdges: Edge[] = rawEdges
      .filter(
        (e) =>
          (!relation || e.label === relation) &&
          visibleIds.has(String(e.source)) &&
          visibleIds.has(String(e.target)),
      )
      .map((e) => ({
        id: String(e.id),
        source: String(e.source),
        target: String(e.target),
        label: String(e.label || ""),
        animated: false,
        style: { stroke: "#18D7CB" },
        labelStyle: { fill: "#91A5B8", fontSize: 10 },
      }));

    return { nodes: flowNodes, edges: flowEdges };
  }, [rawNodes, rawEdges, search, typeFilter, relation, twin]);

  return (
    <div className="space-y-4">
      {loading && <p role="status" className="panel">Loading asset topology…</p>}
      {error && (
        <div role="alert" className="panel">
          {error}
          <button type="button" className="action ml-3" onClick={() => setRetryTick((value) => value + 1)}>
            Retry
          </button>
        </div>
      )}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <GitBranch className="w-5 h-5 text-[var(--primary)]" />{" "}
            {twin ? "Digital Twin" : "Plant Memory Graph"}
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Interactive topology: Plant → Process Unit → Equipment → Alarm Tags
            → Historical Incidents · Registry links only
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Relationship"
            className="field"
            value={relation}
            onChange={(e) => setRelation(e.target.value)}
          >
            <option value="">All relationships</option>
            {[
              ...new Set(
                rawEdges
                  .filter((e) => !twin || e.provenance || e.label === "HOUSES")
                  .map((e) => String(e.label)),
              ),
            ].map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs">
            <Search className="w-3.5 h-3.5 text-[var(--text-secondary)]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search node..."
              className="bg-transparent focus:outline-none w-36"
            />
          </div>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="px-3 py-1.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
          >
            <option value="ALL">All Types</option>
            <option value="plant">Plant</option>
            <option value="unit">Process Unit</option>
            <option value="asset">Equipment</option>
            <option value="tag">Alarm Tag</option>
            <option value="incident">Incident</option>
          </select>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <AnimatedCard className="lg:col-span-9 p-0 overflow-hidden h-[560px]">
          <ReactFlow
            nodesDraggable={false}
            nodesConnectable={false}
            nodes={nodes}
            edges={edges}
            fitView
            onNodeClick={(_, node) =>
              setSelectedNode(
                (node.data as { raw?: Record<string, unknown> })?.raw || null,
              )
            }
          >
            <Background color="rgba(150,190,210,0.12)" gap={20} />
            <Controls />
            {!twin && (
              <MiniMap
                style={{ backgroundColor: "#07111B" }}
                nodeColor="#18D7CB"
              />
            )}
          </ReactFlow>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-3">
          <h2 className="text-sm font-semibold mb-3">
            Selected Node Inspector
          </h2>
          <select
            className="field w-full mb-3"
            aria-label="Inspect equipment"
            value={
              selectedNode?.type === "asset" ? String(selectedNode.id) : ""
            }
            onChange={(e) =>
              setSelectedNode(
                rawNodes.find((n) => n.id === e.target.value) || null,
              )
            }
          >
            <option value="">Choose equipment</option>
            {rawNodes
              .filter((n) => n.type === "asset")
              .map((n) => (
                <option value={String(n.id)} key={String(n.id)}>
                  {String(n.id)}
                </option>
              ))}
          </select>
          {selectedNode ? (
            <div className="space-y-2 text-xs">
              <div className="px-2 py-0.5 inline-block rounded bg-[rgba(24,215,203,0.14)] text-[var(--primary)] font-semibold uppercase">
                {String(selectedNode.type)}
              </div>
              <div className="text-base font-bold">
                {String(selectedNode.label)}
              </div>
              <Facts items={selectedNode.data as Record<string, unknown>} />
              {selectedNode.type === "asset" && (
                <div className="space-y-2">
                  <a
                    className="text-teal-300 block"
                    href={
                      "/predictions?asset=" +
                      encodeURIComponent(String(selectedNode.id))
                    }
                  >
                    Review recurrence
                  </a>
                  <a
                    className="text-teal-300 block"
                    href={
                      "/copilot?asset=" +
                      encodeURIComponent(String(selectedNode.id))
                    }
                  >
                    Investigate dependencies
                  </a>
                  <Timing
                    key={String(selectedNode.id)}
                    asset={String(selectedNode.id)}
                  />
                  <p>
                    Registry paths show possible connections. Timing alone
                    cannot establish propagation.
                  </p>
                </div>
              )}
              {selectedNode.type === "asset" && (
                <a
                  className="text-teal-300"
                  href={
                    "/alarms?asset=" +
                    encodeURIComponent(String(selectedNode.id))
                  }
                >
                  Inspect alarm history
                </a>
              )}
            </div>
          ) : (
            <p className="text-xs text-[var(--text-secondary)]">
              Click any node in the Plant Memory Graph to inspect its metadata,
              connected SOPs, and incident history.
            </p>
          )}
        </AnimatedCard>
      </div>
    </div>
  );
}
