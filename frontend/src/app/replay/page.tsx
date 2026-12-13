"use client";

import { FlaskConical, History, Pause, Play, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, site, hours } from "@/services/api";
import type { AlarmEvent } from "@/types/plant";

export default function IncidentReplayPage() {
  const [events, setEvents] = useState<AlarmEvent[]>([]);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speedMs, setSpeedMs] = useState(700);

  // What-if lab state
  const [end, setEnd] = useState("");
  const [group, setGroup] = useState(0);
  const [baseline, setBaseline] = useState("");
  const [proposal, setProposal] = useState("");
  const [excluded, setExcluded] = useState("");
  const [windowMin, setWindowMin] = useState(5);
  const [onDelaySec, setOnDelaySec] = useState(10);
  const [whatIfResult, setWhatIfResult] = useState<Record<
    string,
    unknown
  > | null>(null);

  useEffect(() => {
    let valid = true;
    setWhatIfResult(null);
    setPlaying(false);
    const bounds = end
      ? {
          start: new Date(Date.parse(end) - hours * 3600000).toISOString(),
          end: new Date(end).toISOString(),
        }
      : { hours };
    api.getEvents({ site_id: site, ...bounds, limit: 500 }).then((r) => {
      if (!valid) return;
      const chronological = [...r.items].reverse();
      setEvents(chronological);
      setCursor(Math.min(5, chronological.length));
    });
    return () => {
      valid = false;
    };
  }, [end]);

  useEffect(() => {
    if (!playing || cursor >= events.length) return;
    const timer = setTimeout(() => {
      setCursor((c) => Math.min(events.length, c + 1));
    }, speedMs);
    return () => clearTimeout(timer);
  }, [playing, cursor, events.length, speedMs]);

  const runSimulation = async () => {
    const res = await api.runWhatIf({
      suppress_chattering_window_minutes: windowMin,
      end: end ? new Date(end).toISOString() : undefined,
      group_seconds: group,
      baseline_seconds: Number(baseline) || undefined,
      proposed_seconds: Number(proposal) || undefined,
      min_on_delay_seconds: onDelaySec,
      exclude_tags: excluded
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
      hours,
    });
    setWhatIfResult(res);
  };

  const replayed = events.slice(0, cursor);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <History className="w-5 h-5 text-[var(--primary)]" /> Incident Replay
          &amp; What-If Lab
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Chronological alarm waterfall replay and simulated rule-impact testing
        </p>
      </div>

      <label className="text-xs block">
        End of {hours}h window (local time, blank for now){" "}
        <input
          type="datetime-local"
          className="field"
          value={end}
          onChange={(e) => setEnd(e.target.value)}
        />
      </label>
      <p className="text-xs">
        Replay shows the latest 500 records. Simulation uses all activations in
        the period.
      </p>
      <label className="text-xs">
        Exclude tags in simulation{" "}
        <input
          className="field"
          placeholder="Comma-separated tags"
          value={excluded}
          onChange={(e) => setExcluded(e.target.value)}
        />
      </label>
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Replay */}
        <AnimatedCard className="lg:col-span-7 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 className="text-sm font-semibold">
              Sequence Replay ({cursor} / {events.length} events)
            </h2>
            <div className="flex items-center gap-2 text-xs">
              <button
                onClick={() => setPlaying((p) => !p)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[var(--primary)] text-[#07111B] font-semibold"
              >
                {playing ? (
                  <Pause className="w-3.5 h-3.5" />
                ) : (
                  <Play className="w-3.5 h-3.5" />
                )}
                {playing ? "Pause" : "Play"}
              </button>
              <button
                onClick={() => {
                  setPlaying(false);
                  setCursor(1);
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
              >
                <RotateCcw className="w-3.5 h-3.5" /> Reset
              </button>
              <select
                value={speedMs}
                onChange={(e) => setSpeedMs(Number(e.target.value))}
                className="px-2.5 py-1.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
              >
                <option value={1000}>1x</option>
                <option value={500}>2x</option>
                <option value={200}>5x</option>
              </select>
            </div>
          </div>

          <input
            type="range"
            min={0}
            max={events.length}
            value={cursor}
            onChange={(e) => setCursor(Number(e.target.value))}
            className="w-full accent-[#18D7CB]"
          />

          <div className="space-y-2 max-h-80 overflow-y-auto text-xs">
            {[...replayed].reverse().map((ev) => (
              <div
                key={ev.event_id}
                className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] flex items-center justify-between"
              >
                <div>
                  <span className="font-semibold text-[var(--primary)]">
                    {ev.tag_name}
                  </span>
                  <span className="text-[var(--text-secondary)] ml-2">
                    {ev.message}
                  </span>
                </div>
                <span className="tabular-nums text-[var(--text-secondary)]">
                  {new Date(ev.occurred_at).toLocaleTimeString()}
                </span>
              </div>
            ))}
          </div>
        </AnimatedCard>

        {/* What-If Lab */}
        <AnimatedCard className="lg:col-span-5 space-y-4" glow>
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">What-If Rule Simulator</h2>
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[rgba(255,181,71,0.14)] text-[#FFB547] text-[11px] font-semibold">
              <FlaskConical className="w-3 h-3" /> SIMULATION ONLY
            </span>
          </div>
          <div className="space-y-3 text-xs">
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Chattering Debounce Window: <strong>{windowMin} min</strong>
              </label>
              <input
                type="range"
                min={0}
                max={30}
                value={windowMin}
                onChange={(e) => setWindowMin(Number(e.target.value))}
                className="w-full accent-[#18D7CB]"
              />
            </div>
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                On-Delay Timer: <strong>{onDelaySec} sec</strong>
              </label>
              <input
                type="range"
                min={0}
                max={120}
                step={5}
                value={onDelaySec}
                onChange={(e) => setOnDelaySec(Number(e.target.value))}
                className="w-full accent-[#18D7CB]"
              />
            </div>
            <label className="block">
              Group messages on the same console, asset and priority for {group}{" "}
              seconds
              <input
                className="w-full accent-teal-400"
                type="range"
                min={0}
                max={600}
                step={10}
                value={group}
                onChange={(e) => setGroup(Number(e.target.value))}
              />
            </label>
            <p>
              Assume a fixed handling time per displayed message. Leave blank to
              omit effort estimates.
            </p>
            <div className="flex gap-3">
              <label>
                Current seconds
                <input
                  type="number"
                  className="field w-full"
                  min={1}
                  max={3600}
                  value={baseline}
                  onChange={(e) => setBaseline(e.target.value)}
                />
              </label>
              <label>
                Proposed seconds
                <input
                  type="number"
                  className="field w-full"
                  min={1}
                  max={3600}
                  value={proposal}
                  onChange={(e) => setProposal(e.target.value)}
                />
              </label>
            </div>
            <button
              onClick={runSimulation}
              className="w-full py-2.5 rounded-lg bg-[#36A9F5] text-[#07111B] font-semibold"
            >
              Simulate Before vs. After Impact
            </button>
          </div>

          {whatIfResult && (
            <div className="p-3.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] space-y-2 text-xs">
              <div className="text-[#FFB547] font-semibold">
                {String(whatIfResult.disclaimer)}
              </div>
              <div className="grid grid-cols-2 gap-2 pt-1">
                <div>
                  Flood minutes · {String(whatIfResult.minutes_before ?? 0)} →{" "}
                  {String(whatIfResult.minutes_after ?? 0)}
                </div>
                <div>
                  Fewer repeats · {String(whatIfResult.repeat_reduction ?? 0)}
                </div>
                <div>Messages grouped {String(whatIfResult.grouped ?? 0)}</div>
                <div>
                  Handling minutes{" "}
                  {String(
                    whatIfResult.handling_minutes_before ?? "unavailable",
                  )}{" "}
                  to{" "}
                  {String(whatIfResult.handling_minutes_after ?? "unavailable")}
                </div>
                <div className="col-span-2">
                  Priority totals{" "}
                  {JSON.stringify(whatIfResult.priorities_before ?? {})} to{" "}
                  {JSON.stringify(whatIfResult.priorities_after ?? {})}
                </div>
                <div>
                  Baseline Events:{" "}
                  <strong>{String(whatIfResult.baseline_events)}</strong>
                </div>
                <div>
                  Simulated Events:{" "}
                  <strong>{String(whatIfResult.simulated_events)}</strong>
                </div>
                <div>
                  Suppressed:{" "}
                  <strong>{String(whatIfResult.events_suppressed)}</strong>
                </div>
                <div>
                  Volume Reduction:{" "}
                  <strong className="text-[#22C98A]">
                    {String(whatIfResult.reduction_pct)}%
                  </strong>
                </div>
              </div>
            </div>
          )}
        </AnimatedCard>
      </div>
    </div>
  );
}
