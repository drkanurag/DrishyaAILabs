"use client";

import {
  Activity,
  ArrowRight,
  GitCompareArrows,
  History,
  ShieldCheck,
} from "lucide-react";
import { useReducedMotion } from "motion/react";
import Link from "next/link";
import { useCallback, useMemo, useState } from "react";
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
import { api } from "@/services/api";

const TOOLTIP_STYLE = {
  backgroundColor: "var(--surface)",
  borderColor: "var(--border)",
  color: "var(--text-primary)",
  borderRadius: 8,
  fontSize: 12,
};

function fmt(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString()
    : "Unavailable";
}

function fmtPct(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toFixed(1)}%`
    : "Unavailable";
}

function kpiStatusClass(status: string) {
  if (status === "NOT_ACHIEVED" || status === "BELOW_RELEASE_GATE") {
    return "border-[var(--warning)]/40 bg-[var(--warning)]/10 text-[var(--warning)]";
  }
  if (status === "NOT_YET_MEASURABLE" || status === "NOT_MEASURED") {
    return "border-[var(--border)] bg-[var(--surface)] text-[var(--text-secondary)]";
  }
  return "border-[var(--success)]/40 bg-[var(--success)]/10 text-[var(--success)]";
}

export default function OverviewPage() {
  const reduceMotion = useReducedMotion();
  const { siteId, role } = useSession();
  const [scope, setScope] = useState<"Evaporator" | "Overall">("Evaporator");
  const [refreshTick, setRefreshTick] = useState(0);

  const loadStatus = useCallback(
    (signal: AbortSignal) =>
      api.datasetStatus(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );
  const statusRes = useScopedResource(
    JSON.stringify(["ov-status", siteId]),
    Boolean(siteId),
    loadStatus,
    refreshTick,
  );

  const revisionId = statusRes.data?.historical.active_revision_id ?? null;
  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (revisionId) params.set("revision_id", revisionId);
    if (scope === "Evaporator") params.set("plant_area", "Evaporator");
    return params.toString();
  }, [revisionId, scope]);

  const loadOverview = useCallback(
    (signal: AbortSignal) =>
      api.historicalOverview(query, siteId, { signal, suppressGlobalError: true }),
    [query, siteId],
  );
  const loadTimeline = useCallback(
    (signal: AbortSignal) =>
      api.historicalTimeline(query, "month", siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, siteId],
  );
  const loadTags = useCallback(
    (signal: AbortSignal) =>
      api.historicalTags(query, 8, "desc", siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, siteId],
  );
  const loadFloods = useCallback(
    (signal: AbortSignal) =>
      api.historicalFloods(query, siteId, { signal, suppressGlobalError: true }),
    [query, siteId],
  );
  const loadChattering = useCallback(
    (signal: AbortSignal) =>
      api.historicalChattering(query, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, siteId],
  );
  const loadKpis = useCallback(
    (signal: AbortSignal) =>
      api.historicalKpis(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );
  const loadCase = useCallback(
    (signal: AbortSignal) =>
      api.caseStudy(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );

  const hasRev = Boolean(siteId && revisionId);
  const scopeKey = JSON.stringify([siteId, revisionId, scope]);

  const overviewRes = useScopedResource(scopeKey, hasRev, loadOverview, refreshTick);
  const timelineRes = useScopedResource(scopeKey, hasRev, loadTimeline, refreshTick);
  const tagsRes = useScopedResource(scopeKey, hasRev, loadTags, refreshTick);
  const floodsRes = useScopedResource(scopeKey, hasRev, loadFloods, refreshTick);
  const chatteringRes = useScopedResource(
    scopeKey,
    hasRev,
    loadChattering,
    refreshTick,
  );
  const kpisRes = useScopedResource(
    JSON.stringify(["kpis", siteId]),
    Boolean(siteId),
    loadKpis,
    refreshTick,
  );
  const caseRes = useScopedResource(
    JSON.stringify(["case", siteId, revisionId]),
    hasRev,
    loadCase,
    refreshTick,
  );

  const overview = overviewRes.data;
  const kpis = kpisRes.data?.items ?? [];
  const cs = caseRes.data;

  const monthlyData = (timelineRes.data?.points ?? []).map((p) => ({
    bucket: String(p.bucket),
    count: p.count,
  }));
  const categoryData = (overview?.alarm_types ?? []).map((t) => ({
    name: t.alarm_type,
    count: t.count,
  }));

  return (
    <div className="space-y-5">
      {/* Header & Business Problem */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="max-w-3xl">
          <h1 className="text-2xl font-bold tracking-tight">
            SAGD Alarm Intelligence Overview
          </h1>
          <p className="text-sm text-[var(--text-secondary)] mt-1 leading-relaxed">
            Historical alarm-overload analysis for Osum Oil Sands Corporation&apos;s
            SAGD plant (Alberta, Canada · IIM Bangalore case IM007B). Focuses on
            Evaporators 1–4 with ~3–4 operators per shift facing repetitive alarms
            and alarm floods. Read-only analytical decision support — no live DCS
            connection.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label="Analytical scope"
            className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface)] p-0.5 text-xs"
          >
            <button
              type="button"
              onClick={() => setScope("Evaporator")}
              aria-pressed={scope === "Evaporator"}
              className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
                scope === "Evaporator"
                  ? "bg-[var(--primary-soft)] text-[var(--primary)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              Evaporators 1–4
            </button>
            <button
              type="button"
              onClick={() => setScope("Overall")}
              aria-pressed={scope === "Overall"}
              className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
                scope === "Overall"
                  ? "bg-[var(--primary-soft)] text-[var(--primary)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              Overall Plant
            </button>
          </div>
          <AskAiLink
            context={{
              section: "overview",
              revisionId,
              plantArea: scope === "Evaporator" ? "Evaporator" : null,
            }}
            label="Ask AI Assistant"
          />
        </div>
      </div>

      {/* Dataset Metadata Strip */}
      <div className="panel px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span>
            Source: <strong className="text-[var(--text-primary)]">Historical Workbook Revision</strong>
          </span>
          <span>
            Revision: <code className="text-[var(--primary)]">{revisionId || "None imported"}</code>
          </span>
          <span>
            Scope: <strong className="text-[var(--text-primary)]">{scope === "Evaporator" ? "Evaporators 1–4 (incl. 1&2, 3&4)" : "Full plant (incl. Miscellaneous)"}</strong>
          </span>
          <span>
            Range:{" "}
            <strong className="text-[var(--text-primary)]">
              {overview?.range.first_at && overview?.range.last_at
                ? `${overview.range.first_at.slice(0, 10)} to ${overview.range.last_at.slice(0, 10)}`
                : statusRes.pending
                  ? "Loading…"
                  : "Unavailable"}
            </strong>
          </span>
        </div>
        {!revisionId && !statusRes.pending && (role === "admin" || role === "engineer") ? (
          <Link href="/data-health" className="text-[var(--primary)] hover:underline font-medium">
            Import workbook in Data Management →
          </Link>
        ) : null}
      </div>

      {statusRes.error ? (
        <div role="alert" className="panel p-3 text-xs flex items-center justify-between gap-2 border border-[var(--danger)]/40">
          <span className="text-[var(--danger)]">Dataset status unavailable: {statusRes.error}</span>
          <button
            type="button"
            className="px-2.5 py-1 rounded border border-[var(--border)]"
            onClick={() => setRefreshTick((n) => n + 1)}
          >
            Retry
          </button>
        </div>
      ) : null}

      {/* 4 Core Historical Volume Indicators */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">Alarm Volume</div>
          <div className="text-2xl font-bold tabular-nums mt-2">
            {overviewRes.pending && !overview
              ? "Loading…"
              : fmt(overview?.totals.records)}
          </div>
          <div className="text-[11px] text-[var(--text-secondary)] mt-1">
            {scope === "Evaporator"
              ? "Evaporator pilot records"
              : `${fmt(overview?.totals.evaporator_records)} evap · ${fmt(overview?.totals.miscellaneous_records)} misc`}
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">Unique Alarm Tags</div>
          <div className="text-2xl font-bold tabular-nums mt-2">
            {overviewRes.pending && !overview
              ? "Loading…"
              : fmt(overview?.totals.unique_tags)}
          </div>
          <div className="text-[11px] text-[var(--text-secondary)] mt-1">
            Across {fmt(overview?.totals.alarm_groups)} alarm group(s)
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">60s Repetition Proxy Tags</div>
          <div className="text-2xl font-bold tabular-nums mt-2">
            {chatteringRes.pending && !chatteringRes.data
              ? "Loading…"
              : fmt(chatteringRes.data?.case_proxy_count)}
          </div>
          <div className="text-[11px] text-[var(--text-secondary)] mt-1">
            ≥3 same-tag records in closed 60s window
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <div className="text-xs text-[var(--text-secondary)]">Historical Flood Episodes</div>
          <div className="text-2xl font-bold tabular-nums mt-2">
            {floodsRes.pending && !floodsRes.data
              ? "Loading…"
              : fmt(floodsRes.data?.episode_count)}
          </div>
          <div className="text-[11px] text-[var(--text-secondary)] mt-1">
            &gt;10 records / rolling 10m · % time unavailable
          </div>
        </AnimatedCard>
      </div>

      {/* 3 Primary Business KPIs */}
      <section aria-labelledby="primary-kpis-heading" className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 id="primary-kpis-heading" className="text-sm font-semibold">
            Primary Business KPIs (3)
          </h2>
          <Link
            href="/models"
            className="text-xs text-[var(--primary)] hover:underline inline-flex items-center gap-1"
          >
            Full evaluation <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {kpis.length === 0 && kpisRes.pending ? (
            <div className="panel p-4 text-xs text-[var(--text-secondary)] lg:col-span-3">
              Loading KPI definitions…
            </div>
          ) : null}
          {kpisRes.error ? (
            <div role="alert" className="panel p-4 text-xs text-[var(--danger)] lg:col-span-3">
              KPI summary unavailable: {kpisRes.error}
            </div>
          ) : null}
          {kpis.map((kpi) => (
            <AnimatedCard key={kpi.id} className="flex flex-col justify-between gap-3">
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="text-sm font-semibold">{kpi.title}</h3>
                  <span
                    className={`shrink-0 px-2 py-0.5 rounded border text-[10px] font-semibold tracking-wide ${kpiStatusClass(kpi.status)}`}
                  >
                    {kpi.status.replaceAll("_", " ")}
                  </span>
                </div>
                <p className="text-xs text-[var(--text-secondary)]">{kpi.definition}</p>
                <div className="grid grid-cols-2 gap-2 text-xs pt-1">
                  <div className="rounded border border-[var(--border)] p-2 bg-[var(--surface)]/60">
                    <div className="text-[10px] uppercase tracking-wide text-[var(--text-secondary)]">
                      Target
                    </div>
                    <div className="font-semibold tabular-nums mt-0.5">
                      {kpi.id === "alarm-flood-reduction"
                        ? `${(kpi.target * 100).toFixed(0)}% fewer`
                        : `≥ ${(kpi.target * 100).toFixed(0)}%`}
                    </div>
                  </div>
                  <div className="rounded border border-[var(--border)] p-2 bg-[var(--surface)]/60">
                    <div className="text-[10px] uppercase tracking-wide text-[var(--text-secondary)]">
                      Recorded
                    </div>
                    <div className="font-semibold tabular-nums mt-0.5">
                      {kpi.actual !== null
                        ? fmtPct(kpi.actual)
                        : kpi.presentation_reported_accuracy
                          ? `${fmtPct(kpi.presentation_reported_accuracy)} (pres.)`
                          : "Unavailable"}
                    </div>
                  </div>
                </div>
              </div>
              <div className="text-[11px] text-[var(--text-secondary)] border-t border-[var(--border)] pt-2 space-y-1">
                <div>
                  <strong className="text-[var(--text-primary)]">Formula:</strong> {kpi.formula}
                </div>
                <div>
                  <strong className="text-[var(--text-primary)]">Window:</strong> {kpi.measurement_window}
                </div>
                <div>{kpi.limitation}</div>
              </div>
            </AnimatedCard>
          ))}
        </div>
      </section>

      {/* Visual Row: Trend + Categories + Top Tags */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <AnimatedCard className="lg:col-span-5">
          <h2 className="text-sm font-semibold mb-1">Monthly Alarm Volume</h2>
          <p className="text-[11px] text-[var(--text-secondary)] mb-3">
            {scope === "Evaporator" ? "Evaporators 1–4" : "Full plant"} · historical observations
          </p>
          <div className="h-52">
            {monthlyData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={monthlyData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.14)" />
                  <XAxis dataKey="bucket" stroke="#91A5B8" fontSize={10} />
                  <YAxis stroke="#91A5B8" fontSize={10} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Area
                    type="monotone"
                    dataKey="count"
                    stroke="var(--primary)"
                    fill="rgba(24,215,203,0.16)"
                    isAnimationActive={!reduceMotion}
                    animationDuration={250}
                  />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-[var(--text-secondary)]">
                {timelineRes.pending ? "Loading trend…" : "No trend data for selected revision."}
              </div>
            )}
          </div>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-3">
          <h2 className="text-sm font-semibold mb-1">Top Alarm Categories</h2>
          <p className="text-[11px] text-[var(--text-secondary)] mb-3">
            5 canonical categories
          </p>
          <div className="h-52">
            {categoryData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={categoryData} layout="vertical" margin={{ left: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.14)" />
                  <XAxis type="number" stroke="#91A5B8" fontSize={10} />
                  <YAxis dataKey="name" type="category" stroke="#91A5B8" fontSize={11} width={76} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar
                    dataKey="count"
                    fill="#36A9F5"
                    radius={[0, 4, 4, 0]}
                    isAnimationActive={!reduceMotion}
                    animationDuration={250}
                  />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-[var(--text-secondary)]">
                {overviewRes.pending ? "Loading categories…" : "No category data."}
              </div>
            )}
          </div>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-4">
          <div className="flex items-center justify-between gap-2 mb-3">
            <h2 className="text-sm font-semibold">Highest-Contributing Tags</h2>
            <Link
              href="/historical"
              className="text-xs text-[var(--primary)] hover:underline"
            >
              Bad actors →
            </Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-1.5 pr-2">Tag</th>
                  <th className="py-1.5 pr-2">Group</th>
                  <th className="py-1.5 text-right">Records</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(tagsRes.data?.tags ?? []).slice(0, 6).map((t) => (
                  <tr key={`${t.tag_name}:${t.alarm_group}`}>
                    <td className="py-1.5 pr-2 font-medium">
                      <Link
                        href={`/historical?tag=${encodeURIComponent(t.tag_name)}`}
                        className="text-[var(--primary)] hover:underline"
                      >
                        {t.tag_name}
                      </Link>
                    </td>
                    <td className="py-1.5 pr-2 text-[var(--text-secondary)]">
                      {t.alarm_group}
                    </td>
                    <td className="py-1.5 text-right tabular-nums">
                      {fmt(t.count)}
                    </td>
                  </tr>
                ))}
                {(tagsRes.data?.tags ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={3} className="py-3 text-[var(--text-secondary)]">
                      {tagsRes.pending ? "Loading tags…" : "No tag records available."}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </AnimatedCard>
      </div>

      {/* Case-Day Reconciliation + Module Links */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <AnimatedCard className="lg:col-span-5">
          <h2 className="text-sm font-semibold mb-2">
            Case-Study Benchmark: 11 December 2020
          </h2>
          {cs?.available ? (
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded border border-[var(--border)] p-2.5">
                <div className="text-[var(--text-secondary)]">Full-day alarms</div>
                <div className="text-lg font-bold tabular-nums">{fmt(cs.day_records)}</div>
              </div>
              <div className="rounded border border-[var(--border)] p-2.5">
                <div className="text-[var(--text-secondary)]">Unique tags (workbook vs case)</div>
                <div className="text-lg font-bold tabular-nums">
                  {fmt(cs.day_unique_tag_names)} vs {fmt(cs.narrative_reported_unique_alarms)}
                </div>
              </div>
              <div className="rounded border border-[var(--border)] p-2.5">
                <div className="text-[var(--text-secondary)]">Shift 1 (06:00–14:00) alarms</div>
                <div className="text-lg font-bold tabular-nums">{fmt(cs.first_shift_records)}</div>
              </div>
              <div className="rounded border border-[var(--border)] p-2.5">
                <div className="text-[var(--text-secondary)]">Shift 1 distinct tags</div>
                <div className="text-lg font-bold tabular-nums">{fmt(cs.first_shift_unique_tag_names)}</div>
              </div>
              <p className="col-span-2 text-[11px] text-[var(--text-secondary)]">
                Both figures are retained transparently: the case narrative cites{" "}
                {cs.narrative_reported_unique_alarms} distinct alarms while the workbook
                contains {cs.day_unique_tag_names} unique TagName strings. Source timezone unverified.
              </p>
            </div>
          ) : (
            <p className="text-xs text-[var(--text-secondary)]">
              Import the authorized workbook to verify the 11 December 2020 counts.
            </p>
          )}
        </AnimatedCard>

        <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-3">
          {[
            {
              href: "/historical",
              title: "Historical Alarm Analysis",
              desc: "Frequency, rolling 10-min floods, Pareto bad actors, and tag history.",
              icon: History,
            },
            {
              href: "/chattering",
              title: "Chattering Analysis",
              desc: "Closed 60-second repetition proxy vs CHB labels and 30-min recurrence.",
              icon: Activity,
            },
            {
              href: "/predictions",
              title: "Next Alarm Prediction",
              desc: "5-category Markov transition probabilities vs persistence & majority baselines.",
              icon: GitCompareArrows,
            },
            {
              href: "/models",
              title: "Model Evaluation",
              desc: "Grouped validation metrics, confusion matrix, flood research, and 3 KPIs.",
              icon: ShieldCheck,
            },
          ].map((card) => {
            const Icon = card.icon;
            return (
              <Link
                key={card.href}
                href={card.href}
                className="panel p-4 flex flex-col justify-between gap-2 hover:border-[var(--primary)]/60 transition-colors"
              >
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <Icon className="w-4 h-4 text-[var(--primary)]" />
                  <span>{card.title}</span>
                </div>
                <p className="text-xs text-[var(--text-secondary)]">{card.desc}</p>
                <span className="text-xs text-[var(--primary)] inline-flex items-center gap-1">
                  Open <ArrowRight className="w-3.5 h-3.5" />
                </span>
              </Link>
            );
          })}
        </div>
      </div>
    </div>
  );
}
