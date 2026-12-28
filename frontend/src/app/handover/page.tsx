"use client";

import { useEffect, useRef, useState } from "react";
import { Empty, Facts, useData } from "@/components/ui/Workspace";
import { hours, post, request, role, site, username } from "@/services/api";

type Report = {
  report_id: string;
  generated_by: string;
  created_at: string;
  summary: string;
  approved_by: string | null;
};

function parseSummary(raw: string): Record<string, unknown> | null {
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

export default function Handover() {
  const [busy, setBusy] = useState(false);
  const [approvingId, setApprovingId] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [actionError, setActionError] = useState("");
  const pollRef = useRef<AbortController | null>(null);
  const { data, loading, error, refresh } = useData<{ items: Report[] }>(
    "handovers",
  );

  useEffect(() => {
    return () => {
      pollRef.current?.abort();
      pollRef.current = null;
    };
  }, [site]);

  async function prepare() {
    if (busy) return;
    const originalSite = site;
    pollRef.current?.abort();
    const controller = new AbortController();
    pollRef.current = controller;
    setBusy(true);
    setActionError("");
    setStatus("Preparing shift record.");
    try {
      const { job_id } = await post<{ job_id: string }>(
        "handovers/jobs?hours=" + hours,
      );
      for (let n = 0; n < 40; n++) {
        await new Promise<void>((resolve) => {
          const finish = () => {
            clearTimeout(timer);
            controller.signal.removeEventListener("abort", finish);
            resolve();
          };
          const timer = setTimeout(finish, 750);
          controller.signal.addEventListener("abort", finish, { once: true });
        });
        if (controller.signal.aborted || site !== originalSite) return;
        const job = await request<{ status: string }>(
          "/api/v1/handovers/jobs/" + encodeURIComponent(job_id),
          { signal: controller.signal, suppressGlobalError: true },
        );
        if (controller.signal.aborted || site !== originalSite) return;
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
    } catch (err) {
      if (controller.signal.aborted) return;
      setActionError(
        err instanceof Error
          ? `Unable to check report status: ${err.message}`
          : "Unable to check report status. Refresh before retrying.",
      );
    } finally {
      if (pollRef.current === controller) {
        pollRef.current = null;
        setBusy(false);
      }
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Shift handover</h1>
      <section className="panel space-y-2">
        <h2>Last {hours} hours</h2>
        <p>
          Capture the shift record for review by another engineer or
          administrator.
        </p>
        <button className="action" disabled={busy} onClick={prepare}>
          {busy ? "Preparing…" : "Prepare handover"}
        </button>
        {status && <p role="status">{status}</p>}
        {actionError && (
          <p role="alert" className="text-[var(--danger)] text-xs">
            {actionError}
          </p>
        )}
      </section>
      {error && (
        <div role="alert" className="panel flex items-center gap-3 text-xs">
          <span className="text-[var(--danger)]">{error}</span>
          <button
            type="button"
            onClick={refresh}
            className="px-2.5 py-1 rounded border border-[var(--border)]"
          >
            Retry
          </button>
        </div>
      )}
      {!error && !data?.items.length && <Empty loaded={!loading && Boolean(data)} />}
      {data?.items.map((r) => {
        const s = parseSummary(r.summary);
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
            {!s ? (
              <p role="alert" className="text-[var(--danger)] text-xs">
                Handover summary could not be parsed.
              </p>
            ) : (
              <>
                {s.kpis && typeof s.kpis === "object" ? (
                  <Facts items={s.kpis as Record<string, unknown>} />
                ) : null}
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
                ].map((k) => {
                  const list = Array.isArray(s[k])
                    ? (s[k] as Record<string, unknown>[])
                    : [];
                  return (
                    <details key={k}>
                      <summary>
                        {k.replaceAll("_", " ")} ({list.length})
                      </summary>
                      {list.map((item, i) => (
                        <Facts key={i} items={item} />
                      ))}
                    </details>
                  );
                })}
              </>
            )}
            {!r.approved_by &&
              username !== r.generated_by &&
              role !== "operator" && (
                <button
                  className="action"
                  disabled={approvingId === r.report_id}
                  onClick={async () => {
                    if (!confirm("Approve this handover?")) return;
                    setApprovingId(r.report_id);
                    setActionError("");
                    try {
                      await post("handovers/" + r.report_id + "/approve");
                      refresh();
                    } catch (err) {
                      setActionError(
                        err instanceof Error
                          ? err.message
                          : "Unable to approve handover.",
                      );
                    } finally {
                      setApprovingId(null);
                    }
                  }}
                >
                  {approvingId === r.report_id
                    ? "Approving…"
                    : "Approve handover"}
                </button>
              )}
          </section>
        );
      })}
    </div>
  );
}
