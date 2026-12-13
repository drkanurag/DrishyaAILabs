"use client";

import { CheckCircle2, ClipboardCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ErrorState, LoadingState } from "@/components/ui/StateComponents";
import { useAuthSite } from "@/context/AuthSiteContext";
import { api, ApiError } from "@/services/api";

export default function ShiftHandoverPage() {
  const { activeSiteId, user } = useAuthSite();
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [history, setHistory] = useState<Array<Record<string, unknown>>>([]);
  const [note, setNote] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ message: string; status?: number } | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rep, hist] = await Promise.all([
        api.getShiftReport(activeSiteId, "Day Shift (06:00-14:00)", 8),
        api.getShiftHistory(activeSiteId),
      ]);
      setReport(rep);
      setHistory(hist.items);
    } catch (err) {
      setError({ message: err instanceof Error ? err.message : "Failed to load handover", status: err instanceof ApiError ? err.status : undefined });
    } finally {
      setLoading(false);
    }
  }, [activeSiteId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleApprove = async () => {
    setStatusMsg(null);
    try {
      const res = await api.approveShiftHandover(activeSiteId, "Day Shift (06:00-14:00)", 8, note);
      setStatusMsg(`Handover ${String(res.report_id)} approved by ${String(res.approved_by)}.`);
      setNote("");
      await loadData();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Approval failed");
    }
  };

  if (loading) return <LoadingState label="Generating shift handover summary..." />;
  if (error) return <ErrorState message={error.message} status={error.status} onRetry={loadData} />;

  const kpis = (report?.kpis || {}) as Record<string, number>;
  const actions = (report?.recommended_actions || []) as string[];
  const unresolved = (report?.critical_unresolved_alarms || []) as Array<Record<string, unknown>>;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <ClipboardCheck className="w-6 h-6 text-[var(--primary)]" />
            Intelligent Shift Handover
          </h1>
          <p className="text-sm text-[var(--text-secondary)]">
            Live plant handover generated from actual database records for {activeSiteId}.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="glass-card rounded-xl p-4">
          <div className="text-xs text-[var(--text-secondary)]">Active Alarms</div>
          <div className="text-2xl font-bold mt-1">{kpis.active_alarms ?? 0}</div>
        </div>
        <div className="glass-card rounded-xl p-4">
          <div className="text-xs text-[var(--text-secondary)]">Critical Alarms</div>
          <div className="text-2xl font-bold mt-1 text-rose-400">{kpis.critical_alarms ?? 0}</div>
        </div>
        <div className="glass-card rounded-xl p-4">
          <div className="text-xs text-[var(--text-secondary)]">Flood Windows</div>
          <div className="text-2xl font-bold mt-1 text-amber-400">{kpis.flood_windows ?? 0}</div>
        </div>
        <div className="glass-card rounded-xl p-4">
          <div className="text-xs text-[var(--text-secondary)]">Open Incidents</div>
          <div className="text-2xl font-bold mt-1 text-[var(--secondary)]">{kpis.open_incidents ?? 0}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="glass-card rounded-xl p-5 space-y-3">
          <h2 className="text-sm font-semibold">Recommended Next Actions</h2>
          <ul className="space-y-2 text-xs text-[var(--text-secondary)] list-disc pl-4">
            {actions.map((a, idx) => (
              <li key={idx}>{a}</li>
            ))}
          </ul>
          <h3 className="text-xs font-semibold pt-2">Critical Unresolved Alarms ({unresolved.length})</h3>
          {unresolved.length ? (
            unresolved.map((u, idx) => (
              <div key={idx} className="text-xs p-2 rounded bg-[#08131F] border border-[var(--border)]">
                {String(u.tag_name)} — {String(u.message || "")}
              </div>
            ))
          ) : (
            <div className="text-xs text-[var(--text-secondary)]">No unresolved critical alarms.</div>
          )}
        </div>

        <div className="glass-card rounded-xl p-5 space-y-4">
          <h2 className="text-sm font-semibold">Sign-Off & Approval</h2>
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Shift handover notes..."
            className="w-full h-24 rounded-lg bg-[#08131F] border border-[var(--border)] p-3 text-xs outline-none"
          />
          {statusMsg && <div className="text-xs text-[var(--primary)]">{statusMsg}</div>}
          <button
            onClick={handleApprove}
            disabled={user?.role === "operator"}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[var(--primary)] text-[#07111B] text-xs font-semibold disabled:opacity-40"
          >
            <CheckCircle2 className="w-4 h-4" />
            Approve Shift Handover
          </button>
          {user?.role === "operator" && (
            <p className="text-[11px] text-[var(--text-secondary)]">Engineer or Admin role required to sign off shift handover.</p>
          )}
        </div>
      </div>

      <div className="glass-card rounded-xl p-5 space-y-3">
        <h2 className="text-sm font-semibold">Approved Handover History ({history.length})</h2>
        {history.length ? (
          <div className="space-y-2">
            {history.map((h) => (
              <div key={String(h.report_id)} className="flex items-center justify-between text-xs p-3 rounded-lg bg-[#08131F] border border-[var(--border)]">
                <span>{String(h.shift_name)} — Approved by {String(h.approved_by || h.generated_by)}</span>
                <span className="text-emerald-300 font-semibold">{String(h.status)}</span>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-xs text-[var(--text-secondary)]">No signed handovers recorded yet.</div>
        )}
      </div>
    </div>
  );
}
