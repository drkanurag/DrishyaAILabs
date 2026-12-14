"use client";

import { motion, useReducedMotion } from "motion/react";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Bell,
  Bot,
  CheckCircle2,
  Clock,
  Flame,
  Plus,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { staggerContainer } from "@/animations/variants";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { AnimatedCounter } from "@/components/ui/AnimatedCounter";
import { SkeletonCard } from "@/components/ui/SkeletonCard";
import {
  api,
  site,
  hours,
  role,
  environment,
  plantTimezone,
  type UnresolvedAlarmPage,
} from "@/services/api";
import { ageLabel, shiftName } from "@/lib/operator";
import type { AlarmEvent, BadActor, OverviewMetrics } from "@/types/plant";

const PRIORITY_COLORS: Record<string, string> = {
  CRITICAL: "#F05D70",
  HIGH: "#FF875F",
  MEDIUM: "#FFB547",
  LOW: "#18D7CB",
};

const TimelineChart = dynamic(
  () => import("./overview-charts").then((m) => m.TimelineChart),
  { loading: () => <SkeletonCard height="h-60" /> },
);
const PriorityChart = dynamic(
  () => import("./overview-charts").then((m) => m.PriorityChart),
  { loading: () => <SkeletonCard height="h-44" /> },
);

export default function OverviewPage() {
  // Treat each site/window as a separate data scope. A key discards state
  // during render, before old queue rows or KPIs could paint in the new scope.
  return (
    <ScopedOverview
      key={JSON.stringify([site, hours])}
      siteId={site}
      windowHours={hours}
    />
  );
}

