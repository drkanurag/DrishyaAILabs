"use client";

import { Download, History, X } from "lucide-react";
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
import { AskAiLink } from "@/components/ui/AskAiLink";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import {
  api,
  scoped,
  type HistoricalEvents,
  type HistoricalFloods,
  type HistoricalOverview,
  type HistoricalTagHistory,
  type HistoricalTags,
  type HistoricalTimeline,
} from "@/services/api";

const PRESETS = [
  { label: "All records", days: 0 },
  { label: "Last 12 months", days: 365 },
  { label: "Last 3 months", days: 90 },
  { label: "Last 30 days", days: 30 },
];

const BUCKETS = ["month", "year", "day", "hour", "weekday"] as const;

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

function fmt(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString()
    : "Unavailable";
}

export default function HistoricalAlarmAnalysisPage() {
  const reduceMotion = useReducedMotion();
  const { siteId } = useSession();

  const [preset, setPreset] = useState(0);
  const [bucket, setBucket] = useState<(typeof BUCKETS)[number]>("month");
  const [plantArea, setPlantArea] = useState("");
  const [alarmGroup, setAlarmGroup] = useState("");
  const [alarmType, setAlarmType] = useState("");
  const [severity, setSeverity] = useState("");
  const [tag, setTag] = useState(() =>
    typeof window !== "undefined"
      ? new URLSearchParams(window.location.search).get("tag") || ""
      : "",
  );
  const [debouncedTag, setDebouncedTag] = useState(tag);
  const [order, setOrder] = useState<"desc" | "asc">("desc");
  const [inspectedTag, setInspectedTag] = useState<string | null>(null);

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
  const [retryTick, setRetryTick] = useState(0);
  const [floodsOpen, setFloodsOpen] = useState(false);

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

  useEffect(() => {
    setSelectedRevision((prev) => (prev && prev.siteId === siteId ? prev : null));
    setEventOffset(0);
    setInspectedTag(null);
  }, [siteId]);

  useEffect(() => {
    if (!observedRevision) return;
    setSelectedRevision((prev) =>
      prev && prev.siteId === observedRevision.siteId ? prev : observedRevision,
    );
  }, [observedRevision]);

  useEffect(() => {
    if (!siteId) return;
    const poll = () => {
      if (document.visibilityState === "visible") setStatusTick((n) => n + 1);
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
    selectedRevision && selectedRevision.siteId === siteId ? selectedRevision : null;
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
  const revisionReady = Boolean(siteId) && Boolean(revisionId) && coverageReady;

  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (revisionId) params.set("revision_id", revisionId);
    const days = PRESETS[preset].days;
    if (days > 0 && coverageEnd && coverageEndExclusive) {
      const end = coverageEnd.replace("T", " ");
      params.set("start", subtractDaysFromNaive(end, days));
      params.set("end", coverageEndExclusive);
    }
    if (plantArea) params.set("plant_area", plantArea);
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
    plantArea,
    alarmGroup,
    alarmType,
    severity,
    debouncedTag,
  ]);

  const baseKey = JSON.stringify([siteId, revisionId, query]);
  const loadOverview = useCallback(
    (signal: AbortSignal): Promise<HistoricalOverview> =>
      api.historicalOverview(query, siteId, { signal, suppressGlobalError: true }),
    [query, siteId],
  );
  const loadTimeline = useCallback(
    (signal: AbortSignal): Promise<HistoricalTimeline> =>
      api.historicalTimeline(query, bucket, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, bucket, siteId],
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
      api.historicalTags(query, 20, order, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, order, siteId],
  );
  const loadFloods = useCallback(
    (signal: AbortSignal): Promise<HistoricalFloods> =>
      api.historicalFloods(query, siteId, { signal, suppressGlobalError: true }),
    [query, siteId],
  );
  const loadEvents = useCallback(
    (signal: AbortSignal): Promise<HistoricalEvents> =>
      api.historicalEvents(query, 50, eventOffset, eventSort, eventOrder, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, eventOffset, eventSort, eventOrder, siteId],
  );
  const tagHistoryQuery = useMemo(() => {
    const p = new URLSearchParams(query);
    p.delete("tag");
    return p.toString();
  }, [query]);
  const loadTagHistory = useCallback(
    (signal: AbortSignal): Promise<HistoricalTagHistory> =>
      api.historicalTagHistory(inspectedTag || "", tagHistoryQuery, 50, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [inspectedTag, tagHistoryQuery, siteId],
  );

  const overviewRes = useScopedResource(baseKey, revisionReady, loadOverview, retryTick);
  const timelineRes = useScopedResource(
    JSON.stringify([baseKey, bucket]),
    revisionReady,
    loadTimeline,
    retryTick,
  );
  const hoursRes = useScopedResource(baseKey, revisionReady, loadHours, retryTick);
  const tagsRes = useScopedResource(
    JSON.stringify([baseKey, order]),
    revisionReady,
    loadTags,
    retryTick,
  );
  const floodsRes = useScopedResource(
    baseKey,
    revisionReady && floodsOpen,
    loadFloods,
    retryTick,
  );
  const eventsRes = useScopedResource(
    JSON.stringify([baseKey, eventOffset, eventSort, eventOrder]),
    revisionReady,
    loadEvents,
    retryTick,
  );
  const tagHistRes = useScopedResource(
    JSON.stringify([siteId, tagHistoryQuery, inspectedTag]),
    Boolean(siteId && revisionId && inspectedTag),
    loadTagHistory,
    retryTick,
  );

  const overview = overviewRes.data;
  const timeline = timelineRes.data;
  const hours = hoursRes.data;
  const tags = tagsRes.data;
  const floods = floodsRes.data;
  const events = eventsRes.data;
  const tagHist = tagHistRes.data;

  const loading = overviewRes.pending && !overview;
  const error = overviewRes.error || (!revisionId ? statusRes.error : null) || "";

  const resetFilter = (apply: () => void) => {
    setEventOffset(0);
    apply();
  };

  const timelinePoints = (timeline?.points || []).map((p) => ({
    bucket: String(p.bucket),
    count: p.count,
  }));
  const severityData = (overview?.severity || []).map((s) => ({
    severity: `Code ${s.severity}`,
    count: s.count,
  }));
  const typeData = overview?.alarm_types || [];
  const groupData = overview?.grouping_counts || tags?.groups || [];
  const shiftData = hours?.shift_totals || [];

  const exportUrl =
    typeof window !== "undefined"
      ? scoped(`/api/v1/historical/events/export?${query}`)
      : "#";

  return (
    <div className="space-y-5">
      {/* Title + Ask AI */}
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <History className="w-5 h-5 text-[var(--primary)]" /> Historical Alarm Analysis
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            {overview
              ? `HISTORICAL CASE DATA · revision ${revisionId || "—"} · ${fmt(overview.totals.records)} observations · ${fmt(overview.totals.unique_tags)} tags · ${overview.range.first_at || "—"} to ${overview.range.last_at || "—"}`
              : "Consolidated descriptive analytics, rolling 10-minute floods, bad actors, and event history"}
          </p>
          {newRevisionAvailable && observedRevision ? (
            <div
              role="status"
              className="mt-2 px-3 py-2 rounded border border-[var(--primary)]/50 bg-[var(--primary-soft)] text-xs flex flex-wrap items-center gap-3"
            >
              <span>
                New dataset revision available ({observedRevision.id}). Still showing pinned revision {revisionId}.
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
              A newer import ({latestImportId}) exists than pinned revision ({revisionId}).
            </p>
          ) : null}
          {statusRes.error && revisionId ? (
            <p role="alert" className="text-[11px] text-[var(--warning)] mt-1">
              Revision metadata check failed ({statusRes.error}). Keeping pinned revision {revisionId}.
            </p>
          ) : null}
        </div>
        <AskAiLink
          context={{
            section: "historical",
            revisionId,
            plantArea: plantArea || null,
            alarmGroup: alarmGroup || null,
            alarmType: alarmType || null,
            tagName: inspectedTag || debouncedTag || null,
          }}
        />
      </div>

      {/* Consistent Filter Bar */}
      <div className="panel p-3 flex flex-wrap items-center gap-2 text-xs">
        <select
          aria-label="Historical range"
          className="field"
          value={preset}
          onChange={(e) => resetFilter(() => setPreset(Number(e.target.value)))}
        >
          {PRESETS.map((p, idx) => (
            <option key={p.label} value={idx}>
              {p.label}
            </option>
          ))}
        </select>
        <select
          aria-label="Scope"
          className="field"
          value={plantArea}
          onChange={(e) => resetFilter(() => setPlantArea(e.target.value))}
        >
          <option value="">Full plant</option>
          <option value="Evaporator">Evaporators 1–4</option>
          <option value="Miscellaneous">Miscellaneous</option>
        </select>
        <select
          aria-label="Alarm group"
          className="field"
          value={alarmGroup}
          onChange={(e) => resetFilter(() => setAlarmGroup(e.target.value))}
        >
          <option value="">All groups</option>
          {[
            "Evap 1",
            "Evap 2",
            "Evap 3",
            "Evap 4",
            "Evap 1&2",
            "Evap 3 & 4",
            "Miscellaneous",
          ].map((g) => (
            <option key={g} value={g}>
              {g}
            </option>
          ))}
        </select>
        <select
          aria-label="Alarm type"
          className="field"
          value={alarmType}
          onChange={(e) => resetFilter(() => setAlarmType(e.target.value))}
        >
          <option value="">All categories</option>
          {["Level", "Flow", "Pressure", "Temperature", "Others"].map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <select
          aria-label="Severity"
          className="field"
          value={severity}
          onChange={(e) => resetFilter(() => setSeverity(e.target.value))}
        >
          <option value="">All severity codes</option>
          {[1, 2, 3, 4].map((s) => (
            <option key={s} value={s}>
              Severity {s}
            </option>
          ))}
        </select>
        <input
          aria-label="Alarm tag"
          className="field"
          placeholder="Tag filter…"
          value={tag}
          onChange={(e) => resetFilter(() => setTag(e.target.value))}
        />
      </div>

      {error ? (
        <div role="alert" className="panel p-4 text-xs flex items-center justify-between gap-2 border border-[var(--danger)]/40">
          <span className="text-[var(--danger)]">{error}</span>
          <button
            type="button"
            className="px-3 py-1 rounded border border-[var(--border)]"
            onClick={() => {
              setStatusTick((n) => n + 1);
              setRetryTick((n) => n + 1);
            }}
          >
            Retry
          </button>
        </div>
      ) : null}

      {/* Summary Strip */}
      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">Historical records</div>
          <div className="text-2xl font-bold mt-1.5 tabular-nums">
            {loading ? "…" : fmt(overview?.totals.records)}
          </div>
        </AnimatedCard>
        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">Unique tags</div>
          <div className="text-2xl font-bold mt-1.5 tabular-nums">
            {loading ? "…" : fmt(overview?.totals.unique_tags)}
          </div>
        </AnimatedCard>
        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">Evaporator records</div>
          <div className="text-2xl font-bold mt-1.5 tabular-nums">
            {loading ? "…" : fmt(overview?.totals.evaporator_records)}
          </div>
        </AnimatedCard>
        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">Monitored time in flood</div>
          <div className="text-sm font-semibold mt-2 text-[var(--text-secondary)]">
            Unavailable — verified monitoring coverage required
          </div>
        </AnimatedCard>
      </div>

      {/* Section 1: Alarm Frequency */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <AnimatedCard className="lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-semibold">Alarm Frequency Trend</h2>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Timezone-naive recorded timestamps ({timeline?.range.first_at || "—"} to {timeline?.range.last_at || "—"})
              </p>
            </div>
            <select
              aria-label="Timeline bucket"
              className="field text-xs"
              value={bucket}
              onChange={(e) => setBucket(e.target.value as (typeof BUCKETS)[number])}
            >
              {BUCKETS.map((b) => (
                <option key={b} value={b}>
                  By {b}
                </option>
              ))}
            </select>
          </div>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={timelinePoints}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.14)" />
                <XAxis dataKey="bucket" stroke="#91A5B8" fontSize={10} />
                <YAxis stroke="#91A5B8" fontSize={10} />
                <Tooltip contentStyle={TOOLTIP} />
                <Area
                  type="monotone"
                  dataKey="count"
                  stroke="#18D7CB"
                  fill="rgba(24,215,203,0.18)"
                  isAnimationActive={!reduceMotion}
                  animationDuration={250}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-1">Severity Code Distribution</h2>
          <p className="text-[11px] text-[var(--text-secondary)] mb-2">
            Neutral styling — severity-to-urgency mapping unverified.
          </p>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={severityData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.14)" />
                <XAxis dataKey="severity" stroke="#91A5B8" fontSize={11} />
                <YAxis stroke="#91A5B8" fontSize={11} />
                <Tooltip contentStyle={TOOLTIP} />
                <Bar
                  dataKey="count"
                  fill="#64748B"
                  radius={[4, 4, 0, 0]}
                  isAnimationActive={!reduceMotion}
                  animationDuration={250}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">Shift Load (06:00 start)</h2>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={shiftData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.14)" />
                <XAxis dataKey="shift" stroke="#91A5B8" fontSize={11} />
                <YAxis stroke="#91A5B8" fontSize={11} />
                <Tooltip contentStyle={TOOLTIP} />
                <Bar
                  dataKey="count"
                  fill="#36A9F5"
                  radius={[4, 4, 0, 0]}
                  isAnimationActive={!reduceMotion}
                  animationDuration={250}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">Alarm Type Distribution</h2>
          <div className="space-y-2 text-xs">
            {typeData.map((t) => (
              <div key={t.alarm_type} className="flex items-center justify-between">
                <span>{t.alarm_type}</span>
                <span className="tabular-nums text-[var(--text-secondary)]">{fmt(t.count)}</span>
              </div>
            ))}
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">Evaporator / Group Distribution</h2>
          <div className="space-y-2 text-xs">
            {groupData.map((g) => (
              <div key={g.alarm_group} className="flex items-center justify-between">
                <span>{g.alarm_group}</span>
                <span className="tabular-nums text-[var(--text-secondary)]">{fmt(g.count)}</span>
              </div>
            ))}
          </div>
        </AnimatedCard>
      </div>

      {/* Section 2: Alarm Flood Analysis */}
      <AnimatedCard className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold">
              Alarm Flood Analysis (&gt;10 records in rolling 10-minute window)
            </h2>
            <p className="text-[11px] text-[var(--text-secondary)]">
              {floods?.rule.scope || "Click Load floods to run rolling-window detection over the current filters."}
            </p>
          </div>
          <button
            type="button"
            className="px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs font-medium hover:border-[var(--primary)]"
            onClick={() => {
              if (!floodsOpen) setFloodsOpen(true);
              else setRetryTick((n) => n + 1);
            }}
          >
            {floodsOpen ? "Refresh floods" : "Load flood analysis"}
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div className="rounded border border-[var(--border)] p-3">
            <div className="text-[var(--text-secondary)]">Rolling Episodes (current filters)</div>
            <div className="text-xl font-bold tabular-nums mt-1">
              {!floodsOpen ? "On demand" : floodsRes.pending ? "Scanning…" : fmt(floods?.episode_count)}
            </div>
          </div>
          <div className="rounded border border-[var(--border)] p-3">
            <div className="text-[var(--text-secondary)]">Peak Rolling 10-Min Count</div>
            <div className="text-xl font-bold tabular-nums mt-1">
              {!floodsOpen ? "On demand" : fmt(floods?.peak_rolling_alarm_count)}
            </div>
          </div>
          <div className="rounded border border-[var(--border)] p-3">
            <div className="text-[var(--text-secondary)]">Reference Fixed-Bin vs Rolling</div>
            <div className="mt-1 text-[11px] text-[var(--text-secondary)]">
              1,218 / 30,922 nonempty fixed bins (3.94% — NOT % monitored time). Fixed peak: 176 · Rolling peak: 177.
            </div>
          </div>
        </div>

        {floodsRes.error ? (
          <p role="alert" className="text-xs text-[var(--warning)]">
            Flood analysis error: {floodsRes.error}
          </p>
        ) : null}

        {floodsOpen && floods?.episodes.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-2 pr-3">Window Start</th>
                  <th className="py-2 pr-3">Window End</th>
                  <th className="py-2 pr-3 text-right">Duration (m)</th>
                  <th className="py-2 pr-3 text-right">Records</th>
                  <th className="py-2 pr-3 text-right">Peak / 10m</th>
                  <th className="py-2">Leading Tags</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {floods.episodes.slice(0, 10).map((ep) => (
                  <tr key={ep.started_at}>
                    <td className="py-2 pr-3 tabular-nums">{ep.started_at}</td>
                    <td className="py-2 pr-3 tabular-nums">{ep.ended_at}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {(ep.duration_seconds / 60).toFixed(1)}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">{fmt(ep.alarm_records)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums font-semibold">
                      {fmt(ep.peak_rolling_alarm_count)}
                    </td>
                    <td className="py-2 text-[var(--text-secondary)]">
                      {ep.affected_tags.slice(0, 4).join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </AnimatedCard>

      {/* Section 3: Bad Actors (Merged) + Tag History Drawer */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <AnimatedCard className={inspectedTag ? "lg:col-span-7" : "lg:col-span-12"}>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-semibold">
                Bad Actors &amp; Pareto Concentration ({order === "desc" ? "Most" : "Least"} frequent)
              </h2>
              {tags?.pareto ? (
                <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                  Top 10 tags account for{" "}
                  <strong className="text-[var(--text-primary)]">{tags.pareto.top_10_share_pct}%</strong> of records ·{" "}
                  {tags.pareto.tags_for_50pct} tag(s) for 50% · {tags.pareto.tags_for_80pct} tag(s) for 80%. Click a tag to inspect its history.
                </p>
              ) : null}
            </div>
            <button
              type="button"
              className="text-xs px-2.5 py-1 rounded border border-[var(--border)]"
              onClick={() => setOrder(order === "desc" ? "asc" : "desc")}
            >
              Show {order === "desc" ? "least" : "most"} frequent
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-2 pr-3">Tag</th>
                  <th className="py-2 pr-3">Group</th>
                  <th className="py-2 pr-3">Category</th>
                  <th className="py-2 pr-3 text-right">Records</th>
                  <th className="py-2 pr-3 text-right">Share %</th>
                  <th className="py-2 pr-3 text-right">Cum %</th>
                  <th className="py-2 text-right">Avg Gap (m)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(tags?.tags || []).map((t) => (
                  <tr
                    key={`${t.tag_name}:${t.alarm_group}:${t.alarm_type}`}
                    className={
                      inspectedTag === t.tag_name ? "bg-[var(--primary-soft)]/50" : ""
                    }
                  >
                    <td className="py-2 pr-3 font-medium">
                      <button
                        type="button"
                        className="text-[var(--primary)] hover:underline text-left"
                        onClick={() => setInspectedTag(t.tag_name)}
                      >
                        {t.tag_name}
                      </button>
                    </td>
                    <td className="py-2 pr-3 text-[var(--text-secondary)]">{t.alarm_group}</td>
                    <td className="py-2 pr-3 text-[var(--text-secondary)]">{t.alarm_type}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{fmt(t.count)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {t.share_pct !== undefined ? `${t.share_pct.toFixed(1)}%` : "—"}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">
                      {t.cum_pct !== undefined ? `${t.cum_pct.toFixed(1)}%` : "—"}
                    </td>
                    <td className="py-2 text-right tabular-nums">
                      {t.avg_repeat_interval_min !== null &&
                      t.avg_repeat_interval_min !== undefined
                        ? t.avg_repeat_interval_min.toLocaleString()
                        : "—"}
                    </td>
                  </tr>
                ))}
                {!loading && (tags?.tags || []).length === 0 ? (
                  <tr>
                    <td className="py-3 text-[var(--text-secondary)]" colSpan={7}>
                      No tags match these filters.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </AnimatedCard>

        {inspectedTag ? (
          <AnimatedCard className="lg:col-span-5 space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold">Tag History: {inspectedTag}</h3>
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Bounded chronological evidence (latest 50 observations shown).
                </p>
              </div>
              <button
                type="button"
                aria-label="Close tag history"
                onClick={() => setInspectedTag(null)}
                className="p-1 rounded hover:bg-[var(--surface-elevated)]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            {tagHistRes.pending && !tagHist ? (
              <p className="text-xs text-[var(--text-secondary)]">Loading tag history…</p>
            ) : tagHistRes.error ? (
              <p role="alert" className="text-xs text-[var(--danger)]">{tagHistRes.error}</p>
            ) : tagHist ? (
              <>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded border border-[var(--border)] p-2">
                    <div className="text-[var(--text-secondary)]">Records</div>
                    <div className="font-semibold tabular-nums">{fmt(tagHist.total)}</div>
                  </div>
                  <div className="rounded border border-[var(--border)] p-2">
                    <div className="text-[var(--text-secondary)]">Peak / 60s</div>
                    <div className="font-semibold tabular-nums">
                      {fmt(tagHist.peak_60_second_count)}{" "}
                      {tagHist.case_chattering_proxy ? "(proxy)" : ""}
                    </div>
                  </div>
                  <div className="rounded border border-[var(--border)] p-2">
                    <div className="text-[var(--text-secondary)]">Median gap (s)</div>
                    <div className="font-semibold tabular-nums">
                      {tagHist.median_gap_seconds !== null
                        ? tagHist.median_gap_seconds.toLocaleString()
                        : "—"}
                    </div>
                  </div>
                  <div className="rounded border border-[var(--border)] p-2">
                    <div className="text-[var(--text-secondary)]">Peak / 30m (supp.)</div>
                    <div className="font-semibold tabular-nums">
                      {fmt(tagHist.peak_30_minute_count)}
                    </div>
                  </div>
                </div>
                <AskAiLink
                  context={{
                    section: "historical",
                    revisionId,
                    tagName: inspectedTag,
                    plantArea: plantArea || null,
                    alarmGroup: alarmGroup || null,
                    alarmType: alarmType || null,
                    prompt: `How can I investigate the repeated observations for ${inspectedTag}?`,
                  }}
                  label={`Ask AI about ${inspectedTag}`}
                />
                <div className="max-h-56 overflow-y-auto divide-y divide-[var(--border)] text-[11px]">
                  {tagHist.items.map((item) => (
                    <div key={item.record_id} className="py-1.5 flex items-center justify-between gap-2">
                      <span className="tabular-nums">{item.occurred_at}</span>
                      <span className="text-[var(--text-secondary)]">
                        {item.alarm_group} · {item.alarm_type} · Code {item.severity}
                      </span>
                    </div>
                  ))}
                </div>
              </>
            ) : null}
          </AnimatedCard>
        ) : null}
      </div>

      {/* Section 4: Event Explorer & CSV Export */}
      <AnimatedCard>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between mb-3">
          <div>
            <h2 className="text-sm font-semibold">Historical Event Explorer</h2>
            <p className="text-[11px] text-[var(--text-secondary)]">
              Source observations only · no ACTIVE/CLEARED lifecycle state inferred ·{" "}
              {events ? `${fmt(events.total)} matching rows` : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Event sort"
              className="field"
              value={eventSort}
              onChange={(e) => resetFilter(() => setEventSort(e.target.value))}
            >
              <option value="occurred_at">Timestamp</option>
              <option value="tag_name">Tag</option>
              <option value="severity">Severity</option>
              <option value="alarm_group">Group</option>
              <option value="alarm_type">Type</option>
            </select>
            <button
              type="button"
              className="px-2.5 py-1.5 rounded border border-[var(--border)]"
              onClick={() =>
                resetFilter(() => setEventOrder((o) => (o === "asc" ? "desc" : "asc")))
              }
            >
              {eventOrder === "asc" ? "Ascending" : "Descending"}
            </button>
            <a
              href={exportUrl}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-[var(--border)] hover:border-[var(--primary)]"
            >
              <Download className="w-3.5 h-3.5" /> Export CSV
            </a>
          </div>
        </div>
        {eventsRes.error ? (
          <p role="alert" className="text-xs text-[var(--danger)] mb-2">
            {eventsRes.error}
          </p>
        ) : null}
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Timestamp</th>
                <th className="py-2 pr-3">Tag</th>
                <th className="py-2 pr-3">Group</th>
                <th className="py-2 pr-3">Category</th>
                <th className="py-2 pr-3">Severity</th>
                <th className="py-2 text-right">Row ID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {(events?.items || []).map((ev) => (
                <tr key={ev.record_id}>
                  <td className="py-2 pr-3 tabular-nums">{ev.occurred_at}</td>
                  <td className="py-2 pr-3 font-medium">
                    <button
                      type="button"
                      className="text-[var(--primary)] hover:underline"
                      onClick={() => setInspectedTag(ev.tag_name)}
                    >
                      {ev.tag_name}
                    </button>
                  </td>
                  <td className="py-2 pr-3 text-[var(--text-secondary)]">{ev.alarm_group}</td>
                  <td className="py-2 pr-3 text-[var(--text-secondary)]">{ev.alarm_type}</td>
                  <td className="py-2 pr-3 tabular-nums">Code {ev.severity}</td>
                  <td className="py-2 text-right tabular-nums text-[var(--text-secondary)]">
                    {ev.source_row_id}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {events && events.total > events.limit ? (
          <div className="flex items-center justify-between gap-2 mt-3 text-xs">
            <span className="text-[var(--text-secondary)]">
              Showing {fmt(events.offset + 1)}–
              {fmt(Math.min(events.offset + events.limit, events.total))} of{" "}
              {fmt(events.total)}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={eventOffset === 0}
                onClick={() => setEventOffset((o) => Math.max(0, o - 50))}
                className="px-2.5 py-1 rounded border border-[var(--border)] disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={eventOffset + 50 >= events.total}
                onClick={() => setEventOffset((o) => o + 50)}
                className="px-2.5 py-1 rounded border border-[var(--border)] disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        ) : null}
      </AnimatedCard>
    </div>
  );
}
