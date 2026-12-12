"use client";
import { hours, post, role } from "@/services/api";
import { Empty, useData, Facts } from "@/components/ui/Workspace";
type Report = {
  report_id: string;
  generated_by: string;
  created_at: string;
  summary: string;
  approved_by: string | null;
};
export default function Handover() {
  const { data, refresh } = useData<{ items: Report[] }>("handovers");
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Shift handover</h1>
      <section className="panel">
        <h2>Last {hours} hours</h2>
        <p>
          Capture the shift record for review by another engineer or
          administrator.
        </p>
        <button
          className="action"
          onClick={async () => {
            await post("handovers?hours=" + hours);
            refresh();
          }}
        >
          Prepare handover
        </button>
      </section>
      {!data?.items.length && <Empty loaded={!!data} />}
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
                  {k.replaceAll("_", " ")} ({s[k]?.length || 0})
                </summary>
                {s[k]?.map((item: Record<string, unknown>, i: number) => (
                  <Facts key={i} items={item} />
                ))}
              </details>
            ))}
            {!r.approved_by && role !== "operator" && (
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
