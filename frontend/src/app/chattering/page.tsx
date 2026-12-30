"use client";

import { Activity } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { AskAiLink } from "@/components/ui/AskAiLink";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import { api } from "@/services/api";

function fmt(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString()
    : "Unavailable";
}

export default function ChatteringAnalysisPage() {
  const { siteId } = useSession();
  const [plantArea, setPlantArea] = useState<string>("");
  const [alarmGroup, setAlarmGroup] = useState("");
  const [alarmType, setAlarmType] = useState("");
  const [severity, setSeverity] = useState("");
  const [tag, setTag] = useState("");
  const [debouncedTag, setDebouncedTag] = useState("");
  const [retryTick, setRetryTick] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedTag(tag.trim()), 250);
    return () => clearTimeout(t);
  }, [tag]);

  const loadStatus = useCallback(
    (signal: AbortSignal) =>
      api.datasetStatus(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );
  const statusRes = useScopedResource(
    JSON.stringify(["chat-status", siteId]),
    Boolean(siteId),
    loadStatus,
    retryTick,
  );
  const revisionId = statusRes.data?.historical.active_revision_id ?? null;

  const query = useMemo(() => {
    const p = new URLSearchParams();
    p.set("window_minutes", "1");
    p.set("min_repeats", "3");
    if (revisionId) p.set("revision_id", revisionId);
    if (plantArea) p.set("plant_area", plantArea);
    if (alarmGroup) p.set("alarm_group", alarmGroup);
    if (alarmType) p.set("alarm_type", alarmType);
    if (severity) p.set("severity", severity);
    if (debouncedTag) p.set("tag", debouncedTag);
    return p.toString();
  }, [revisionId, plantArea, alarmGroup, alarmType, severity, debouncedTag]);

  const loadChattering = useCallback(
    (signal: AbortSignal) =>
      api.historicalChattering(query, siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [query, siteId],
  );
  const loadEval = useCallback(
    (signal: AbortSignal) =>
      api.historicalModelEvaluation(siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [siteId],
  );

  const chatRes = useScopedResource(
    JSON.stringify(["chat", siteId, query]),
    Boolean(siteId && revisionId),
    loadChattering,
    retryTick,
  );
  const evalRes = useScopedResource(
    JSON.stringify(["chat-eval", siteId]),
    Boolean(siteId),
    loadEval,
    retryTick,
  );

  const data = chatRes.data;
  const rows = data?.tags ?? [];
  const recurring30 = rows.filter((r) => r.recurring_30_minute);
  const chbProfile = evalRes.data?.chattering_classification.chb_profile as
    | { by_alarm_type?: Record<string, { rows: number; chb_positive: number; chb_rate: number }> }
    | null
    | undefined;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <Activity className="w-5 h-5 text-[var(--primary)]" /> Chattering Analysis
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Primary case-study definition: <strong>3 or more records of the same tag within a closed rolling 60-second window</strong> (third observation confirms repetition).
          </p>
        </div>
        <AskAiLink
          context={{
            section: "chattering",
            revisionId,
            plantArea: plantArea || null,
            alarmGroup: alarmGroup || null,
            alarmType: alarmType || null,
            tagName: debouncedTag || null,
          }}
        />
      </div>

      {/* 4-Way Concept Distinction */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
        <AnimatedCard>
          <div className="font-semibold text-[var(--primary)]">1. 60-Second Proxy (Primary)</div>
          <p className="text-[var(--text-secondary)] mt-1">
            ≥3 same-tag observations inside a closed 60s rolling window. Observed count:{" "}
            <strong className="text-[var(--text-primary)]">
              {chatRes.pending && !data ? "Loading…" : fmt(data?.case_proxy_count)}
            </strong>{" "}
            tags.
          </p>
        </AnimatedCard>
        <AnimatedCard>
          <div className="font-semibold">2. Workbook CHB Label</div>
          <p className="text-[var(--text-secondary)] mt-1">
            Retrospective supervised label in Training/Test sheets (no linked event timestamps).
          </p>
        </AnimatedCard>
        <AnimatedCard>
          <div className="font-semibold text-[var(--text-secondary)]">3. Lifecycle Chattering</div>
          <p className="text-[var(--text-secondary)] mt-1">
            Unavailable — historical workbook lacks ACTIVE/CLEARED transitions.
          </p>
        </AnimatedCard>
        <AnimatedCard>
          <div className="font-semibold text-[var(--warning)]">4. Future Forecast</div>
          <p className="text-[var(--text-secondary)] mt-1">
            Disabled — no model met ≥90% recall and ≥70% specificity (NO_ACCEPTABLE_THRESHOLD).
          </p>
        </AnimatedCard>
      </div>

      {/* Consistent Filters */}
      <div className="panel p-3 flex flex-wrap items-center gap-2 text-xs">
        <select
          aria-label="Scope"
          className="field"
          value={plantArea}
          onChange={(e) => setPlantArea(e.target.value)}
        >
          <option value="">Overall plant</option>
          <option value="Evaporator">Evaporators 1–4</option>
          <option value="Miscellaneous">Miscellaneous</option>
        </select>
        <select
          aria-label="Alarm group"
          className="field"
          value={alarmGroup}
          onChange={(e) => setAlarmGroup(e.target.value)}
        >
          <option value="">All groups</option>
          {["Evap 1", "Evap 2", "Evap 3", "Evap 4", "Evap 1&2", "Evap 3 & 4", "Miscellaneous"].map((g) => (
            <option key={g} value={g}>
              {g}
            </option>
          ))}
        </select>
        <select
          aria-label="Alarm type"
          className="field"
          value={alarmType}
          onChange={(e) => setAlarmType(e.target.value)}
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
          onChange={(e) => setSeverity(e.target.value)}
        >
          <option value="">All severities</option>
          {[1, 2, 3, 4].map((s) => (
            <option key={s} value={s}>
              Severity {s}
            </option>
          ))}
        </select>
        <input
          aria-label="Tag filter"
          className="field"
          placeholder="Filter tag…"
          value={tag}
          onChange={(e) => setTag(e.target.value)}
        />
      </div>

      {chatRes.error ? (
        <div role="alert" className="panel p-4 text-xs flex items-center justify-between gap-2 border border-[var(--danger)]/40">
          <span className="text-[var(--danger)]">Chattering analysis unavailable: {chatRes.error}</span>
          <button
            type="button"
            className="px-2.5 py-1 rounded border border-[var(--border)]"
            onClick={() => setRetryTick((n) => n + 1)}
          >
            Retry
          </button>
        </div>
      ) : null}

      {/* Primary 60-Second Proxy Table */}
      <AnimatedCard>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div>
            <h2 className="text-sm font-semibold">
              Observed 60-Second Repetition Proxy (
              {chatRes.pending && !data
                ? "Loading…"
                : `${fmt(data?.case_proxy_count)} tags meeting ≥3 / 60s`}
              )
            </h2>
            <p className="text-[11px] text-[var(--text-secondary)]">
              Sorted by peak same-tag count inside a closed rolling 60-second window. Revision: {revisionId || "None"}.
            </p>
          </div>
          <Link href="/models" className="text-xs text-[var(--primary)] hover:underline">
            View ML evaluation →
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Tag</th>
                <th className="py-2 pr-3">Group</th>
                <th className="py-2 pr-3">Category</th>
                <th className="py-2 pr-3 text-right">Records</th>
                <th className="py-2 pr-3 text-right">Peak / 60s</th>
                <th className="py-2 pr-3 text-right">Avg Gap (s)</th>
                <th className="py-2 pr-3">60s Proxy</th>
                <th className="py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {rows.map((r) => (
                <tr key={`${r.tag_name}:${r.alarm_group}:${r.alarm_type}`}>
                  <td className="py-2 pr-3 font-medium">
                    <Link
                      href={`/historical?tag=${encodeURIComponent(r.tag_name)}`}
                      className="text-[var(--primary)] hover:underline"
                    >
                      {r.tag_name}
                    </Link>
                  </td>
                  <td className="py-2 pr-3 text-[var(--text-secondary)]">{r.alarm_group}</td>
                  <td className="py-2 pr-3 text-[var(--text-secondary)]">{r.alarm_type}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{fmt(r.raw_record_count)}</td>
                  <td className="py-2 pr-3 text-right tabular-nums font-semibold">
                    {fmt(r.peak_60_second_count)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums">
                    {r.avg_repeat_gap_seconds !== null && r.avg_repeat_gap_seconds !== undefined
                      ? r.avg_repeat_gap_seconds.toLocaleString()
                      : "—"}
                  </td>
                  <td className="py-2 pr-3">
                    {r.case_chattering_proxy ? (
                      <span className="px-2 py-0.5 rounded bg-[var(--warning)]/15 text-[var(--warning)] font-medium">
                        Yes (≥3/60s)
                      </span>
                    ) : (
                      <span className="text-[var(--text-secondary)]">No</span>
                    )}
                  </td>
                  <td className="py-2 text-right">
                    <AskAiLink
                      context={{
                        section: "chattering",
                        revisionId,
                        tagName: r.tag_name,
                        alarmGroup: r.alarm_group,
                        alarmType: r.alarm_type,
                        prompt: `How can I investigate the repeated observations for ${r.tag_name}?`,
                      }}
                      label="Ask AI"
                      className="text-[var(--primary)] hover:underline text-xs inline-flex items-center gap-1"
                    />
                  </td>
                </tr>
              ))}
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-4 text-[var(--text-secondary)]">
                    {chatRes.pending ? "Analyzing 60-second windows…" : "No observations match the selected filters."}
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </AnimatedCard>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Retrospective CHB Profile */}
        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-1">
            Retrospective CHB Proportion by Category (Training Data 20000)
          </h2>
          <p className="text-[11px] text-[var(--text-secondary)] mb-3">
            Separate analytical grain (no event timestamps; never joined row-by-row to visualization records).
          </p>
          {chbProfile?.by_alarm_type ? (
            <div className="space-y-2 text-xs">
              {Object.entries(chbProfile.by_alarm_type)
                .sort((a, b) => b[1].chb_rate - a[1].chb_rate)
                .map(([cat, stats]) => (
                  <div key={cat} className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-medium">{cat}</span>
                      <span className="tabular-nums text-[var(--text-secondary)]">
                        {(stats.chb_rate * 100).toFixed(1)}% ({fmt(stats.chb_positive)} / {fmt(stats.rows)})
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-[var(--surface)] overflow-hidden">
                      <div
                        className="h-full bg-[var(--primary)]"
                        style={{ width: `${Math.min(100, stats.chb_rate * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
            </div>
          ) : (
            <div className="space-y-2 text-xs">
              {[
                ["Pressure", 51.5, "1,658 / 3,220"],
                ["Flow", 34.2, "1,013 / 2,966"],
                ["Others", 21.4, "908 / 4,242"],
                ["Level", 11.3, "815 / 7,187"],
                ["Temperature", 7.2, "172 / 2,385"],
              ].map(([cat, pct, ratio]) => (
                <div key={String(cat)} className="space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{cat}</span>
                    <span className="tabular-nums text-[var(--text-secondary)]">
                      {pct}% ({ratio})
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-[var(--surface)] overflow-hidden">
                    <div
                      className="h-full bg-[var(--primary)]"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
          {data?.retrospective_chb.available && data.retrospective_chb.counts ? (
            <div className="mt-4 pt-3 border-t border-[var(--border)] text-[11px] text-[var(--text-secondary)]">
              Active revision CHB counts:{" "}
              {data.retrospective_chb.counts
                .map((c) => `${c.sheet} (CHB=${c.label}): ${fmt(c.count)}`)
                .join(" · ")}
            </div>
          ) : null}
        </AnimatedCard>

        {/* Supporting 30-Minute Recurrence + DT Note */}
        <AnimatedCard className="space-y-4">
          <div>
            <h2 className="text-sm font-semibold">
              Supporting Analysis: 30-Minute Recurrence (
              {chatRes.pending && !data
                ? "Loading…"
                : `${fmt(data?.recurring_30_minute_count)} identities`}
              )
            </h2>
            <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
              Secondary supporting metric only — <strong>not</strong> the primary case-study chattering definition.
            </p>
            <div className="mt-2 max-h-44 overflow-y-auto divide-y divide-[var(--border)] text-xs">
              {recurring30.slice(0, 12).map((r) => (
                <div
                  key={`30m:${r.tag_name}:${r.alarm_group}`}
                  className="py-1.5 flex items-center justify-between gap-2"
                >
                  <span className="truncate font-medium">
                    {r.tag_name}{" "}
                    <span className="text-[var(--text-secondary)] font-normal">
                      ({r.alarm_group})
                    </span>
                  </span>
                  <span className="tabular-nums text-[var(--text-secondary)] shrink-0">
                    Peak {fmt(r.peak_30_minute_count)} / 30m
                  </span>
                </div>
              ))}
              {recurring30.length === 0 ? (
                <p className="py-2 text-[var(--text-secondary)]">
                  No 30-minute recurring tags in current filter.
                </p>
              ) : null}
            </div>
          </div>

          <div className="border-t border-[var(--border)] pt-3 text-xs space-y-1.5">
            <div className="font-semibold">Experimental ML Recommendation</div>
            <p className="text-[var(--text-secondary)]">
              <strong>Decision Tree</strong> is kept as the interpretable experimental diagnostic
              recommendation (grouped validation thr=0.50: recall 63.0%, specificity 77.8%,
              balanced accuracy 70.4%). Because ATD is only known after clearing and no model
              reached ≥90% recall with ≥70% specificity, automated chattering predictions remain disabled.
            </p>
          </div>
        </AnimatedCard>
      </div>
    </div>
  );
}
