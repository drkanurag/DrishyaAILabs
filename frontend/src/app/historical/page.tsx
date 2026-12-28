"use client";

import { History } from "lucide-react";
import { useReducedMotion } from "motion/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import {
  api,
  type HistoricalChattering,
  type HistoricalEvents,
  type HistoricalFloods,
  type HistoricalMarkov,
  type HistoricalOverview,
  type HistoricalTags,
  type HistoricalTimeline,
} from "@/services/api";

const PRESETS = [
  { label: "All records", days: 0 },
  { label: "Last 12 months", days: 365 },
  { label: "Last 3 months", days: 90 },
  { label: "Last 30 days", days: 30 },
];

function subtractDaysFromNaive(value: string, days: number) {
  const [date, time = "00:00:00"] = value.replace("T", " ").split(" ");
  const [year, month, day] = date.split("-").map(Number);
  const [hour, minute, second] = time.split(":").map(Number);
  const shifted = new Date(
    Date.UTC(year, month - 1, day - days, hour, minute, second || 0),
  );
  return shifted.toISOString().slice(0, 19).replace("T", " ");
}

const TOOLTIP = {
  backgroundColor: "var(--surface)",
  borderColor: "var(--border)",
  color: "var(--text-primary)",
  fontSize: 12,
};

function formatNumber(value: number) {
  return value.toLocaleString();
}

