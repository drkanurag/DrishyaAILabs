"use client";

import { Check, ShieldAlert, SlidersHorizontal, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import { api, request } from "@/services/api";

export default function RationalizationPage() {
  const { siteId, role, user } = useSession();
  const username = user?.username ?? "";
  const engineerReview = Boolean(user?.engineer_review);
  const [refreshTick, setRefreshTick] = useState(0);
  const [tag, setTag] = useState("");
  const [assetId, setAssetId] = useState("");
  const [consoleId, setConsoleId] = useState("");
  const [alarmType, setAlarmType] = useState("");
  const [currPrio, setCurrPrio] = useState("HIGH");
  const [propPrio, setPropPrio] = useState("HIGH (10s On-Delay)");
  const [justification, setJustification] = useState("");
  const [impact, setImpact] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [reviewingId, setReviewingId] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const paramTag = params.get("tag");
    const paramAsset = params.get("asset");
    const paramConsole = params.get("console");
    const paramType = params.get("alarm_type");
    if (paramTag) setTag(paramTag);
    if (paramAsset) setAssetId(paramAsset);
    if (paramConsole) setConsoleId(paramConsole);
    if (paramType) setAlarmType(paramType);
  }, []);

  const loadList = useCallback(
    (signal: AbortSignal) =>
      request<{ items: Array<Record<string, unknown>> }>(
        `/api/v1/rationalization?site_id=${encodeURIComponent(siteId)}`,
        { signal, suppressGlobalError: true },
      ),
    [siteId],
  );
  const listRes = useScopedResource(
    JSON.stringify([siteId, "rationalization"]),
    Boolean(siteId),
    loadList,
    refreshTick,
  );
  const items = listRes.data?.items ?? [];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError("");
    try {
      await api.proposeRationalization({
        tag_name: tag.trim(),
        asset_id: assetId.trim() || undefined,
        console_id: consoleId.trim() || undefined,
        alarm_type: alarmType.trim() || undefined,
        current_priority: currPrio.trim(),
        proposed_priority: propPrio.trim(),
        justification: justification.trim(),
        impact_analysis: impact.trim(),
      });
      setJustification("");
      setImpact("");
      setRefreshTick((n) => n + 1);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to submit proposal",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleReview = async (id: string, status: string) => {
    if (reviewingId) return;
    setReviewingId(id);
    setError("");
    try {
      await api.reviewRationalization(
        id,
        status,
        `Reviewed via workspace (${status})`,
      );
      setRefreshTick((n) => n + 1);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Independent review permission required.",
      );
    } finally {
      setReviewingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <SlidersHorizontal className="w-5 h-5 text-[var(--primary)]" /> Alarm
          Rationalization Workspace
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Formal engineering change review · Governance rule: Approved changes
          are never applied automatically to the DCS/PLC.
        </p>
      </div>

      {(error || listRes.error) && (
        <div
          role="alert"
          className="p-3 rounded-lg bg-[rgba(240,93,112,0.14)] border border-[var(--danger)]/40 text-xs text-[var(--danger)] flex items-center justify-between gap-2"
        >
          <span className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 shrink-0" />{" "}
            {error || listRes.error}
          </span>
          {listRes.error ? (
            <button
              type="button"
              className="px-2 py-1 rounded border border-[var(--border)] text-[var(--text-primary)]"
              onClick={() => setRefreshTick((n) => n + 1)}
            >
              Retry
            </button>
          ) : null}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <AnimatedCard className="lg:col-span-4">
          <h2 className="text-sm font-semibold mb-3">
            Propose Rationalization Change
          </h2>
          <form onSubmit={handleSubmit} className="space-y-3 text-xs">
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Alarm Tag
                <input
                  aria-label="Alarm tag"
                  value={tag}
                  onChange={(e) => setTag(e.target.value)}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                  required
                />
              </label>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <label className="block text-[var(--text-secondary)]">
                Asset ID
                <input
                  aria-label="Asset ID"
                  value={assetId}
                  onChange={(e) => setAssetId(e.target.value)}
                  placeholder="Optional"
                  className="mt-1 w-full px-2.5 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                />
              </label>
              <label className="block text-[var(--text-secondary)]">
                Console
                <input
                  aria-label="Console ID"
                  value={consoleId}
                  onChange={(e) => setConsoleId(e.target.value)}
                  placeholder="Optional"
                  className="mt-1 w-full px-2.5 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                />
              </label>
              <label className="block text-[var(--text-secondary)]">
                Alarm type
                <input
                  aria-label="Alarm type"
                  value={alarmType}
                  onChange={(e) => setAlarmType(e.target.value)}
                  placeholder="Optional"
                  className="mt-1 w-full px-2.5 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                />
              </label>
            </div>
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Current Priority / Setting
                <input
                  value={currPrio}
                  onChange={(e) => setCurrPrio(e.target.value)}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                  required
                />
              </label>
            </div>
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Proposed Priority / Deadband
                <input
                  value={propPrio}
                  onChange={(e) => setPropPrio(e.target.value)}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                  required
                />
              </label>
            </div>
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Engineering Justification
                <textarea
                  value={justification}
                  onChange={(e) => setJustification(e.target.value)}
                  rows={3}
                  className="mt-1 w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                  placeholder="Document root cause & safety review..."
                  required
                />
              </label>
            </div>
            <label className="block text-[var(--text-secondary)]">
              Impact and supporting evidence
              <input
                className="field mt-1 w-full"
                placeholder="Impact and supporting evidence"
                value={impact}
                onChange={(e) => setImpact(e.target.value)}
                required
              />
            </label>
            <button
              disabled={role === "operator" || submitting}
              type="submit"
              className="w-full py-2.5 rounded-lg bg-[var(--primary)] text-[#051522] font-semibold disabled:opacity-50"
            >
              {submitting ? "Submitting…" : "Submit for Review"}
            </button>
          </form>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-8">
          <h2 className="text-sm font-semibold mb-3">
            Change Requests &amp; Audit Trail ({items.length})
          </h2>
          <div className="space-y-3 text-xs">
            {items.map((item) => {
              const idStatus = String(item.identity_status || "LEGACY_UNRESOLVED");
              const needsManualResolution =
                idStatus === "LEGACY_UNRESOLVED" ||
                idStatus === "AMBIGUOUS_TAG" ||
                idStatus === "UNREGISTERED_IDENTITY";
              return (
                <div
                  key={String(item.request_id)}
                  className="p-3.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] space-y-2"
                >
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div>
                      <span className="font-bold text-[var(--primary)]">
                        {String(item.tag_name)}
                      </span>
                      <span className="text-[var(--text-secondary)] ml-2">
                        {String(item.current_priority)} →{" "}
                        {String(item.proposed_priority)}
                      </span>
                      <span className="block text-[11px] text-[var(--text-secondary)] mt-0.5">
                        Asset: {String(item.asset_id || "—")} · Console:{" "}
                        {String(item.console_id || "—")} · Type:{" "}
                        {String(item.alarm_type || "—")}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded font-semibold ${
                          needsManualResolution
                            ? "bg-[rgba(255,181,71,0.14)] text-[var(--warning)]"
                            : "bg-[rgba(34,201,138,0.14)] text-[var(--success)]"
                        }`}
                      >
                        {idStatus.replaceAll("_", " ")}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-[rgba(255,181,71,0.14)] text-[var(--warning)] font-semibold">
                        {String(item.status)}
                      </span>
                    </div>
                  </div>
                  <p className="text-[var(--text-secondary)]">
                    {String(item.justification)}
                  </p>
                  <p>{String(item.impact_analysis || "")}</p>
                  <details>
                    <summary>Revision history</summary>
                    <pre className="whitespace-pre-wrap">
                      {JSON.stringify(item.revision_history, null, 2)}
                    </pre>
                  </details>
                  <div className="flex items-center justify-between pt-1">
                    <span className="text-[11px] text-[var(--text-secondary)]">
                      Engineer: {String(item.engineer)}
                    </span>
                    {item.status === "APPROVED" &&
                      item.engineer !== username &&
                      (role === "admin" ||
                        (role === "engineer" && engineerReview)) && (
                        <button
                          type="button"
                          disabled={reviewingId !== null}
                          className="action"
                          onClick={() => {
                            if (
                              confirm(
                                "Record a completed manual implementation? This does not change plant equipment.",
                              )
                            )
                              void handleReview(
                                String(item.request_id),
                                "IMPLEMENTED_MANUALLY",
                              );
                          }}
                        >
                          Record manual implementation
                        </button>
                      )}
                    <div
                      hidden={
                        (role !== "admin" &&
                          !(role === "engineer" && engineerReview)) ||
                        item.engineer === username ||
                        item.status !== "PENDING_REVIEW"
                      }
                      className="flex gap-2"
                    >
                      <button
                        type="button"
                        disabled={reviewingId !== null}
                        onClick={() =>
                          void handleReview(String(item.request_id), "APPROVED")
                        }
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[rgba(34,201,138,0.15)] text-[var(--success)] disabled:opacity-50"
                      >
                        <Check className="w-3 h-3" /> Approve
                      </button>
                      <button
                        type="button"
                        disabled={reviewingId !== null}
                        onClick={() =>
                          void handleReview(String(item.request_id), "REJECTED")
                        }
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[rgba(240,93,112,0.15)] text-[var(--danger)] disabled:opacity-50"
                      >
                        <X className="w-3 h-3" /> Reject
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
            {!listRes.pending && !listRes.error && items.length === 0 ? (
              <p className="text-[var(--text-secondary)]">
                No rationalization proposals recorded for this site.
              </p>
            ) : null}
          </div>
        </AnimatedCard>
      </div>
    </div>
  );
}
