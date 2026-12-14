"use client";
import { useState } from "react";
import { hours, post, role, request, site, username } from "@/services/api";
import { LoadError, Empty, useData, Facts } from "@/components/ui/Workspace";
type Report = {
  report_id: string;
  generated_by: string;
  created_at: string;
  summary: string;
  approved_by: string | null;
};
export default function Handover() {
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  async function prepare() {
    const originalSite = site;
    setBusy(true);
    setStatus("Preparing shift record.");
    try {
      const { job_id } = await post<{ job_id: string }>(
        "handovers/jobs?hours=" + hours,
      );
      for (let n = 0; n < 40; n++) {
        await new Promise((resolve) => setTimeout(resolve, 750));
        if (site !== originalSite) return;
        const job = await request<{ status: string }>(
          "/api/v1/handovers/jobs/" + job_id,
        );
        if (job.status === "FAILED") {
          setStatus("Report failed. Check application health before retrying.");
          return;
        }
        if (job.status === "COMPLETED") {
          refresh();
          setStatus("Handover saved.");
          return;
        }
      }
      setStatus("Still processing. Refresh to check for the saved record.");
    } catch {
      setStatus("Unable to check report status. Refresh before retrying.");
    } finally {
      setBusy(false);
    }
  }
  const { data, error, refresh } = useData<{ items: Report[] }>("handovers");
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Shift handover</h1>
      <section className="panel">
        <h2>Last {hours} hours</h2>
        <p>
          Capture the shift record for review by another engineer or
          administrator.
        </p>
        <button className="action" disabled={busy} onClick={prepare}>
          Prepare handover
        </button>
        <p role="status">{status}</p>
      </section>
      {error ? (
        <LoadError error={error} retry={refresh} />
      ) : !data?.items.length && (
        <Empty loaded={!!data} />
      )}
      {data?.items.map((r) => {
        const s = JSON.parse(r.summary);
        return (
          <section className="panel" key={r.report_id}>
            <small>
              {new Date(r.created_at).toLocaleString()} · Prepared by{" "}
              {r.generated_by}
            </small>
            <h2>
              {r.approved_by
                ? "Approved by " + r.approved_by
                : "Awaiting independent review"}
            </h2>
            <Facts items={s.kpis} />
            {[
              "review_actions",
              "major_alarm_events",
              "repeated_tags",
              "unresolved_alarms",
              "incidents_requiring_followup",
              "chattering",
              "flood_periods",
              "workload",
              "pending_approvals",
              "ai_investigation_summaries",
            ].map((k) => (
              <details key={k}>
                <summary>
                  {k === "chattering" ? "Operational recurrence (30 min)" : k.replaceAll("_", " ")} ({s[k]?.length || 0})
                </summary>
                {k === "chattering" && (
                  <p className="text-xs text-[var(--text-secondary)]">
                    Default: initial activation + 2 repeats of the same alarm in
                    a rolling 30-minute window. The PDF study rule uses 3
                    occurrences in 60 seconds.
                  </p>
                )}
                {s[k]?.map((item: Record<string, unknown>, i: number) => (
                  <Facts key={i} items={item} />
                ))}
              </details>
            ))}
            {!r.approved_by &&
              username !== r.generated_by &&
              role !== "operator" && (
                <button
                  className="action"
                  onClick={async () => {
                    if (confirm("Approve this handover?")) {
                      await post("handovers/" + r.report_id + "/approve");
                      refresh();
                    }
                  }}
                >
                  Approve handover
                </button>
              )}
          </section>
        );
      })}
    </div>
  );
}