export default function HistoricalAlarmAnalyticsPage() {
  const reduceMotion = useReducedMotion();
  const { siteId } = useSession();
  const [preset, setPreset] = useState(0);
  const [alarmGroup, setAlarmGroup] = useState("");
  const [alarmType, setAlarmType] = useState("");
  const [severity, setSeverity] = useState("");
  const [tag, setTag] = useState("");
  const [debouncedTag, setDebouncedTag] = useState("");
  const [order, setOrder] = useState<"desc" | "asc">("desc");
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedTag(tag.trim()), 250);
    return () => clearTimeout(timer);
  }, [tag]);
  const [eventOffset, setEventOffset] = useState(0);
  const [eventSort, setEventSort] = useState("occurred_at");
  const [eventOrder, setEventOrder] = useState<"asc" | "desc">("asc");
  const [selectedRevision, setSelectedRevision] = useState<{
    siteId: string;
    id: string;
    coverageEnd: string | null;
    coverageEndExclusive: string | null;
  } | null>(null);
  const [statusTick, setStatusTick] = useState(0);
  const [overviewTick, setOverviewTick] = useState(0);
  const [timelineTick, setTimelineTick] = useState(0);
  const [hoursTick, setHoursTick] = useState(0);
  const [tagsTick, setTagsTick] = useState(0);
  const [floodsTick, setFloodsTick] = useState(0);
  const [chatteringTick, setChatteringTick] = useState(0);
  const [markovTick, setMarkovTick] = useState(0);
  const [eventTick, setEventTick] = useState(0);
  const [floodsOpen, setFloodsOpen] = useState(false);
  const [chatteringOpen, setChatteringOpen] = useState(false);
  const [markovOpen, setMarkovOpen] = useState(false);

  const loadStatus = useCallback(
    (signal: AbortSignal) =>
      api.datasetStatus(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );
  const statusRes = useScopedResource(
    JSON.stringify(["dataset-status", siteId]),
    Boolean(siteId),
    loadStatus,
    statusTick,
  );

  const observedRevision = useMemo(() => {
    const id = statusRes.data?.historical.active_revision_id ?? null;
    if (!id || !siteId) return null;
    return {
      siteId,
      id,
      coverageEnd: statusRes.data?.historical.coverage_end ?? null,
      coverageEndExclusive:
        statusRes.data?.historical.coverage_end_exclusive ?? null,
    };
  }, [statusRes.data, siteId]);

  // Reset selected revision when switching sites; initialize once when observed
  // without silently switching an already-displayed revision.
  useEffect(() => {
    setSelectedRevision((prev) => {
      if (prev && prev.siteId === siteId) return prev;
      return null;
    });
    setEventOffset(0);
  }, [siteId]);

  useEffect(() => {
    if (!observedRevision) return;
    setSelectedRevision((prev) => {
      if (prev && prev.siteId === observedRevision.siteId) return prev;
      return observedRevision;
    });
  }, [observedRevision]);

  // Refresh revision metadata on tab focus, visibility return, and bounded 60s
  // interval while visible so operators discover new active revisions safely.
  useEffect(() => {
    if (!siteId) return;
    const poll = () => {
      if (document.visibilityState === "visible") {
        setStatusTick((n) => n + 1);
      }
    };
    window.addEventListener("focus", poll);
    document.addEventListener("visibilitychange", poll);
    const timer = setInterval(poll, 60000);
    return () => {
      window.removeEventListener("focus", poll);
      document.removeEventListener("visibilitychange", poll);
      clearInterval(timer);
    };
  }, [siteId]);

  const activeSelection =
    selectedRevision && selectedRevision.siteId === siteId
      ? selectedRevision
      : null;
  const revisionId = activeSelection?.id ?? null;
  const coverageEnd = activeSelection?.coverageEnd ?? null;
  const coverageEndExclusive = activeSelection?.coverageEndExclusive ?? null;
  const newRevisionAvailable =
    activeSelection !== null &&
    observedRevision !== null &&
    observedRevision.siteId === siteId &&
    activeSelection.id !== observedRevision.id;
  const latestImportId = statusRes.data?.latest_import?.import_id ?? null;
  const hasNewerImport =
    Boolean(latestImportId) &&
    Boolean(revisionId) &&
    latestImportId !== revisionId &&
    !newRevisionAvailable;

  const switchRevision = useCallback(() => {
    if (!newRevisionAvailable || !observedRevision) return;
    setSelectedRevision(observedRevision);
    setEventOffset(0);
  }, [newRevisionAvailable, observedRevision]);

  const presetNeedsCoverage = PRESETS[preset].days > 0;
  const coverageReady =
    !presetNeedsCoverage ||
    (Boolean(coverageEnd) && Boolean(coverageEndExclusive));
  const revisionReady =
    Boolean(siteId) && Boolean(revisionId) && coverageReady;

  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (revisionId) params.set("revision_id", revisionId);
    const days = PRESETS[preset].days;
    if (days > 0 && coverageEnd && coverageEndExclusive) {
      const end = coverageEnd.replace("T", " ");
      params.set("start", subtractDaysFromNaive(end, days));
      params.set("end", coverageEndExclusive);
    }
    if (alarmGroup) params.set("alarm_group", alarmGroup);
    if (alarmType) params.set("alarm_type", alarmType);
    if (severity) params.set("severity", severity);
    if (debouncedTag) params.set("tag", debouncedTag);
    return params.toString();
  }, [
    revisionId,
    preset,
    coverageEnd,
    coverageEndExclusive,
    alarmGroup,
    alarmType,
    severity,
    debouncedTag,
  ]);
  const plantWideQuery = useMemo(() => {
    const params = new URLSearchParams(query);
    ["tag", "alarm_group", "alarm_type", "severity", "plant_area", "shift"].forEach(
      (key) => params.delete(key),
    );
    return params.toString();
  }, [query]);

  const baseKey = JSON.stringify([siteId, revisionId, query]);
  const loadOverview = useCallback(
    (signal: AbortSignal): Promise<HistoricalOverview> =>
      api.historicalOverview(query, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, siteId],
  );
  const loadTimeline = useCallback(
    (signal: AbortSignal): Promise<HistoricalTimeline> =>
      api.historicalTimeline(query, "month", siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, siteId],
  );
  const loadHours = useCallback(
    (signal: AbortSignal): Promise<HistoricalTimeline> =>
      api.historicalTimeline(query, "hour", siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, siteId],
  );
  const loadTags = useCallback(
    (signal: AbortSignal): Promise<HistoricalTags> =>
      api.historicalTags(query, 10, order, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, order, siteId],
  );
  const loadFloods = useCallback(
    (signal: AbortSignal): Promise<HistoricalFloods> =>
      api.historicalFloods(plantWideQuery, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [plantWideQuery, siteId],
  );
  const loadChattering = useCallback(
    (signal: AbortSignal): Promise<HistoricalChattering> =>
      api.historicalChattering(plantWideQuery, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [plantWideQuery, siteId],
  );
  const loadMarkov = useCallback(
    (signal: AbortSignal): Promise<HistoricalMarkov> =>
      api.historicalMarkov(
        siteId,
        { signal, suppressGlobalError: true },
        revisionId,
      ),
    [siteId, revisionId],
  );
  const loadEvents = useCallback(
    (signal: AbortSignal): Promise<HistoricalEvents> =>
      api.historicalEvents(query, 50, eventOffset, eventSort, eventOrder, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, eventOffset, eventSort, eventOrder, siteId],
  );

  const plantWideKey = JSON.stringify([siteId, revisionId, plantWideQuery]);
  const overviewRes = useScopedResource(baseKey, revisionReady, loadOverview, overviewTick);
  const timelineRes = useScopedResource(baseKey, revisionReady, loadTimeline, timelineTick);
  const hoursRes = useScopedResource(baseKey, revisionReady, loadHours, hoursTick);
  const tagsRes = useScopedResource(JSON.stringify([baseKey, order]), revisionReady, loadTags, tagsTick);
  const floodsRes = useScopedResource(plantWideKey, revisionReady && floodsOpen, loadFloods, floodsTick);
  const chatteringRes = useScopedResource(plantWideKey, revisionReady && chatteringOpen, loadChattering, chatteringTick);
  const markovRes = useScopedResource(
    JSON.stringify([siteId, revisionId]),
    Boolean(siteId) && Boolean(revisionId) && markovOpen,
    loadMarkov,
    markovTick,
  );
  const eventsRes = useScopedResource(
    JSON.stringify([baseKey, eventOffset, eventSort, eventOrder]),
    revisionReady,
    loadEvents,
    eventTick,
  );

  const overview = overviewRes.data;
  const timeline = timelineRes.data;
  const hours = hoursRes.data;
  const tags = tagsRes.data;
  const floods = floodsRes.data;
  const chattering = chatteringRes.data;
  const markov = markovRes.data;
  const events = eventsRes.data;
  const loading = overviewRes.pending && !overview;
  const error = overviewRes.error || (!revisionId ? statusRes.error : null) || "";
  const eventError = eventsRes.error || "";
  const setRetry = (fn: (n: number) => number) => {
    setStatusTick(fn);
    setOverviewTick(fn);
    setTimelineTick(fn);
    setHoursTick(fn);
    setTagsTick(fn);
    if (floodsOpen) setFloodsTick(fn);
    if (chatteringOpen) setChatteringTick(fn);
    if (markovOpen) setMarkovTick(fn);
    setEventTick(fn);
  };
  const setEventRetry = setEventTick;

  const resetFilter = (apply: () => void) => {
    setEventOffset(0);
    apply();
  };

  const monthly = (timeline?.points || []).map((p) => ({
    bucket: String(p.bucket),
    count: p.count,
  }));
  const severityData = (overview?.severity || []).map((s) => ({
    severity: "S" + s.severity,
    count: s.count,
  }));
  const typeData = (overview?.alarm_types || []).map((t) => ({
    type: t.alarm_type,
    count: t.count,
  }));
  const shiftData = hours?.shift_totals || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <History className="w-5 h-5 text-[var(--primary)]" /> Historical
            Alarm Analytics
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            {overview
              ? `HISTORICAL CASE DATA · revision ${revisionId || "—"} · ${formatNumber(overview.totals.records)} records · ${formatNumber(overview.totals.unique_tags)} tags · ${overview.range.first_at || "—"} to ${overview.range.last_at || "—"}`
              : "Imported SAGD workbook records, separate from live alarms"}
          </p>
          {newRevisionAvailable && observedRevision ? (
            <div
              role="status"
              className="mt-2 px-3 py-2 rounded border border-[var(--primary)]/50 bg-[rgba(24,215,203,0.08)] text-xs flex flex-wrap items-center gap-3"
            >
              <span>
                New dataset revision available ({observedRevision.id}). Still
                showing pinned revision {revisionId}.
              </span>
              <button
                type="button"
                className="px-2.5 py-1 rounded border border-[var(--primary)] text-[var(--primary)] font-medium"
                onClick={switchRevision}
              >
                Switch revision
              </button>
            </div>
          ) : hasNewerImport ? (
            <p className="text-[11px] text-[var(--warning)] mt-1">
              A newer import ({latestImportId}) exists than the pinned active
              revision ({revisionId}).{" "}
              <button
                type="button"
                className="underline"
                onClick={() => setStatusTick((n) => n + 1)}
              >
                Check status
              </button>
            </p>
          ) : null}
          {statusRes.error && revisionId ? (
            <p role="alert" className="text-[11px] text-[var(--warning)] mt-1">
              Revision metadata check failed ({statusRes.error}). Keeping pinned
              revision {revisionId}.
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1.5">
            Range
            <select
              aria-label="Historical range"
              className="field"
              value={preset}
              onChange={(e) => resetFilter(() => setPreset(Number(e.target.value)))}
            >
              {PRESETS.map((p, index) => (
                <option key={p.label} value={index}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <select
            aria-label="Alarm group"
            className="field"
            value={alarmGroup}
            onChange={(e) => resetFilter(() => setAlarmGroup(e.target.value))}
          >
            <option value="">All groups</option>
            {(tags?.groups || []).map((g) => (
              <option key={g.alarm_group} value={g.alarm_group}>
                {g.alarm_group}
              </option>
            ))}
          </select>
          <select
            aria-label="Alarm type"
            className="field"
            value={alarmType}
            onChange={(e) => resetFilter(() => setAlarmType(e.target.value))}
          >
            <option value="">All types</option>
            {(overview?.alarm_types || []).map((t) => (
              <option key={t.alarm_type} value={t.alarm_type}>
                {t.alarm_type}
              </option>
            ))}
          </select>
          <select
            aria-label="Severity"
            className="field"
            value={severity}
            onChange={(e) => resetFilter(() => setSeverity(e.target.value))}
          >
            <option value="">All severities</option>
            {[1, 2, 3, 4].map((s) => (
              <option key={s} value={s}>
                Severity {s}
              </option>
            ))}
          </select>
          <input
            aria-label="Alarm tag"
            className="field"
            placeholder="Tag"
            value={tag}
            onChange={(e) => resetFilter(() => setTag(e.target.value))}
          />
        </div>
      </div>

      {error ? (
        <div role="alert" className="panel p-4 text-sm">
          <p className="text-[var(--danger)]">{error}</p>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Import the authorized workbook in Data Health, or check that the
            backend is reachable.
          </p>
          <button
            className="mt-3 px-3 py-1.5 rounded border border-[var(--border)] text-xs"
            onClick={() => setRetry((value) => value + 1)}
          >
            Retry
          </button>
        </div>
      ) : null}

      {!error && overview && overview.totals.records === 0 ? (
        <div className="panel p-6 text-sm">
          <h2 className="font-semibold">No historical records in this range</h2>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            The workbook may not be imported, or the selected filters match no
            rows. Open Data Health to check the import, or clear the filters.
          </p>
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        {[
          ["Historical records", overview?.totals.records ?? 0],
          ["Unique tags", overview?.totals.unique_tags ?? 0],
          ["Evaporator records", overview?.totals.evaporator_records ?? 0],
          [
            "Flood time",
            floods?.time_in_flood_percent === null ||
            floods?.time_in_flood_percent === undefined
              ? "Not measured"
              : floods.time_in_flood_percent.toFixed(2) + " %",
          ],
        ].map(([label, value]) => (
          <AnimatedCard key={String(label)}>
            <div className="text-xs text-[var(--text-secondary)]">{label}</div>
            <div className="text-2xl font-bold mt-2 tabular-nums">
              {loading ? "…" : typeof value === "number" ? formatNumber(value) : value}
            </div>
          </AnimatedCard>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <AnimatedCard className="lg:col-span-2">
          <h2 className="text-sm font-semibold mb-1">Monthly alarm volume</h2>
          <p className="text-[11px] text-[var(--text-secondary)] mb-3">
            {timeline?.range.first_at || "—"} to {timeline?.range.last_at || "—"}
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={monthly}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(150,190,210,0.08)" />
                <XAxis dataKey="bucket" stroke="#91A5B8" fontSize={10} />
                <YAxis stroke="#91A5B8" fontSize={10} />
                <Tooltip contentStyle={TOOLTIP} />
                <Area
                  type="monotone"
                  dataKey="count"
                  stroke="#18D7CB"
                  fill="rgba(24,215,203,0.18)"
                  isAnimationActive={!reduceMotion}
                  animationDuration={350}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">Severity distribution</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={severityData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(150,190,210,0.08)" />
                <XAxis dataKey="severity" stroke="#91A5B8" fontSize={11} />
                <YAxis stroke="#91A5B8" fontSize={11} />
                <Tooltip contentStyle={TOOLTIP} />
                <Bar
                  dataKey="count"
                  fill="#36A9F5"
                  radius={[6, 6, 0, 0]}
                  isAnimationActive={!reduceMotion}
                  animationDuration={300}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">Shift load (06:00 shift start)</h2>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={shiftData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(150,190,210,0.08)" />
                <XAxis dataKey="shift" stroke="#91A5B8" fontSize={11} />
                <YAxis stroke="#91A5B8" fontSize={11} />
                <Tooltip contentStyle={TOOLTIP} />
                <Bar
                  dataKey="count"
                  fill="#FFB547"
                  radius={[6, 6, 0, 0]}
                  isAnimationActive={!reduceMotion}
                  animationDuration={300}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">Alarm type volume</h2>
          <div className="space-y-2">
            {typeData.map((t) => (
              <div key={t.type} className="flex items-center justify-between text-xs">
                <span>{t.type}</span>
                <span className="tabular-nums text-[var(--text-secondary)]">
                  {formatNumber(t.count)}
                </span>
              </div>
            ))}
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <div className="flex items-center justify-between gap-2 mb-3">
            <h2 className="text-sm font-semibold">Alarm floods (plant-wide)</h2>
            {!floodsOpen ? (
              <button
                type="button"
                className="text-xs px-2 py-1 rounded border border-[var(--border)]"
                onClick={() => setFloodsOpen(true)}
              >
                Load floods
              </button>
            ) : (
              <button
                type="button"
                className="text-xs px-2 py-1 rounded border border-[var(--border)]"
                onClick={() => setFloodsTick((n) => n + 1)}
              >
                Retry floods
              </button>
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            {floods?.rule.definition ||
              (floodsOpen
                ? floodsRes.pending
                  ? "Loading flood episodes…"
                  : "Flood rule unavailable."
                : "On-demand panel. Click Load floods to scan the pinned active revision.")}{" "}
            Plant-wide observations; tag, group, type, and severity filters do
            not apply. The source has no console ids, so this view is not per
            console.
          </p>
          <div className="mt-3 text-2xl font-bold tabular-nums">
            {!floodsOpen
              ? "—"
              : floods?.records === 0
                ? "No observations"
                : `${floods?.episode_count ?? "—"} episodes`}
          </div>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            {floods?.time_in_flood_percent === null ||
            floods?.time_in_flood_percent === undefined
              ? "Flood-time percentage unavailable: monitoring coverage is unknown."
              : `${floods.time_in_flood_percent.toFixed(2)} % of monitored time.`}
          </p>
          {floodsRes.error ? (
            <p role="alert" className="text-xs text-[var(--warning)] mt-1">
              {floodsRes.data ? `Stale flood stats: ${floodsRes.error}` : `Flood stats unavailable: ${floodsRes.error}`}
            </p>
          ) : null}
        </AnimatedCard>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <AnimatedCard>
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold">
              {order === "desc" ? "Most" : "Least"} frequent tags
            </h2>
            <button
              className="text-xs px-2 py-1 rounded border border-[var(--border)]"
              onClick={() => setOrder(order === "desc" ? "asc" : "desc")}
            >
              Show {order === "desc" ? "least" : "most"} frequent
            </button>
          </div>
          {tagsRes.error ? (
            <p role="alert" className="text-xs text-[var(--warning)] mb-2">
              {tagsRes.data ? `Stale tag stats: ${tagsRes.error}` : `Tag stats unavailable: ${tagsRes.error}`}
            </p>
          ) : null}
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-2 pr-3">Tag</th>
                  <th className="py-2 pr-3">Group</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 text-right">Alarms</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(tags?.tags || []).map((t) => (
                  <tr key={t.tag_name}>
                    <td className="py-2 pr-3 font-medium">{t.tag_name}</td>
                    <td className="py-2 pr-3 text-[var(--text-secondary)]">
                      {t.alarm_group}
                    </td>
                    <td className="py-2 pr-3 text-[var(--text-secondary)]">
                      {t.alarm_type}
                    </td>
                    <td className="py-2 text-right tabular-nums">
                      {formatNumber(t.count)}
                    </td>
                  </tr>
                ))}
                {!loading && (tags?.tags || []).length === 0 ? (
                  <tr>
                    <td className="py-3 text-[var(--text-secondary)]" colSpan={4}>
                      No tags match these filters.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <div className="flex items-center justify-between gap-2 mb-1">
            <h2 className="text-sm font-semibold">
              Repetition and recurrence proxies
            </h2>
            {!chatteringOpen ? (
              <button
                type="button"
                className="text-xs px-2 py-1 rounded border border-[var(--border)]"
                onClick={() => setChatteringOpen(true)}
              >
                Load repetition
              </button>
            ) : (
              <button
                type="button"
                className="text-xs px-2 py-1 rounded border border-[var(--border)]"
                onClick={() => setChatteringTick((n) => n + 1)}
              >
                Retry repetition
              </button>
            )}
          </div>
          <p className="text-[11px] text-[var(--text-secondary)] mb-3">
            {chattering?.rule.case_definition ||
              (chatteringOpen
                ? chatteringRes.pending
                  ? "Loading repetition proxies…"
                  : "Case rule unavailable."
                : "On-demand panel. Click Load repetition to analyze the pinned active revision.")}{" "}
            Plant-wide observations; tag, group, type, and severity filters do
            not apply. Neither is confirmed lifecycle chattering; CHB labels
            have no linked event timestamps.
          </p>
          {chatteringRes.error ? (
            <p role="alert" className="text-xs text-[var(--warning)] mb-2">
              {chatteringRes.data ? `Stale repetition stats: ${chatteringRes.error}` : `Repetition stats unavailable: ${chatteringRes.error}`}
            </p>
          ) : null}
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-2 pr-3">Tag</th>
                  <th className="py-2 pr-3 text-right">Records</th>
                  <th className="py-2 pr-3 text-right">Peak / 60 sec</th>
                  <th className="py-2 text-right">30-min recurrence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(chattering?.tags || []).map((t) => (
                  <tr key={`${t.tag_name}:${t.alarm_group}:${t.alarm_type}`}>
                    <td className="py-2 pr-3 font-medium">
                      {t.tag_name} <span className="text-[var(--text-secondary)]">· {t.alarm_group} · {t.alarm_type}</span>
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {t.raw_record_count}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {t.peak_60_second_count}
                    </td>
                    <td className="py-2 text-right">{t.recurring_30_minute ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </AnimatedCard>
      </div>

      <AnimatedCard>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold">Historical event explorer</h2>
            <p className="text-[11px] text-[var(--text-secondary)] mt-1">
              Source observations only · stable ordering within an immutable
              revision · no lifecycle state is inferred.
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <label>
              Sort
              <select
                aria-label="Event sort"
                className="field ml-2"
                value={eventSort}
                onChange={(e) => resetFilter(() => setEventSort(e.target.value))}
              >
                <option value="occurred_at">Timestamp</option>
                <option value="tag_name">Tag</option>
                <option value="severity">Severity</option>
                <option value="alarm_group">Group</option>
                <option value="alarm_type">Type</option>
              </select>
            </label>
            <button
              className="px-2 py-1 rounded border border-[var(--border)]"
              onClick={() =>
                resetFilter(() =>
                  setEventOrder((value) => (value === "asc" ? "desc" : "asc")),
                )
              }
            >
              {eventOrder === "asc" ? "Oldest first" : "Newest first"}
            </button>
            <a
              className="px-2 py-1 rounded border border-[var(--border)]"
              href={`/api/v1/historical/events/export?site_id=${encodeURIComponent(siteId)}${query ? "&" + query : ""}`}
              download="historical-events.csv"
            >
              Export CSV
            </a>
          </div>
        </div>
        {eventError ? (
          <div
            role="alert"
            className="text-xs text-[var(--danger)] mt-3 flex items-center justify-between gap-2"
          >
            <span>{eventError}</span>
            <button
              type="button"
              onClick={() => setEventRetry((n) => n + 1)}
              className="px-2 py-0.5 rounded border border-[var(--border)] text-[var(--text-primary)]"
            >
              Retry
            </button>
          </div>
        ) : null}
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Timestamp</th>
                <th className="py-2 pr-3">Tag</th>
                <th className="py-2 pr-3 text-right">Severity</th>
                <th className="py-2 pr-3">Group</th>
                <th className="py-2 pr-3">Type</th>
                <th className="py-2">Source row</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {(events?.items || []).map((item) => (
                <tr key={item.record_id}>
                  <td className="py-2 pr-3 whitespace-nowrap">{item.occurred_at}</td>
                  <td className="py-2 pr-3 font-medium">{item.tag_name}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{item.severity}</td>
                  <td className="py-2 pr-3">{item.alarm_group}</td>
                  <td className="py-2 pr-3">{item.alarm_type}</td>
                  <td className="py-2">{item.source_sheet} · {item.source_row_id}</td>
                </tr>
              ))}
              {events?.items.length === 0 ? (
                <tr>
                  <td className="py-3 text-[var(--text-secondary)]" colSpan={6}>
                    No historical observations match these filters.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-between mt-3 text-xs">
          <span className="text-[var(--text-secondary)]">
            {events
              ? `${Math.min(eventOffset + 1, events.total)}–${Math.min(eventOffset + events.limit, events.total)} of ${formatNumber(events.total)}`
              : "Loading event records…"}
          </span>
          <div className="flex gap-2">
            <button
              className="px-2 py-1 rounded border border-[var(--border)] disabled:opacity-40"
              disabled={eventOffset === 0}
              onClick={() => setEventOffset((value) => Math.max(0, value - 50))}
            >
              Previous
            </button>
            <button
              className="px-2 py-1 rounded border border-[var(--border)] disabled:opacity-40"
              disabled={!events || eventOffset + events.limit >= events.total}
              onClick={() => setEventOffset((value) => value + 50)}
            >
              Next
            </button>
          </div>
        </div>
      </AnimatedCard>

      <AnimatedCard>
        <div className="flex items-center justify-between gap-2 mb-1">
          <h2 className="text-sm font-semibold">
            Type-transition analysis (Markov)
          </h2>
          {!markovOpen ? (
            <button
              type="button"
              className="text-xs px-2 py-1 rounded border border-[var(--border)]"
              onClick={() => setMarkovOpen(true)}
            >
              Load Markov
            </button>
          ) : (
            <button
              type="button"
              className="text-xs px-2 py-1 rounded border border-[var(--border)]"
              onClick={() => setMarkovTick((n) => n + 1)}
            >
              Retry Markov
            </button>
          )}
        </div>
        <p className="text-[11px] text-[var(--text-secondary)] mb-3">
          {markov?.meaning ||
            (markovOpen
              ? markovRes.pending
                ? "Loading Markov matrix…"
                : "Workbook matrix is descriptive; operational predictions are disabled."
              : "On-demand panel pinned to the active revision; operational predictions are disabled.")}
        </p>
        {markovRes.error ? (
          <p role="alert" className="text-xs text-[var(--warning)] mb-2">
            {markovRes.data ? `Stale Markov matrix: ${markovRes.error}` : `Markov matrix unavailable: ${markovRes.error}`}
          </p>
        ) : null}
        {markov?.available && markov.types && markov.probabilities ? (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-2 pr-3">Current \ Next</th>
                  {markov.types.map((t) => (
                    <th key={t} className="py-2 pr-3 text-right">
                      {t}
                    </th>
                  ))}
                  <th className="py-2 text-right">Largest workbook probability</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {markov.types.map((current) => {
                  const rowTotal =
                    markov.row_transition_counts?.[current] ??
                    Object.values(markov.counts?.[current] ?? {}).reduce(
                      (sum, n) => sum + n,
                      0,
                    );
                  const best = markov.most_likely_next?.[current];
                  const tied = markov.ties?.[current];
                  return (
                  <tr key={current}>
                    <td className="py-2 pr-3 font-medium">
                      {current}
                      <span className="ml-1.5 text-[10px] text-[var(--text-secondary)] tabular-nums">
                        (n={rowTotal})
                      </span>
                    </td>
                    {markov.types!.map((next) => {
                      const probability = markov.probabilities![current][next];
                      const count = markov.counts?.[current]?.[next] ?? 0;
                      return (
                        <td
                          key={next}
                          className="py-2 pr-3 text-right tabular-nums"
                          style={{
                            background: `rgba(24,215,203,${Math.min(probability, 0.6) * 0.45})`,
                          }}
                          title={`${count} transitions`}
                        >
                          {rowTotal === 0
                            ? "—"
                            : `${(probability * 100).toFixed(1)} %`}
                        </td>
                      );
                    })}
                    <td className="py-2 text-right text-[var(--primary)]">
                      {rowTotal === 0 || best == null ? (
                        <span className="text-[var(--text-secondary)]">
                          Insufficient evidence
                        </span>
                      ) : tied && tied.length > 1 ? (
                        <span>Tie: {tied.join(", ")}</span>
                      ) : (
                        best
                      )}
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-xs text-[var(--text-secondary)]">
            {markov?.reason || "The Markov matrix loads after a workbook import."}
          </p>
        )}
        {markov?.available ? (
          <div className="mt-4 border-t border-[var(--border)] pt-3">
            <h3 className="text-xs font-semibold">
              Chronological holdout evaluation
            </h3>
            <p className="text-[11px] text-[var(--text-secondary)] mt-1">
              Status: {markov.chronological_evaluation?.status || "NOT_EVALUATED"} ·{" "}
              {markov.chronological_evaluation?.split_method ||
                "timestamps unavailable"}
            </p>
            <p className="text-[11px] text-[var(--text-secondary)] mt-1">
              Top-1:{" "}
              {markov.chronological_evaluation?.top1_accuracy === null ||
              markov.chronological_evaluation?.top1_accuracy === undefined
                ? "Not measured"
                : `${(markov.chronological_evaluation.top1_accuracy * 100).toFixed(1)}%`}
              {" · "}majority baseline:{" "}
              {markov.chronological_evaluation?.majority_baseline_accuracy ===
                null ||
              markov.chronological_evaluation?.majority_baseline_accuracy ===
                undefined
                ? "Not measured"
                : `${(markov.chronological_evaluation.majority_baseline_accuracy * 100).toFixed(1)}%`}
              {" · "}holdout transitions:{" "}
              {markov.chronological_evaluation?.holdout_transitions ?? "—"}
            </p>
            <p className="text-[11px] text-[var(--warning)] mt-1">
              No operational next-alarm prediction is enabled.
            </p>
          </div>
        ) : null}
      </AnimatedCard>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3">
          Recent flood episodes {floods ? `(${floods.episode_count} total)` : ""}
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Start</th>
                <th className="py-2 pr-3">End</th>
                <th className="py-2 pr-3 text-right">Records</th>
                <th className="py-2 pr-3 text-right">Seconds</th>
                <th className="py-2 text-right">Peak / window</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {(floods?.episodes || []).slice(0, 15).map((f) => (
                <tr key={f.started_at}>
                  <td className="py-2 pr-3">{f.started_at}</td>
                  <td className="py-2 pr-3">{f.ended_at}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{f.alarm_records}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{Math.round(f.duration_seconds)}</td>
                  <td className="py-2 text-right tabular-nums">
                    {f.peak_rolling_alarm_count}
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
