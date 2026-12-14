"use client";

import { Download, FileText, Printer } from "lucide-react";
import { useEffect, useState } from "react";
import { Facts } from "@/components/ui/Workspace";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, site, hours } from "@/services/api";

export default function ShiftReportsPage() {
  const [shiftName, setShiftName] = useState("Day Shift (06:00-14:00)");
  const [report, setReport] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    api.getShiftReport(shiftName, hours).then(setReport);
  }, [shiftName]);

  const unresolved =
    (report?.unresolved_alarms as Array<Record<string, unknown>>) || [];
  const major =
    (report?.major_alarm_events as Array<Record<string, unknown>>) || [];
  const incidents =
    (report?.incidents_requiring_followup as Array<Record<string, unknown>>) ||
    [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <FileText className="w-5 h-5 text-[var(--primary)]" /> Intelligent
            Shift Handover Report
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Last {hours} hours · Shift name is a report label. Use Shift
            Handover to save and approve.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={shiftName}
            onChange={(e) => setShiftName(e.target.value)}
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
          >
            <option>Day Shift (06:00-14:00)</option>
            <option>Swing Shift (14:00-22:00)</option>
            <option>Night Shift (22:00-06:00)</option>
          </select>
          <a
            href={`/api/v1/reports/shift/export?site_id=${site}&shift_name=${encodeURIComponent(shiftName)}&hours=${hours}`}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[rgba(24,215,203,0.14)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] text-xs font-semibold"
          >
            <Download className="w-3.5 h-3.5" /> Export CSV
          </a>
          <button
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs font-semibold"
          >
            <Printer className="w-3.5 h-3.5" /> Print / PDF
          </button>
        </div>
      </div>

      {report ? (
        <section className="panel">
          <h2>Shift totals and follow-up</h2>
          <Facts items={report.kpis as Record<string, unknown>} />
          {["review_actions", "workload", "chattering", "flood_periods"].map(
            (k) => (
              <details open={k === "review_actions"} key={k}>
                <summary>
                  {k === "chattering" ? "Operational recurrence (30 min)" : k.replaceAll("_", " ")} (
                  {(report[k] as unknown[])?.length || 0})
                </summary>
                {k === "chattering" && (
                  <p className="text-xs text-[var(--text-secondary)]">
                    Default: initial activation + 2 repeats of the same alarm in
                    a rolling 30-minute window. The PDF study rule uses 3
                    occurrences in 60 seconds.
                  </p>
                )}
                {(report[k] as Record<string, unknown>[])?.map((r, i) => (
                  <Facts key={i} items={r} />
                ))}
              </details>
            ),
          )}
        </section>
      ) : (
        <p role="status">Loading shift records...</p>
      )}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">
            Unresolved Active Alarms ({unresolved.length})
          </h2>
          <div className="space-y-2 text-xs">
            {unresolved.map((u, i) => (
              <div
                key={i}
                className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] flex justify-between"
              >
                <span>
                  <strong className="text-[#F05D70]">
                    {String(u.tag_name)}
                  </strong>{" "}
                  ({String(u.asset_id || "—")})
                </span>
                <span className="text-[var(--text-secondary)]">
                  {String(u.priority)}
                </span>
              </div>
            ))}
          </div>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-3">
            Incidents Requiring Follow-Up ({incidents.length})
          </h2>
          <div className="space-y-2 text-xs">
            {incidents.map((inc, i) => (
              <div
                key={i}
                className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
              >
                <div className="flex justify-between font-semibold">
                  <span>{String(inc.title)}</span>
                  <span className="text-[#FFB547]">{String(inc.status)}</span>
                </div>
                <div className="text-[var(--text-secondary)] mt-1">
                  Asset: {String(inc.asset_id || "N/A")} · Assigned:{" "}
                  {String(inc.assigned_to || "Unassigned")}
                </div>
              </div>
            ))}
          </div>
        </AnimatedCard>
      </div>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3">
          Major High-Priority Alarm Events ({major.length})
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Tag</th>
                <th className="py-2 pr-3">Asset</th>
                <th className="py-2 pr-3">State</th>
                <th className="py-2 pr-3">Message</th>
                <th className="py-2">Occurred At</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {major.map((m, i) => (
                <tr key={i}>
                  <td className="py-2 pr-3 font-semibold text-[var(--primary)]">
                    {String(m.tag_name)}
                  </td>
                  <td className="py-2 pr-3">{String(m.asset_id || "—")}</td>
                  <td className="py-2 pr-3">{String(m.state)}</td>
                  <td className="py-2 pr-3 text-[var(--text-secondary)]">
                    {String(m.message || "")}
                  </td>
                  <td className="py-2 tabular-nums">
                    {new Date(String(m.occurred_at)).toLocaleString()}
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
