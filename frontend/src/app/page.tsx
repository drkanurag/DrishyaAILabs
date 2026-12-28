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
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { staggerContainer } from "@/animations/variants";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { AnimatedCounter } from "@/components/ui/AnimatedCounter";
import { SkeletonCard } from "@/components/ui/SkeletonCard";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import { api } from "@/services/api";
import type { BadActorsResponse, OverviewMetrics } from "@/types/plant";

const PRIORITY_COLORS: Record<string, string> = {
  CRITICAL: "#F05D70",
  HIGH: "#FF875F",
  MEDIUM: "#FFB547",
  LOW: "#18D7CB",
  UNKNOWN: "#94A3B8",
};

export default function OverviewPage() {
  const reduceMotion = useReducedMotion();
  const { siteId, hours, role, environment } = useSession();
  const [simulating, setSimulating] = useState(false);
  const [ackBusyId, setAckBusyId] = useState<string | null>(null);
  const [ackError, setAckError] = useState<string | null>(null);
  const [ackNotice, setAckNotice] = useState<string | null>(null);
  const [badActorsTick, setBadActorsTick] = useState(0);
  const scopeKey = JSON.stringify([siteId, hours]);

  const [overviewRes, setOverviewRes] = useState<{
    key: string;
    data: OverviewMetrics | null;
    pending: boolean;
    error: string | null;
  }>({
    key: scopeKey,
    data: null,
    pending: Boolean(siteId),
    error: null,
  });

  // Single in-flight overview request + at most one trailing refresh per scope.
  // Same-scope alarm events never abort a healthy in-flight overview request.
  const inFlightRef = useRef<{
    controller: AbortController;
    scopeKey: string;
  } | null>(null);
  const trailingRef = useRef(false);
  const trailingTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(
    undefined,
  );
  const activeScopeRef = useRef(scopeKey);
  activeScopeRef.current = scopeKey;
  const mountedRef = useRef(true);

  const loadBadActors = useCallback(
    (signal: AbortSignal): Promise<BadActorsResponse> =>
      api.getBadActors(siteId, hours, signal, true),
    [siteId, hours],
  );
  const badActorsRes = useScopedResource(
    scopeKey,
    Boolean(siteId),
    loadBadActors,
    badActorsTick,
  );

  const runOverviewFetch = useCallback(() => {
    if (!siteId || !mountedRef.current) return;
    if (inFlightRef.current && inFlightRef.current.scopeKey === scopeKey) {
      trailingRef.current = true;
      return;
    }
    inFlightRef.current?.controller.abort();
    const controller = new AbortController();
    const reqScope = scopeKey;
    inFlightRef.current = { controller, scopeKey: reqScope };
    trailingRef.current = false;
    setOverviewRes((prev) => ({
      key: reqScope,
      data: prev.key === reqScope ? prev.data : null,
      pending: true,
      error: null,
    }));
    void api
      .getOverview(siteId, hours, controller.signal, true)
      .then((data) => {
        if (
          mountedRef.current &&
          !controller.signal.aborted &&
          activeScopeRef.current === reqScope
        ) {
          setOverviewRes({ key: reqScope, data, pending: false, error: null });
        }
      })
      .catch((err: unknown) => {
        if (
          mountedRef.current &&
          !controller.signal.aborted &&
          activeScopeRef.current === reqScope &&
          !(err instanceof DOMException && err.name === "AbortError")
        ) {
          const message =
            err instanceof Error ? err.message : "Unable to load overview";
          setOverviewRes((prev) => ({
            key: reqScope,
            data: prev.key === reqScope ? prev.data : null,
            pending: false,
            error: message,
          }));
        }
      })
      .finally(() => {
        if (inFlightRef.current?.controller === controller) {
          inFlightRef.current = null;
          if (
            mountedRef.current &&
            activeScopeRef.current === reqScope &&
            trailingRef.current
          ) {
            trailingRef.current = false;
            clearTimeout(trailingTimerRef.current);
            trailingTimerRef.current = setTimeout(() => {
              trailingTimerRef.current = undefined;
              if (mountedRef.current && activeScopeRef.current === reqScope) {
                runOverviewFetch();
              }
            }, 250);
          }
        }
      });
  }, [siteId, hours, scopeKey]);

  useEffect(() => {
    mountedRef.current = true;
    trailingRef.current = false;
    clearTimeout(trailingTimerRef.current);
    trailingTimerRef.current = undefined;
    runOverviewFetch();
    return () => {
      mountedRef.current = false;
      trailingRef.current = false;
      clearTimeout(trailingTimerRef.current);
      trailingTimerRef.current = undefined;
      inFlightRef.current?.controller.abort();
      inFlightRef.current = null;
    };
  }, [runOverviewFetch]);

  const overview = overviewRes.key === scopeKey ? overviewRes.data : null;
  const overviewError = overviewRes.key === scopeKey ? overviewRes.error : null;
  const overviewPending =
    overviewRes.key === scopeKey ? overviewRes.pending : Boolean(siteId);
  const badActors = badActorsRes.data?.bad_actors ?? [];
  const loading = overviewPending && !overview;

  const refreshOverview = useCallback(() => {
    runOverviewFetch();
  }, [runOverviewFetch]);
  const refreshAll = useCallback(() => {
    runOverviewFetch();
    setBadActorsTick((n) => n + 1);
  }, [runOverviewFetch]);

  useEffect(() => {
    let burstTimer: ReturnType<typeof setTimeout> | undefined;
    const onAlarmUpdate = () => {
      if (inFlightRef.current && inFlightRef.current.scopeKey === scopeKey) {
        trailingRef.current = true;
        return;
      }
      if (burstTimer) return;
      burstTimer = setTimeout(() => {
        burstTimer = undefined;
        refreshOverview();
      }, 250);
    };
    window.addEventListener("alarm-update", onAlarmUpdate);
    const fastTimer = setInterval(refreshOverview, 60000);
    const slowTimer = setInterval(() => setBadActorsTick((n) => n + 1), 300000);
    return () => {
      clearTimeout(burstTimer);
      clearInterval(fastTimer);
      clearInterval(slowTimer);
      window.removeEventListener("alarm-update", onAlarmUpdate);
    };
  }, [refreshOverview, scopeKey]);

  const handleSimulateBurst = async () => {
    setSimulating(true);
    try {
      await api.simulateEvent(siteId, "PI-204A", 2);
      refreshAll();
    } finally {
      setSimulating(false);
    }
  };

  const handleAcknowledge = async (eventId: string, rowKey: string) => {
    if (ackBusyId) return;
    setAckBusyId(rowKey);
    setAckError(null);
    setAckNotice(null);
    try {
      const ack = await api.acknowledgeAlarm(eventId);
      setAckNotice(
        `Acknowledged by ${ack.acknowledged_by} at ${new Date(ack.acknowledged_at).toLocaleTimeString()}.`,
      );
      refreshOverview();
    } catch (err) {
      const status =
        typeof err === "object" && err !== null && "status" in err
          ? Number((err as { status?: number }).status)
          : -1;
      if (status === 409) {
        setAckError(
          "This activation is already acknowledged, cleared, or no longer eligible. Refreshing queue.",
        );
      } else if (status === 403 || status === 401) {
        setAckError("You do not have permission to acknowledge this alarm.");
      } else if (status === 0 || status === 504) {
        setAckError(
          "Acknowledgement outcome is uncertain (network or timeout). Refresh to verify before retrying.",
        );
      } else {
        setAckError(
          err instanceof Error ? err.message : "Failed to acknowledge alarm.",
        );
      }
      refreshOverview();
    } finally {
      setAckBusyId(null);
    }
  };

  if (!loading && !overview)
    return (
      <div role="alert" className="panel p-4 text-sm space-y-2">
        <p className="text-[var(--danger)]">
          Overview unavailable{overviewRes.error ? `: ${overviewRes.error}` : "."}
        </p>
        <button
          onClick={refreshAll}
          className="px-3 py-1.5 rounded border border-[var(--border)] text-xs"
        >
          Retry
        </button>
      </div>
    );
  if (loading || !overview) {
    return (
      <div className="space-y-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <SkeletonCard height="h-80 lg:col-span-2" />
          <SkeletonCard height="h-80" />
        </div>
      </div>
    );
  }

  const pieData = Object.entries(overview.priority_distribution).map(
    ([name, val]) => ({
      name,
      value: val.count,
      pct: val.pct,
      color: PRIORITY_COLORS[name] || "#36A9F5",
    }),
  );

  const topActor = badActors.find((a) => a.occurrences > 1);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-3 flex-wrap">
            <h1 className="text-2xl font-bold tracking-tight">
              Operations overview
            </h1>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-[rgba(34,201,138,0.14)] text-[var(--success)] border border-[rgba(34,201,138,0.3)]">
              <span className="w-1.5 h-1.5 rounded-full bg-[var(--success)]" />
              Backend Connected ({overview.environment})
            </span>
          </div>
          <p className="text-sm text-[var(--text-secondary)] mt-1">
            Intelligent industrial operations and predictive alarm management ·
            Last updated: {new Date(overview.last_updated).toLocaleTimeString()}
          </p>
        </div>
        <div className="flex items-center gap-2.5">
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
            onClick={refreshAll}
            aria-label="Refresh metrics"
            className="p-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] hover:bg-[var(--surface-elevated)] text-[var(--text-secondary)]"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {overviewError ? (
        <div
          role="alert"
          className="panel p-3 text-xs flex flex-wrap items-center justify-between gap-2 border border-[var(--warning)]/40"
        >
          <span className="text-[var(--warning)]">
            Showing last good overview data for {siteId} (stale — refresh failed:{" "}
            {overviewError}).
          </span>
          <button
            type="button"
            onClick={refreshOverview}
            className="px-2.5 py-1 rounded border border-[var(--border)] text-[var(--text-primary)]"
          >
            Retry
          </button>
        </div>
      ) : null}

      {/* KPI Cards */}
      <motion.div
        variants={staggerContainer}
        initial={reduceMotion ? false : "hidden"}
        animate="visible"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
      >
        <AnimatedCard glow interactive staggerItem>
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span className="flex items-center gap-1.5">
              <Bell className="w-4 h-4 text-[var(--danger)]" /> Active Alarms
            </span>
            <span className="text-[11px] text-[var(--danger)]">Current state</span>
          </div>
          <div className="text-3xl font-bold mt-3">
            <AnimatedCounter value={overview.kpis.active_alarms} />
          </div>
          <div className="text-xs text-[var(--text-secondary)] mt-1">
            Uncleared · {overview.kpis.critical_alarms ?? 0} critical ·{" "}
            {overview.kpis.unacknowledged_alarms ??
              overview.unresolved_unack_total ??
              0}{" "}
            unack
          </div>
        </AnimatedCard>

        <AnimatedCard interactive staggerItem>
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span className="flex items-center gap-1.5">
              <Flame className="w-4 h-4 text-[var(--warning)]" />{" "}
              <Link href="/floods">Flood Windows</Link>
            </span>
            <span className="text-[11px] text-[var(--warning)]">{hours}h window</span>
          </div>
          <div className="text-3xl font-bold mt-3">
            <AnimatedCounter value={overview.kpis.flood_windows} />
          </div>
          <div className="text-xs text-[var(--text-secondary)] mt-1">
            Per-console 10-min peaks
          </div>
        </AnimatedCard>

        <AnimatedCard interactive staggerItem>
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span className="flex items-center gap-1.5">
              <Activity className="w-4 h-4 text-[var(--primary)]" />{" "}
              <Link href="/bad-actors">Chattering Tags</Link>
            </span>
            <span className="text-[11px] text-[var(--primary)]">30m Window</span>
          </div>
          <div className="text-3xl font-bold mt-3">
            <AnimatedCounter value={overview.kpis.chattering_tags} />
          </div>
          <div className="text-xs text-[var(--text-secondary)] mt-1">
            3 activations in 30 min · 2 repeats
          </div>
        </AnimatedCard>

        <AnimatedCard interactive staggerItem>
          <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
            <span className="flex items-center gap-1.5">
              <ShieldAlert className="w-4 h-4 text-[var(--secondary)]" />{" "}
              <Link href="/incidents">Open Incidents</Link>
            </span>
            <span className="text-[11px] text-[var(--secondary)]">Workflow</span>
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
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div>
              <h2 className="text-sm font-semibold">
                Alarm Activity Timeline ({hours}h)
              </h2>
              <p className="text-xs text-[var(--text-secondary)]">
                {overview.activations} activations ·{" "}
                {overview.previous_activations} in the preceding {hours}h
              </p>
            </div>
          </div>
          <div className="h-60 w-full min-w-0 max-w-full">
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <AreaChart data={overview.timeline}>
                <defs>
                  <linearGradient id="gradHigh" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#F05D70" stopOpacity={0.45} />
                    <stop offset="95%" stopColor="#F05D70" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="gradLow" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#18D7CB" stopOpacity={0.4} />
                    <stop offset="95%" stopColor="#18D7CB" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="rgba(150,190,210,0.08)"
                />
                <XAxis
                  dataKey="time"
                  tickFormatter={(v) =>
                    new Date(v).toLocaleString(undefined, {
                      day: "numeric",
                      month: "short",
                      hour: "2-digit",
                    })
                  }
                  stroke="#91A5B8"
                  fontSize={11}
                />
                <YAxis stroke="#91A5B8" fontSize={11} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text-primary)",
                    borderRadius: 10,
                    fontSize: 12,
                  }}
                />
                <Area
                  isAnimationActive={!reduceMotion}
                  animationDuration={350}
                  type="monotone"
                  dataKey="total"
                  stroke="#18D7CB"
                  fill="url(#gradLow)"
                  strokeWidth={2}
                />
                <Area
                  isAnimationActive={!reduceMotion}
                  animationDuration={350}
                  type="monotone"
                  dataKey="high"
                  stroke="#F05D70"
                  fill="url(#gradHigh)"
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-3">
          <h2 className="text-sm font-semibold mb-1">
            Alarm Priority Distribution
          </h2>
          <p className="text-xs text-[var(--text-secondary)] mb-3">
            Share across {hours}h events
          </p>
          <div className="h-44">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  isAnimationActive={!reduceMotion}
                  animationDuration={350}
                  data={pieData}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={48}
                  outerRadius={70}
                  paddingAngle={3}
                >
                  {pieData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text-primary)",
                    borderRadius: 10,
                    fontSize: 12,
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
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
            <span className="px-2 py-0.5 rounded bg-[rgba(255,181,71,0.14)] text-[var(--warning)] font-semibold">
              {overview.plant_risk_level}{" "}
            </span>
          </div>
        </AnimatedCard>
      </div>

      {/* Priority Queue & AI Investigation */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <AnimatedCard className="lg:col-span-7 overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div>
              <h2 className="text-sm font-semibold">
                Priority Alarm Queue ({overview.unresolved_unack_total ?? overview.unresolved_unack?.length ?? 0})
              </h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Open activations awaiting acknowledgement (severity-prioritized)
              </p>
            </div>
            <Link
              href="/alarms?view=queue"
              className="text-xs text-[var(--primary)] hover:underline inline-flex items-center gap-1"
            >
              View full queue <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
          {ackError ? (
            <div role="alert" className="mb-3 rounded border border-[var(--danger)]/40 p-2.5 text-xs text-[var(--danger)]">
              {ackError}
            </div>
          ) : null}
          {ackNotice ? (
            <div role="status" className="mb-3 rounded border border-[var(--success)]/40 p-2.5 text-xs text-[var(--success)]">
              {ackNotice}
            </div>
          ) : null}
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
                {overview.unresolved_unack?.slice(0, 6).map((ev) => (
                  <tr
                    key={ev.instance_id || ev.event_id}
                    className="hover:bg-[var(--surface-elevated)]/40"
                  >
                    <td className="py-2.5 pr-3">
                      <span
                        className="px-2 py-0.5 rounded text-[11px] font-semibold"
                        style={{
                          backgroundColor: `${PRIORITY_COLORS[(ev.priority || "UNKNOWN").toUpperCase()] || "#94A3B8"}22`,
                          color:
                            PRIORITY_COLORS[
                              (ev.priority || "UNKNOWN").toUpperCase()
                            ] || "#94A3B8",
                        }}
                      >
                        {(ev.priority || "UNKNOWN").toUpperCase()}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 font-medium">
                      <Link
                        href={`/alarms?event=${encodeURIComponent(ev.event_id)}`}
                        className="hover:underline text-[var(--primary)]"
                      >
                        {ev.tag_name}
                      </Link>{" "}
                      <span className="text-[var(--text-secondary)]">
                        ({ev.asset_id || "N/A"})
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 text-[var(--text-secondary)] max-w-[220px] truncate responsive-text">
                      {ev.message}
                    </td>
                    <td className="py-2.5 pr-3">
                      <span
                        className="text-[var(--danger)] font-medium"
                      >
                        {ev.state}
                      </span>
                    </td>
                    <td className="py-2.5 text-right">
                      {!ev.acknowledged_at ? (
                        <button
                          type="button"
                          disabled={ackBusyId !== null}
                          onClick={() =>
                            void handleAcknowledge(
                              ev.event_id,
                              ev.instance_id || ev.event_id,
                            )
                          }
                          className="px-2.5 py-1 rounded bg-[rgba(24,215,203,0.12)] text-[var(--primary)] hover:bg-[rgba(24,215,203,0.22)] font-medium disabled:opacity-50"
                        >
                          {ackBusyId === (ev.instance_id || ev.event_id)
                            ? "Sending…"
                            : "Acknowledge"}
                        </button>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                          <CheckCircle2 className="w-3.5 h-3.5 text-[var(--success)]" />{" "}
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
              <span className="px-2 py-0.5 rounded-full text-[11px] bg-[rgba(54,169,245,0.14)] text-[var(--secondary)]">
                Evidence-Backed
              </span>
            </div>
            <p className="text-sm leading-relaxed text-[var(--text-primary)]">
              {badActorsRes.error && !badActorsRes.data
                ? `Recurring alarm summary unavailable (${badActorsRes.error}).`
                : badActorsRes.pending && !badActorsRes.data
                  ? "Loading recurring alarm contributors…"
                  : topActor
                    ? `${topActor.tag_name} on ${topActor.asset_id || "plant asset"} is the #1 contributor (${topActor.occurrences} events, ${topActor.volume_pct}% of the selected period volume) with an average recurrence interval of ${topActor.avg_recurrence_interval_min} min.`
                    : "No repeated alarm clusters detected in the selected window."}
            </p>
            {badActorsRes.error ? (
              <div
                role="alert"
                className="mt-2 flex items-center justify-between gap-2 text-xs text-[var(--warning)]"
              >
                <span>
                  {badActorsRes.data
                    ? `Stale bad-actor data (${badActorsRes.error})`
                    : `Panel error: ${badActorsRes.error}`}
                </span>
                <button
                  type="button"
                  onClick={() => setBadActorsTick((n) => n + 1)}
                  className="px-2 py-0.5 rounded border border-[var(--border)] text-[var(--text-primary)]"
                >
                  Retry
                </button>
              </div>
            ) : null}
            <div className="grid grid-cols-2 gap-2.5 mt-4 text-xs">
              <div className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
                <div className="text-[var(--text-secondary)]">Console Load</div>
                <div className="font-semibold mt-0.5">
                  {overview.console_workload[0]?.console_id || "Unavailable"} (
                  {overview.console_workload[0]?.alarms_per_hour || 0}/hr)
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

      {/* Recent Operational Events */}
      <AnimatedCard>
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-sm font-semibold flex items-center gap-2">
            <Clock className="w-4 h-4 text-[var(--primary)]" /> Latest
            Unacknowledged Activations
          </h2>
          <Link
            href="/replay"
            className="text-xs text-[var(--primary)] hover:underline"
          >
            Open Incident Replay →
          </Link>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {overview.unresolved_unack?.slice(0, 3).map((ev) => (
            <div
              key={ev.event_id}
              className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
            >
              <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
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
    </div>
  );
}
