"use client";

import { BookOpen } from "lucide-react";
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
import { api, type CaseStudy } from "@/services/api";
import { CaseStory } from "./CaseStory";

const SECTIONS = [
  {
    title: "The business problem",
    body: "A high alarm load can hide actionable conditions inside repetitive notifications. Historical counts describe recorded messages, not operator response or plant safety.",
  },
  {
    title: "Flood analysis",
    body: "This case uses more than ten alarms in a ten-minute rolling window as an event-count proxy. Without confirmed monitoring coverage, the fraction of time in flood cannot be calculated.",
  },
  {
    title: "Chattering analysis",
    body: "Repeated timestamps for a tag are a repetition proxy. Without clear events, these observations cannot establish alarm state transitions or confirmed chattering.",
  },
  {
    title: "Machine-learning boundary",
    body: "Workbook labels and Markov matrices are retrospective evidence only. Models remain advisory and unavailable for operational predictions until leakage-safe independent validation meets release criteria.",
  },
];

function Metric({
  label,
  value,
}: {
  label: string;
  value: number | undefined;
}) {
  return (
    <AnimatedCard>
      <div className="text-xs text-[var(--text-secondary)]">{label}</div>
      <div className="text-2xl font-bold mt-2 tabular-nums">
        {value === undefined ? "Not calculated" : value.toLocaleString()}
      </div>
    </AnimatedCard>
  );
}

export default function CaseStudyPage() {
  const [data, setData] = useState<CaseStudy | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retryTick, setRetryTick] = useState(0);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api
      .caseStudy()
      .then((res) => {
        if (active && !controller.signal.aborted) setData(res);
      })
      .catch((err) => {
        if (active && !controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Case study is unavailable");
        }
      })
      .finally(() => {
        if (active && !controller.signal.aborted) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [retryTick]);

  const available = data?.available === true;

  return (
    <div className="space-y-6">
      <CaseStory />
      <div id="case-context">
        <h1 className="text-xl font-bold flex items-center gap-2">
          <BookOpen className="w-5 h-5 text-[var(--warning)]" /> SAGD Case Study
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          December 11, 2020 · calculated values are derived only from the active
          site revision.
        </p>
      </div>

      {loading && !data && !error ? (
        <div className="panel p-4 text-sm" role="status">
          Loading authorized dataset status…
        </div>
      ) : null}
      {error ? (
        <div role="alert" className="panel p-4 text-sm flex flex-wrap items-center justify-between gap-3">
          <span className="text-[var(--danger)]">{error}</span>
          <button
            type="button"
            onClick={() => setRetryTick((n) => n + 1)}
            className="px-3 py-1.5 rounded border border-[var(--border)] text-xs"
          >
            Retry
          </button>
        </div>
      ) : null}
      {!loading && !available && !error ? (
        <div className="panel p-4 text-sm" role="status">
          <p className="font-semibold">Workbook calculations are unavailable</p>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            {data?.reason || "No active historical dataset revision is available."} Import the
            authorized workbook in Data Health. No case-study counts are
            substituted or inferred.
          </p>
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4" id="case-evidence">
        <Metric label="First-shift records" value={data?.first_shift_records} />
        <Metric
          label="First-shift unique tag names"
          value={data?.first_shift_unique_tag_names}
        />
        <Metric label="Records in the day" value={data?.day_records} />
        <Metric
          label="Unique tag names in the day"
          value={data?.day_unique_tag_names}
        />
      </div>

      {available ? (
        <>
          <AnimatedCard>
            <h2 className="text-sm font-semibold mb-1">
              Observed records by hour · 06:00–14:00
            </h2>
            <p className="text-[11px] text-[var(--text-secondary)] mb-3">
              Only hours with source observations are plotted. Missing hours
              are not treated as measured zeroes.
            </p>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data?.hourly_06_to_14 || []}>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke="rgba(150,190,210,0.08)"
                  />
                  <XAxis dataKey="hour" stroke="#91A5B8" fontSize={10} />
                  <YAxis stroke="#91A5B8" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0D1B28",
                      borderColor: "rgba(150,190,210,0.2)",
                      fontSize: 12,
                    }}
                  />
                  <Bar dataKey="records" fill="#F05D70" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </AnimatedCard>

          <AnimatedCard>
            <h2 className="text-sm font-semibold mb-2">
              Narrative vs. workbook
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              The cited case narrative reports{" "}
              {data?.narrative_reported_unique_alarms ?? "an unspecified"} unique
              alarms for the day. The active workbook contains{" "}
              {data?.day_unique_tag_names?.toLocaleString()} distinct tag names
              in the same date range. These are differently worded source
              claims, not necessarily comparable counts.
            </p>
            <p className="text-[11px] text-[var(--text-secondary)] mt-1">
              {data?.narrative_source}
            </p>
            <p className="text-xs mt-2">
              Comparison: {data?.narrative_discrepancy?.status || "UNAVAILABLE"}
            </p>
            <p className="text-[11px] text-[var(--text-secondary)] mt-2">
              {data?.coverage_warning}
            </p>
          </AnimatedCard>
        </>
      ) : null}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {SECTIONS.map((section) => (
          <AnimatedCard key={section.title}>
            <h2 className="text-sm font-semibold mb-2">{section.title}</h2>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              {section.body}
            </p>
          </AnimatedCard>
        ))}
      </div>

      <p className="text-[11px] text-[var(--text-secondary)]">
        Source: {data?.source || "authorized workbook not yet imported"}. The
        workbook and case text are not republished here.
      </p>
    </div>
  );
}
