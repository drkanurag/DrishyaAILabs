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
import { api, site, hours, role, environment } from "@/services/api";
import { ageLabel, shiftName, sortAttention } from "@/lib/operator";
import type { AlarmEvent, BadActor, OverviewMetrics } from "@/types/plant";

const PRIORITY_COLORS: Record<string, string> = {
  CRITICAL: "#F05D70",
  HIGH: "#FF875F",
  MEDIUM: "#FFB547",
  LOW: "#18D7CB",
};

export default function OverviewPage() {
  const reduceMotion = useReducedMotion();
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [events, setEvents] = useState<AlarmEvent[]>([]);
  const [badActors, setBadActors] = useState<BadActor[]>([]);
  const [loading, setLoading] = useState(true);
  const [simulating, setSimulating] = useState(false);
  const [sort, setSort] = useState<"priority" | "oldest">("priority");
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

  const loadData = useCallback(async () => {
    try {
      const [ov, ev, ba] = await Promise.all([
        api.getOverview(site, hours),
        api.getEvents({ site_id: site, hours, limit: 8 }),
        api.getBadActors(site, hours),
      ]);
      setOverview(ov);
      setEvents(ev.items);
      setBadActors(ba.bad_actors);
    } catch (err) {
      console.error("Failed to load overview:", err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
    const refresh = () => {
      void loadData();
    };
    window.addEventListener("alarm-update", refresh);
    const timer = setInterval(refresh, 60000);
    return () => {
      clearInterval(timer);
      window.removeEventListener("alarm-update", refresh);
    };
  }, [loadData]);

  const handleSimulateBurst = async () => {
    setSimulating(true);
    try {
      await api.simulateEvent(site, "PI-204A", 2);
      await loadData();
    } finally {
      setSimulating(false);
    }
  };

  const handleAcknowledge = async (id: string) => {
    await api.acknowledgeAlarm(id);
    await loadData();
  };

  if (!loading && !overview)
    return (
      <p role="alert">
        Overview unavailable. <button onClick={loadData}>Retry</button>
      </p>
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
  const repeats = new Map(
    badActors.map((actor) => [actor.tag_name, actor.occurrences]),
  );
  const attention = sortAttention(
    events.filter(
      (event) => event.state === "ACTIVE" && !event.acknowledged_at,
    ),
    sort,
  );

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
              Backend Connected ({overview.environment})
            </span>
          </div>
          <p className="text-sm text-[var(--text-secondary)] mt-1 break-words">
            {clock ? shiftName(clock) : "Shift not known yet"} ·{" "}
            {clock ? clock.toLocaleString() : ""} · Last data update:{" "}
            {new Date(overview.last_updated).toLocaleTimeString()}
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
            <h2 className="text-base font-semibold flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-[#F05D70]" /> Needs Your
              Attention
            </h2>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              Active alarms that no one has acknowledged. Priority comes from
              the plant configuration.
            </p>
          </div>
          <label className="text-xs flex items-center gap-2">
            Sort
            <select
              aria-label="Sort alarms needing attention"
              className="field"
              value={sort}
              onChange={(event) =>
                setSort(event.target.value === "oldest" ? "oldest" : "priority")
              }
            >
              <option value="priority">Priority first</option>
              <option value="oldest">Waiting longest</option>
            </select>
          </label>
        </div>
        {attention.length === 0 ? (
          <p className="text-xs text-[var(--text-secondary)] mt-3">
            No active alarm is waiting for acknowledgement in the selected{" "}
            {hours}h window. Open the Alarm Centre to review acknowledged or
            cleared alarms.
          </p>
        ) : (
          <ul className="mt-3 space-y-2">
            {attention.slice(0, 6).map((event) => {
              const priority = (event.priority || "MEDIUM").toUpperCase();
              const count = repeats.get(event.tag_name) || 0;
              return (
                <li
                  key={event.event_id}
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
                      {count > 1 ? (
                        <span className="px-2 py-0.5 rounded bg-[rgba(255,181,71,0.14)] text-[#FFB547]">
                          Repeated {count} times in {hours}h
                        </span>
                      ) : null}
                    </div>
                    <p className="text-xs text-[var(--text-secondary)] mt-1 truncate">
                      {event.message}
                    </p>
                    <p className="text-[11px] text-[var(--text-secondary)] mt-1">
                      Occurred {ageLabel(event.occurred_at)} · State ACTIVE ·
                      Not acknowledged
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <a
                      href={"/alarms?tag=" + encodeURIComponent(event.tag_name)}
                      className="px-3 py-2 rounded-lg text-xs border border-[var(--border)] min-h-11 inline-flex items-center"
                    >
                      Open detail
                    </a>
                    {pendingAck === event.event_id ? (
                      <button
                        onClick={async () => {
                          await handleAcknowledge(event.event_id);
                          setPendingAck(null);
                        }}
                        className="px-3 py-2 rounded-lg text-xs font-semibold bg-[#F05D70] text-[#07111B] min-h-11"
                      >
                        Confirm acknowledge
                      </button>
                    ) : (
                      <button
                        onClick={() => setPendingAck(event.event_id)}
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

      {showAnalytics ? (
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
                <AnimatedCounter value={overview.kpis.active_alarms} />
              </div>
              <div className="text-xs text-[var(--text-secondary)] mt-1">
                Uncleared tags · {overview.kpis.critical_alarms ?? 0} critical
              </div>
            </AnimatedCard>

            <AnimatedCard>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
                <span className="flex items-center gap-1.5">
                  <Flame className="w-4 h-4 text-[#FFB547]" />{" "}
                  <Link href="/floods">Flood Windows</Link>
                </span>
                <span className="text-[11px] text-[#FFB547]">
                  {hours}h window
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
                  <Link href="/bad-actors">Chattering Tags</Link>
                </span>
                <span className="text-[11px] text-[#18D7CB]">30m Window</span>
              </div>
              <div className="text-3xl font-bold mt-3">
                <AnimatedCounter value={overview.kpis.chattering_tags} />
              </div>
              <div className="text-xs text-[var(--text-secondary)] mt-1">
                3 activations in 30 min · 2 repeats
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
                        <stop
                          offset="5%"
                          stopColor="#F05D70"
                          stopOpacity={0.45}
                        />
                        <stop
                          offset="95%"
                          stopColor="#F05D70"
                          stopOpacity={0}
                        />
                      </linearGradient>
                      <linearGradient id="gradLow" x1="0" y1="0" x2="0" y2="1">
                        <stop
                          offset="5%"
                          stopColor="#18D7CB"
                          stopOpacity={0.4}
                        />
                        <stop
                          offset="95%"
                          stopColor="#18D7CB"
                          stopOpacity={0}
                        />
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
                        backgroundColor: "#0D1B28",
                        borderColor: "rgba(150,190,210,0.2)",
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
                        backgroundColor: "#0D1B28",
                        borderColor: "rgba(150,190,210,0.2)",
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
                    Most recent alarm events with operator acknowledgement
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
                    {events.slice(0, 6).map((ev) => (
                      <tr
                        key={ev.event_id}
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
                              onClick={() => handleAcknowledge(ev.event_id)}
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
                  {topActor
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

          {/* Recent Operational Events */}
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
              {events.slice(0, 3).map((ev) => (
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
        </>
      ) : null}
    </div>
  );
}