function ScopedOverview({
  siteId,
  windowHours,
}: {
  siteId: string;
  windowHours: number;
}) {
  const reduceMotion = useReducedMotion();
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [badActors, setBadActors] = useState<BadActor[]>([]);
  const [queue, setQueue] = useState<UnresolvedAlarmPage | null>(null);
  const [offset, setOffset] = useState(0);
  const [recent, setRecent] = useState<AlarmEvent[] | null>(null);
  const [overviewError, setOverviewError] = useState(false);
  const [queueError, setQueueError] = useState(false);
  const [queueUpdatedAt, setQueueUpdatedAt] = useState<Date | null>(null);
  const [actorError, setActorError] = useState(false);
  const [recentError, setRecentError] = useState(false);
  const [ackError, setAckError] = useState(false);
  const [ackBusy, setAckBusy] = useState(false);
  const [queueRefresh, setQueueRefresh] = useState(0);
  const [analyticsRefresh, setAnalyticsRefresh] = useState(0);
  const [simulating, setSimulating] = useState(false);
  const [pendingAck, setPendingAck] = useState<string | null>(null);
  const [showAnalytics, setShowAnalytics] = useState(role !== "operator");
  const [onboarding, setOnboarding] = useState(false);
  const [clock, setClock] = useState<Date | null>(null);

  useEffect(() => {
    setClock(new Date());
    const timer = setInterval(() => setClock(new Date()), 30000);
    setOnboarding(localStorage.getItem("drishya_onboarding_done") !== "1");
    return () => clearInterval(timer);
  }, []);

  const loadQueue = useCallback(() => setQueueRefresh((v) => v + 1), []);
  const loadAnalytics = useCallback(() => setAnalyticsRefresh((v) => v + 1), []);
  const loadData = useCallback(() => {
    loadQueue();
    loadAnalytics();
  }, [loadQueue, loadAnalytics]);
  useEffect(() => {
    if (!showAnalytics) return;
    let current = true;
    const controller = new AbortController();
    void api.getOverview(siteId, windowHours, controller.signal).then(
      (value) => {
        if (current) {
          setOverview(value);
          setOverviewError(false);
        }
      },
      () => {
        if (current) setOverviewError(true);
      },
    );
    return () => {
      current = false;
      controller.abort();
    };
  }, [analyticsRefresh, showAnalytics, siteId, windowHours]);

  useEffect(() => {
    let current = true;
    const controller = new AbortController();
    void api.getUnresolvedAlarms(siteId, offset, 8, controller.signal).then(
      (value) => {
        if (current) {
          setQueue(value);
          setQueueUpdatedAt(new Date());
          setQueueError(false);
        }
      },
      () => {
        if (current) setQueueError(true);
      },
    );
    return () => {
      current = false;
      controller.abort();
    };
  }, [queueRefresh, offset, siteId]);

  useEffect(() => {
    if (!showAnalytics) return;
    let current = true;
    const controller = new AbortController();
    void api.getBadActors(siteId, windowHours, controller.signal).then(
      (value) => {
        if (current) {
          setBadActors(value.bad_actors);
          setActorError(false);
        }
      },
      () => {
        if (current) setActorError(true);
      },
    );
    void api.getEvents({ site_id: siteId, hours: windowHours, limit: 3 }, controller.signal).then(
      (value) => {
        if (current) {
          setRecent(value.items);
          setRecentError(false);
        }
      },
      () => {
        if (current) setRecentError(true);
      },
    );
    return () => {
      current = false;
      controller.abort();
    };
  }, [analyticsRefresh, showAnalytics, siteId, windowHours]);

  useEffect(() => {
    let queued: ReturnType<typeof setTimeout> | undefined;
    const update = () => {
      if (queued !== undefined) return;
      queued = setTimeout(() => {
        queued = undefined;
        loadQueue();
      }, 250);
    };
    window.addEventListener("alarm-update", update);
    const timer = setInterval(loadAnalytics, 60000);
    return () => {
      clearInterval(timer);
      clearTimeout(queued);
      window.removeEventListener("alarm-update", update);
    };
  }, [loadAnalytics, loadQueue]);

  const handleSimulateBurst = async () => {
    setSimulating(true);
    try {
      await api.simulateEvent(siteId, "PI-204A", 2);
      loadData();
    } finally {
      setSimulating(false);
    }
  };

  const handleAcknowledge = async (id: string) => {
    if (ackBusy) return;
    setAckBusy(true);
    setAckError(false);
    try {
      await api.acknowledgeAlarm(id);
      setPendingAck(null);
      loadQueue();
    } catch {
      setAckError(true);
    } finally {
      setAckBusy(false);
    }
  };

  const pieData = Object.entries(overview?.priority_distribution ?? {}).map(
    ([name, val]) => ({
      name,
      value: val.count,
      pct: val.pct,
      color: PRIORITY_COLORS[name] || "#36A9F5",
    }),
  );

  const topActor = badActors.find((a) => a.occurrences > 1);
  const visibleQueue = queue?.offset === offset ? queue : null;
  const attention = visibleQueue?.items ?? [];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-3 flex-wrap">
            <h1 className="text-2xl font-bold tracking-tight">
              Operations overview
            </h1>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-[rgba(34,201,138,0.14)] text-[#22C98A] border border-[rgba(34,201,138,0.3)]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#22C98A]" />
              {environment || "Environment unavailable"}
            </span>
          </div>
          <p className="text-sm text-[var(--text-secondary)] mt-1 break-words">
            {clock ? shiftName(clock, plantTimezone) : "Shift not known yet"} ·{" "}
            {clock ? clock.toLocaleString() : ""} · Alarm queue updated:{" "}
            {queueUpdatedAt && !queueError
              ? queueUpdatedAt.toLocaleTimeString()
              : "Unavailable"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            hidden={role === "operator" || environment !== "SIMULATION"}
            onClick={handleSimulateBurst}
            disabled={simulating}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold bg-[rgba(24,215,203,0.14)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] hover:bg-[rgba(24,215,203,0.22)] transition-colors disabled:opacity-50"
          >
            <Plus className="w-3.5 h-3.5" />
            {simulating ? "Simulating..." : "Simulate Alarm Events"}
          </button>
          <button
            onClick={loadData}
            aria-label="Refresh metrics"
            className="p-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] hover:bg-[var(--surface-elevated)] text-[var(--text-secondary)]"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Needs Your Attention */}
      <AnimatedCard glow>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2
              id="attention-heading"
              className="text-base font-semibold flex items-center gap-2"
            >
              <ShieldAlert className="w-4 h-4 text-[#F05D70]" /> Needs Your
              Attention
            </h2>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              Unresolved alarms, including acknowledged alarms that remain
              active. Priority comes from the plant configuration.
            </p>
          </div>
        </div>
        {!queueError && queue && (
          <p className="text-xs mt-2">
            {queue.total_unresolved} unresolved · {queue.total_critical} critical ·{" "}
            {queue.total_unacknowledged} unacknowledged
          </p>
        )}
        {queueError ? (
          <p role="alert">
            Alarm queue unavailable. <button onClick={loadQueue}>Retry</button>
          </p>
        ) : !visibleQueue ? (
          <p role="status" className="mt-3">
            Loading alarm queue…
          </p>
        ) : attention.length === 0 ? (
          <p className="text-xs text-[var(--text-secondary)] mt-3">
            No unresolved alarms on this page.
          </p>
        ) : (
          <ul className="mt-3 space-y-2">
            {attention.map((event) => {
              const priority = (event.priority || "MEDIUM").toUpperCase();
              const count = event.repeat_count;
              return (
                <li
                  key={event.alarm_id}
                  className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)] flex flex-col gap-2 md:flex-row md:items-center md:justify-between"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span
                        className="px-2 py-0.5 rounded font-semibold"
                        style={{
                          backgroundColor: `${PRIORITY_COLORS[priority] || "#36A9F5"}22`,
                          color: PRIORITY_COLORS[priority] || "#36A9F5",
                        }}
                      >
                        {priority}
                      </span>
                      <span className="font-semibold text-sm">
                        {event.tag_name}
                      </span>
                      <span className="text-[var(--text-secondary)]">
                        {event.asset_id || "No asset recorded"}
                      </span>
                      {count > 0 ? (
                        <span className="px-2 py-0.5 rounded bg-[rgba(255,181,71,0.14)] text-[#FFB547]">
                          {count} {count === 1 ? "repetition" : "repetitions"}
                        </span>
                      ) : null}
                    </div>
                    <p className="text-xs text-[var(--text-secondary)] mt-1 truncate">
                      {event.message}
                    </p>
                    <p className="text-[11px] text-[var(--text-secondary)] mt-1">
                      Occurred {ageLabel(event.occurred_at)} · {event.state} ·{" "}
                      {event.acknowledged_at
                        ? "Acknowledged"
                        : "Not acknowledged"}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <a
                      href={"/alarms?event=" + encodeURIComponent(event.alarm_id)}
                      className="px-3 py-2 rounded-lg text-xs border border-[var(--border)] min-h-11 inline-flex items-center"
                    >
                      Open detail
                    </a>
                    {event.acknowledged_at ? null : pendingAck ===
                      event.alarm_id ? (
                      <button
                        disabled={ackBusy}
                        onClick={() => handleAcknowledge(event.alarm_id)}
                        className="px-3 py-2 rounded-lg text-xs font-semibold bg-[#F05D70] text-[#07111B] min-h-11"
                      >
                        Confirm acknowledge
                      </button>
                    ) : (
                      <button
                        onClick={() => setPendingAck(event.alarm_id)}
                        className="px-3 py-2 rounded-lg text-xs font-semibold bg-[rgba(24,215,203,0.16)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] min-h-11"
                      >
                        Acknowledge
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        {ackError && (
          <p role="alert">
            Acknowledgement failed. Check the connection and try again.
          </p>
        )}
        <nav aria-label="Alarm queue pages" className="flex gap-4 mt-3">
          <button
            disabled={offset === 0}
            onClick={() => {
              setQueueError(false);
              setOffset(Math.max(0, offset - 8));
            }}
          >
            Previous
          </button>
          <button
            disabled={queueError || visibleQueue?.next_offset == null}
            onClick={() => {
              if (visibleQueue?.next_offset != null) {
                setQueueError(false);
                setOffset(visibleQueue.next_offset);
              }
            }}
          >
            Next
          </button>
        </nav>
        <p className="text-[11px] text-[var(--text-secondary)] mt-2">
          Acknowledge means a person has seen the alarm. It does not clear the
          alarm or close an incident.
        </p>
      </AnimatedCard>

      {/* Quick actions */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 text-xs">
        {[
          ["/alarms?priority=CRITICAL", "Critical alarms"],
          ["/bad-actors", "Repeated alarms"],
          ["/floods", "Alarm floods"],
          ["/incidents", "Open incidents"],
          ["/equipment", "Equipment"],
          ["/handover", "Shift handover"],
        ].map(([href, label]) => (
          <Link
            key={href}
            href={href}
            className="min-h-11 flex items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-3 font-medium hover:bg-[var(--surface-elevated)]"
          >
            {label}
          </Link>
        ))}
      </div>

      {onboarding ? (
        <AnimatedCard>
          <h2 className="text-sm font-semibold">
            New here? Start with three steps
          </h2>
          <ol className="text-xs text-[var(--text-secondary)] mt-2 space-y-1 list-decimal list-inside">
            <li>Read the alarms in Needs Your Attention.</li>
            <li>Open one alarm and read the approved checks.</li>
            <li>Confirm an acknowledgement only after you look at it.</li>
          </ol>
          <div className="flex flex-wrap gap-2 mt-3">
            <Link
              href="/help"
              className="px-3 py-2 rounded-lg text-xs bg-[rgba(24,215,203,0.16)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] min-h-11 inline-flex items-center"
            >
              Open the short guide
            </Link>
            <button
              onClick={() => {
                localStorage.setItem("drishya_onboarding_done", "1");
                setOnboarding(false);
              }}
              className="px-3 py-2 rounded-lg text-xs border border-[var(--border)] min-h-11"
            >
              Got it
            </button>
          </div>
        </AnimatedCard>
      ) : null}

      <div className="flex justify-end">
        <button
          onClick={() => setShowAnalytics((value) => !value)}
          aria-expanded={showAnalytics}
          className="px-3 py-2 rounded-lg text-xs border border-[var(--border)] min-h-11"
        >
          {showAnalytics ? "Hide analytics" : "Show analytics"}
        </button>
      </div>

      {showAnalytics && overviewError && (
        <p role="alert">
          Overview unavailable. <button onClick={loadAnalytics}>Retry</button>
        </p>
      )}
      {showAnalytics && !overview && !overviewError && <SkeletonCard />}
      {showAnalytics && overview && !overviewError ? (
        <>
          {/* KPI Cards */}
          <motion.div
            variants={staggerContainer}
            initial={reduceMotion ? false : "hidden"}
            animate="visible"
            className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
          >
            <AnimatedCard glow>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
                <span className="flex items-center gap-1.5">
                  <Bell className="w-4 h-4 text-[#F05D70]" /> Active Alarms
                </span>
                <span className="text-[11px] text-[#F05D70]">
                  Current state
                </span>
              </div>
              <div className="text-3xl font-bold mt-3">
                <AnimatedCounter value={queue?.total_unresolved ?? overview.kpis.active_alarms} />
              </div>
              <div className="text-xs text-[var(--text-secondary)] mt-1">
                Uncleared instances · {queue?.total_critical ?? overview.kpis.critical_alarms ?? 0} critical
              </div>
            </AnimatedCard>

            <AnimatedCard>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
                <span className="flex items-center gap-1.5">
                  <Flame className="w-4 h-4 text-[#FFB547]" />{" "}
                  <Link href="/floods">Flood Windows</Link>
                </span>
                <span className="text-[11px] text-[#FFB547]">
                  {windowHours}h window
                </span>
              </div>
              <div className="text-3xl font-bold mt-3">
                <AnimatedCounter value={overview.kpis.flood_windows} />
              </div>
              <div className="text-xs text-[var(--text-secondary)] mt-1">
                Per-console 10-min peaks
              </div>
            </AnimatedCard>

            <AnimatedCard>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
                <span className="flex items-center gap-1.5">
                  <Activity className="w-4 h-4 text-[#18D7CB]" />{" "}
                  <Link href="/bad-actors">Operational Recurrence</Link>
                </span>
                <span className="text-[11px] text-[#18D7CB]">Rolling 30 min</span>
              </div>
              <div className="text-3xl font-bold mt-3">
                <AnimatedCounter value={overview.kpis.chattering_tags} />
              </div>
              <div className="text-xs text-[var(--text-secondary)] mt-1">
                Default: initial activation + 2 repeats in 30 min for the same alarm. The PDF study rule uses 3 occurrences in 60 seconds.
              </div>
            </AnimatedCard>

            <AnimatedCard>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
                <span className="flex items-center gap-1.5">
                  <ShieldAlert className="w-4 h-4 text-[#36A9F5]" />{" "}
                  <Link href="/incidents">Open Incidents</Link>
                </span>
                <span className="text-[11px] text-[#36A9F5]">Workflow</span>
              </div>
              <div className="text-3xl font-bold mt-3">
                <AnimatedCounter value={overview.kpis.open_incidents} />
              </div>
              <div className="text-xs text-[var(--text-secondary)] mt-1">
                Active operational investigations
              </div>
            </AnimatedCard>
          </motion.div>

          {/* Main Analytics Row */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <AnimatedCard className="lg:col-span-6">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="text-sm font-semibold">
                    Alarm Activity Timeline ({windowHours}h)
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)]">
                    {overview.activations} activations ·{" "}
                    {overview.previous_activations} in the preceding {windowHours}h
                  </p>
                </div>
              </div>
              <div className="h-60 w-full min-w-0 max-w-full">
                <TimelineChart
                  data={overview.timeline}
                  reduceMotion={reduceMotion}
                />
              </div>
            </AnimatedCard>

            <AnimatedCard className="lg:col-span-3">
              <h2 className="text-sm font-semibold mb-1">
                Alarm Priority Distribution
              </h2>
              <p className="text-xs text-[var(--text-secondary)] mb-3">
                Share across {windowHours}h events
              </p>
              <div className="h-44">
                <PriorityChart pieData={pieData} reduceMotion={reduceMotion} />
              </div>
              <div className="space-y-1.5 mt-2">
                {pieData.map((d) => (
                  <div
                    key={d.name}
                    className="flex items-center justify-between text-xs"
                  >
                    <span className="flex items-center gap-2">
                      <span
                        className="w-2.5 h-2.5 rounded-full"
                        style={{ backgroundColor: d.color }}
                      />
                      {d.name}
                    </span>
                    <span className="text-[var(--text-secondary)] tabular-nums">
                      {d.value} ({d.pct}%)
                    </span>
                  </div>
                ))}
              </div>
            </AnimatedCard>

            <AnimatedCard className="lg:col-span-3 flex flex-col justify-between">
              <div>
                <h2 className="text-sm font-semibold">Workload risk index</h2>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                  {Object.entries(overview.risk_contributions || {})
                    .filter(([, v]) => v)
                    .map(([key, v]) => key.replaceAll("_", " ") + " +" + v)
                    .join(" · ") || "No contributing signals"}
                </p>
              </div>
              <div className="my-4 flex flex-col items-center justify-center">
                <div className="w-32 h-32 rounded-full border-4 border-[rgba(24,215,203,0.3)] flex flex-col items-center justify-center bg-[rgba(24,215,203,0.06)]">
                  <span className="text-[10px] tracking-widest text-[var(--primary)] font-semibold">
                    {overview.environment}
                  </span>
                  <span className="text-3xl font-bold tabular-nums mt-0.5">
                    {overview.plant_risk_score}
                  </span>
                  <span className="text-xs text-[var(--text-secondary)]">
                    / 100
                  </span>
                </div>
              </div>
              <div className="flex items-center justify-between text-xs border-t border-[var(--border)] pt-3">
                <span className="text-[var(--text-secondary)] max-w-[65%]">
                  {overview.risk_explanation || "No data"}
                </span>
                <span className="px-2 py-0.5 rounded bg-[rgba(255,181,71,0.14)] text-[#FFB547] font-semibold">
                  {overview.plant_risk_level}{" "}
                </span>
              </div>
            </AnimatedCard>
          </div>

          {/* Priority Queue & AI Investigation */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <AnimatedCard className="lg:col-span-7 overflow-hidden">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h2 className="text-sm font-semibold">
                    Priority Alarm Queue
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Unresolved alarms on the current queue page
                  </p>
                </div>
                <Link
                  href="/alarms"
                  className="text-xs text-[var(--primary)] hover:underline inline-flex items-center gap-1"
                >
                  View all alarms <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
              <div className="responsive-table">
                <table className="w-full text-xs text-left">
                  <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="py-2 pr-3">Priority</th>
                      <th className="py-2 pr-3">Tag / Asset</th>
                      <th className="py-2 pr-3">Message</th>
                      <th className="py-2 pr-3">State</th>
                      <th className="py-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {(queueError ? [] : attention).map((ev) => (
                      <tr
                        key={ev.alarm_id}
                        className="hover:bg-[var(--surface-elevated)]/40"
                      >
                        <td className="py-2.5 pr-3">
                          <span
                            className="px-2 py-0.5 rounded text-[11px] font-semibold"
                            style={{
                              backgroundColor: `${PRIORITY_COLORS[(ev.priority || "MEDIUM").toUpperCase()] || "#36A9F5"}22`,
                              color:
                                PRIORITY_COLORS[
                                  (ev.priority || "MEDIUM").toUpperCase()
                                ] || "#36A9F5",
                            }}
                          >
                            {ev.priority || "MEDIUM"}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 font-medium">
                          {ev.tag_name}{" "}
                          <span className="text-[var(--text-secondary)]">
                            ({ev.asset_id || "N/A"})
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 text-[var(--text-secondary)] max-w-[220px] truncate responsive-text">
                          {ev.message}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={
                              ev.state === "ACTIVE"
                                ? "text-[#F05D70] font-medium"
                                : "text-[#22C98A]"
                            }
                          >
                            {ev.state}
                          </span>
                        </td>
                        <td className="py-2.5 text-right">
                          {ev.state === "ACTIVE" && !ev.acknowledged_at ? (
                            <button
                              onClick={() => {
                                setPendingAck(ev.alarm_id);
                                document
                                  .getElementById("attention-heading")
                                  ?.scrollIntoView({ block: "center" });
                              }}
                              className="px-2.5 py-1 rounded bg-[rgba(24,215,203,0.12)] text-[var(--primary)] hover:bg-[rgba(24,215,203,0.22)] font-medium"
                            >
                              Acknowledge
                            </button>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                              <CheckCircle2 className="w-3.5 h-3.5 text-[#22C98A]" />{" "}
                              Done
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </AnimatedCard>

            <AnimatedCard
              className="lg:col-span-5 flex flex-col justify-between"
              glow
            >
              <div>
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <Bot className="w-4 h-4 text-[var(--primary)]" />
                    <h2 className="text-sm font-semibold">
                      Recurring alarm summary
                    </h2>
                  </div>
                  <span className="px-2 py-0.5 rounded-full text-[11px] bg-[rgba(54,169,245,0.14)] text-[#36A9F5]">
                    Evidence-Backed
                  </span>
                </div>
                <p className="text-sm leading-relaxed text-[var(--text-primary)]">
                  {actorError
                    ? "Repeated alarm analysis unavailable."
                    : topActor
                      ? `${topActor.tag_name} on ${topActor.asset_id || "plant asset"} is the #1 contributor (${topActor.occurrences} events, ${topActor.volume_pct}% of the selected period volume) with an average recurrence interval of ${topActor.avg_recurrence_interval_min} min.`
                      : "No repeated alarm clusters detected in the selected window."}
                </p>
                <div className="grid grid-cols-2 gap-2.5 mt-4 text-xs">
                  <div className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
                    <div className="text-[var(--text-secondary)]">
                      Console Load
                    </div>
                    <div className="font-semibold mt-0.5">
                      {overview.console_workload[0]?.console_id ||
                        "Unavailable"}{" "}
                      ({overview.console_workload[0]?.alarms_per_hour || 0}/hr)
                    </div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
                    <div className="text-[var(--text-secondary)]">
                      Data Provenance
                    </div>
                    <div className="font-semibold mt-0.5">
                      {overview.environment}
                    </div>
                  </div>
                </div>
              </div>

              <Link
                href="/copilot"
                className="mt-5 w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg bg-gradient-to-r from-[#18D7CB] to-[#36A9F5] text-[#07111B] font-semibold text-xs hover:opacity-95 transition-opacity"
              >
                Investigate with Drishya AI Copilot{" "}
                <ArrowRight className="w-4 h-4" />
              </Link>
            </AnimatedCard>
          </div>
        </>
      ) : null}
      {showAnalytics && (
        <AnimatedCard>
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold flex items-center gap-2">
              <Clock className="w-4 h-4 text-[var(--primary)]" /> Recent
              Operational Events
            </h2>
            <Link
              href="/replay"
              className="text-xs text-[var(--primary)] hover:underline"
            >
              Open Incident Replay →
            </Link>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {recentError && <p role="alert">Recent events unavailable.</p>}
            {!recent && !recentError && (
              <p role="status">Loading recent events…</p>
            )}
            {!recentError &&
              recent?.map((ev) => (
                <div
                  key={ev.event_id}
                  className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
                    <span>{new Date(ev.occurred_at).toLocaleTimeString()}</span>
                    <span className="text-[11px]">{ev.provenance}</span>
                  </div>
                  <div className="text-sm font-medium mt-1 flex items-center gap-1.5">
                    <AlertCircle className="w-3.5 h-3.5 text-[var(--primary)] shrink-0" />
                    {ev.tag_name} — {ev.state}
                  </div>
                  <div className="text-xs text-[var(--text-secondary)] mt-1 truncate">
                    {ev.message}
                  </div>
                </div>
              ))}
          </div>
        </AnimatedCard>
      )}
    </div>
  );
}
