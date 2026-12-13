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

const SECTIONS = [
  {
    title: "The business problem",
    body: "A SAGD plant produced far more alarms than a shift team could review. In one shift the console received hundreds of messages, so operators could not tell which alarms needed action.",
  },
  {
    title: "Why floods matter",
    body: "A flood hides the few important alarms inside many routine ones. The case describes an alarm flood as more than ten alarms in ten minutes and recommends keeping flood time under one percent of total time.",
  },
  {
    title: "Chattering distracts operators",
    body: "A tag that repeats many times in a minute adds noise without new information. Operators learn to ignore it, and then miss a real change on the same tag.",
  },
  {
    title: "Why prioritisation matters",
    body: "Severity, repetition and flood context help a team act on the alarms that matter first. The historical workbook keeps the original severity values from 1 to 4.",
  },
  {
    title: "How machine learning helps",
    body: "A classifier can learn the labelled chattering pattern from the training sheet. A Markov matrix gives the probability of the next alarm type from the current alarm type. Both are advisory. Neither controls the plant.",
  },
  {
    title: "Limits of the data",
    body: "The workbook has no clear events, asset ids or console ids. It covers January 2018 to December 2020. Repetition here is a proxy, and the classifier stays experimental until it meets its release gate.",
  },
];

export default function CaseStudyPage() {
  const [data, setData] = useState<CaseStudy | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .caseStudy()
      .then(setData)
      .catch((err) => setError(err.message || "Case study is unavailable"));
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <BookOpen className="w-5 h-5 text-[#FFB547]" /> Case Study Overview
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Documented observation of 11 December 2020. These figures come from the
          case, not from a new import.
        </p>
      </div>

      {error ? (
        <div role="alert" className="panel p-4 text-sm text-[#F05D70]">
          {error}
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        {[
          ["First shift alarms", data?.first_shift_alarms ?? 0],
          ["First shift tags", data?.first_shift_unique_tags ?? 0],
          ["Alarms in the day", data?.day_alarms ?? 0],
          ["Tags in the day", data?.day_unique_tags ?? 0],
        ].map(([label, value]) => (
          <AnimatedCard key={String(label)}>
            <div className="text-xs text-[var(--text-secondary)]">{label}</div>
            <div className="text-2xl font-bold mt-2 tabular-nums">
              {Number(value).toLocaleString()}
            </div>
          </AnimatedCard>
        ))}
      </div>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-1">
          Exhibit 1: alarms by hour, first shift
        </h2>
        <p className="text-[11px] text-[var(--text-secondary)] mb-3">
          06:00 to 14:00. The spike starts at 11:00 and peaks at 190 alarms
          between 12:00 and 13:00.
        </p>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data?.exhibit_1 || []}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(150,190,210,0.08)" />
              <XAxis dataKey="hour" stroke="#91A5B8" fontSize={10} />
              <YAxis stroke="#91A5B8" fontSize={11} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0D1B28",
                  borderColor: "rgba(150,190,210,0.2)",
                  fontSize: 12,
                }}
              />
              <Bar dataKey="alarms" fill="#F05D70" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </AnimatedCard>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-2">Shifts</h2>
          <p className="text-xs text-[var(--text-secondary)] mb-3">
            Three eight-hour shifts, with approximately{" "}
            {data?.operators_per_shift || "three to four"} operators per shift.
          </p>
          <ul className="space-y-2 text-xs">
            {(data?.shifts || []).map((shift) => (
              <li
                key={shift.shift}
                className="flex items-center justify-between p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
              >
                <span className="font-medium">{shift.shift}</span>
                <span className="tabular-nums text-[var(--text-secondary)]">
                  {shift.hours}
                </span>
              </li>
            ))}
          </ul>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-2">
          <h2 className="text-sm font-semibold mb-3">What the numbers mean</h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs text-[var(--text-secondary)]">
            <p>
              368 alarms in the first shift means about 46 alarms per hour. Most
              of them arrived in three hours.
            </p>
            <p>
              15 unique tags in the first shift means a few tags repeated often.
              Repetition, not variety, drove the load.
            </p>
            <p>
              39 unique tags over the day shows the spike was concentrated, not a
              plant-wide failure.
            </p>
            <p>
              A reported 1 % flood limit is a design goal. The imported history
              sits near that line for the whole period.
            </p>
          </div>
        </AnimatedCard>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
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
        Source: {data?.source || "IIM Bangalore case material"} The workbook and
        case text are not republished here.
      </p>
    </div>
  );
}
