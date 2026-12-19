"use client";

import { BarChart3 } from "lucide-react";
import Link from "next/link";
import { useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import {
  Bar,
  ComposedChart,
  Line,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, site, hours, csv } from "@/services/api";
import type { BadActor } from "@/types/plant";

export default function BadActorsPage() {
  const reduceMotion = useReducedMotion();
  const [actors, setActors] = useState<BadActor[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getBadActors(site, hours)
      .then((r) => {
        if (!active) return;
        setActors(r.bad_actors);
        setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load bad actors.");
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <BarChart3 className="w-5 h-5 text-[var(--primary)]" /> Bad Actor
          Identification (Pareto)
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Top nuisance and high-recurrence alarm tags ranked by volume and
          operator workload contribution
        </p>
      </div>

      {loading && (
        <p role="status" className="text-xs text-[var(--text-secondary)]">
          Loading bad actors…
        </p>
      )}
      {error && (
        <div role="alert" className="panel text-xs text-[#F05D70]">
          {error}
        </div>
      )}
      {!loading && !error && actors.length === 0 && (
        <p className="text-xs text-[var(--text-secondary)]">
          No bad actor tags found in the selected time range.
        </p>
      )}

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3">
          Pareto Volume &amp; Cumulative Share (%)
        </h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={actors}>
              <CartesianGrid
                strokeDasharray="3 3"
                stroke="rgba(150,190,210,0.08)"
              />
              <XAxis dataKey="tag_name" stroke="#91A5B8" fontSize={11} />
              <YAxis yAxisId="left" stroke="#91A5B8" fontSize={11} />
              <YAxis
                yAxisId="right"
                orientation="right"
                stroke="#FFB547"
                fontSize={11}
                domain={[0, 100]}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0D1B28",
                  borderColor: "rgba(150,190,210,0.2)",
                  fontSize: 12,
                }}
              />
              <Bar
                isAnimationActive={!reduceMotion}
                animationDuration={350}
                yAxisId="left"
                dataKey="occurrences"
                fill="#18D7CB"
                radius={[6, 6, 0, 0]}
              />
              <Line
                isAnimationActive={!reduceMotion}
                animationDuration={350}
                yAxisId="right"
                type="monotone"
                dataKey="cumulative_pct"
                stroke="#FFB547"
                strokeWidth={2}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </AnimatedCard>

      <button className="action" onClick={() => csv("bad-actors", actors)}>
        Export CSV
      </button>
      <AnimatedCard>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Tag</th>
                <th className="py-2 pr-3">Asset</th>
                <th className="py-2 pr-3">Current / prior</th>
                <th>Repeats</th>
                <th>Closed minutes</th>
                <th>After manual change</th>
                <th className="py-2 pr-3">% Volume</th>
                <th className="py-2 pr-3">Avg Interval (min)</th>
                <th className="py-2 pr-3">Flood Contributor</th>
                <th className="py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {actors.map((a) => (
                <tr
                  key={[
                    a.tag_name,
                    a.asset_id ?? "",
                    a.console_id ?? "",
                    a.alarm_type ?? "",
                  ].join("::")}
                >
                  <td className="py-2.5 pr-3 font-semibold text-[var(--primary)]">
                    {a.tag_name}
                  </td>
                  <td className="py-2.5 pr-3">{a.asset_id || "—"}</td>
                  <td className="py-2.5 pr-3 tabular-nums">
                    {a.occurrences} / {a.previous}
                  </td>
                  <td>
                    {a.repeats} · {Math.round(a.repeat_ratio * 100)}%
                  </td>
                  <td>{a.closed_minutes ?? "Unavailable"}</td>
                  <td>{a.since_implementation ?? "No record"}</td>
                  <td className="py-2.5 pr-3 tabular-nums">{a.volume_pct}%</td>
                  <td className="py-2.5 pr-3 tabular-nums">
                    {a.avg_recurrence_interval_min}
                  </td>
                  <td className="py-2.5 pr-3">
                    {a.flood_contributor ? (
                      <span className="px-2 py-0.5 rounded bg-[rgba(240,93,112,0.14)] text-[#F05D70]">
                        Yes
                      </span>
                    ) : (
                      <span className="text-[var(--text-secondary)]">No</span>
                    )}
                  </td>
                  <td className="py-2.5 text-right">
                    <Link
                      href={
                        "/rationalization?tag=" + encodeURIComponent(a.tag_name)
                      }
                      className="text-[var(--primary)] hover:underline"
                    >
                      Propose Rationalization →
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </AnimatedCard>
    </div>
  );
}
