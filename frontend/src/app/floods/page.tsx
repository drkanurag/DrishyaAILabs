"use client";

import { Activity, Flame } from "lucide-react";
import { useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, site, hours } from "@/services/api";
import type { FloodWindow, OverviewMetrics } from "@/types/plant";

export default function AlarmFloodsPage() {
  const reduceMotion = useReducedMotion();
  const [floods, setFloods] = useState<FloodWindow[]>([]);
  const [threshold, setThreshold] = useState(10);
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [floodsLoading, setFloodsLoading] = useState(true);
  const [floodsError, setFloodsError] = useState<string | null>(null);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setFloodsLoading(true);
    setFloodsError(null);
    setOverviewError(null);

    api
      .getFloods(site, hours)
      .then((f) => {
        if (!active) return;
        setFloods(f.flood_windows);
        setThreshold(f.isa18_threshold_per_10m);
        setFloodsLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setFloodsError(err instanceof Error ? err.message : "Failed to load flood windows.");
        setFloodsLoading(false);
      });

    api
      .getOverview(site, hours)
      .then((o) => {
        if (!active) return;
        setOverview(o);
      })
      .catch((err) => {
        if (!active) return;
        setOverviewError(
          err instanceof Error ? err.message : "Failed to load console workload.",
        );
      });

    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <Activity className="w-5 h-5 text-[#FFB547]" /> Alarm Flood
          Intelligence (ISA-18.2)
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Per-console rolling 10-minute flood windows (threshold: ≥{threshold}{" "}
          alarms / 10 min per operator console)
        </p>
      </div>

      {floodsLoading && (
        <p role="status" className="text-xs text-[var(--text-secondary)]">
          Loading flood windows…
        </p>
      )}
      {floodsError && (
        <div role="alert" className="panel text-xs text-[#F05D70]">
          {floodsError}
        </div>
      )}
      {overviewError && (
        <div role="alert" className="panel text-xs text-[#FFB547]">
          Console workload unavailable: {overviewError}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">
            Per-Console Alarm Rate (Alarms / Hour)
          </h2>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={overview?.console_workload || []}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="rgba(150,190,210,0.08)"
                />
                <XAxis dataKey="console_id" stroke="#91A5B8" fontSize={11} />
                <YAxis stroke="#91A5B8" fontSize={11} />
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
                  dataKey="alarms_per_hour"
                  fill="#FFB547"
                  radius={[6, 6, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">
            Console Workload Assessment
          </h2>
          <div className="space-y-3">
            {(overview?.console_workload || []).map((c) => (
              <div
                key={c.console_id}
                className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)] flex items-center justify-between"
              >
                <div>
                  <div className="text-sm font-semibold">{c.console_id}</div>
                  <div className="text-xs text-[var(--text-secondary)]">
                    {c.total_alarms} alarms in {hours}h
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-sm font-bold tabular-nums">
                    {c.alarms_per_hour} / hr
                  </div>
                  <span className="text-[11px] px-2 py-0.5 rounded bg-[rgba(24,215,203,0.12)] text-[var(--primary)]">
                    {c.isa18_status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </AnimatedCard>
      </div>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3 flex items-center gap-2">
          <Flame className="w-4 h-4 text-[#F05D70]" /> Detected Flood Windows (
          {floodsError || floodsLoading ? "—" : floods.length})
        </h2>
        {floodsLoading ? (
          <p className="text-xs text-[var(--text-secondary)]">
            Loading flood windows…
          </p>
        ) : floodsError ? (
          <p className="text-xs text-[#F05D70]">
            Flood window status is unavailable; do not assume zero floods.
          </p>
        ) : floods.length === 0 ? (
          <p className="text-xs text-[var(--text-secondary)]">
            No rolling 10-minute windows reached the configured entry threshold
            of {threshold} alarms in the current {hours}h period. Simulate
            events on the Overview or Live Feed to trigger a flood window.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-2 pr-3">Console</th>
                  <th className="py-2 pr-3">Start</th>
                  <th className="py-2 pr-3">Duration (min)</th>
                  <th className="py-2 pr-3">Peak 10m Rate</th>
                  <th className="py-2 pr-3">Total Alarms</th>
                  <th className="py-2 pr-3">Repeat Share</th>
                  <th className="py-2">Affected Assets</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {floods.map((f, i) => (
                  <tr key={i}>
                    <td className="py-2.5 pr-3 font-semibold">
                      <a
                        className="text-teal-300"
                        href={
                          "/alarms?" +
                          new URLSearchParams({
                            start: f.window_start,
                            end: f.end_time,
                            console: f.console_id,
                          })
                        }
                      >
                        {f.console_id} · {f.active ? "Active" : "Ended"} · #
                        {f.episode}
                      </a>
                      <p>
                        {Object.entries(f.priorities)
                          .map(([key, n]) => key + " " + n)
                          .join(" · ")}
                      </p>
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums">
                      {new Date(f.start_time).toLocaleString()}
                    </td>
                    <td className="py-2.5 pr-3">{f.duration_minutes}</td>
                    <td className="py-2.5 pr-3 text-[#F05D70] font-semibold">
                      {f.peak_10m_rate}
                    </td>
                    <td className="py-2.5 pr-3">{f.alarm_count}</td>
                    <td className="py-2.5 pr-3">
                      {f.repeated_alarm_contribution_pct}%
                    </td>
                    <td className="py-2.5">
                      {f.affected_assets.join(", ") || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </AnimatedCard>
    </div>
  );
}
