"use client";

import { Check, ShieldAlert, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, role, username, profile } from "@/services/api";

export default function RationalizationPage() {
  const [items, setItems] = useState<Array<Record<string, unknown>>>([]);
  const [tag, setTag] = useState(
    new URLSearchParams(location.search).get("tag") || "",
  );
  const [currPrio, setCurrPrio] = useState("HIGH");
  const [propPrio, setPropPrio] = useState("HIGH (10s On-Delay)");
  const [justification, setJustification] = useState("");
  const [impact, setImpact] = useState("");
  const [error, setError] = useState("");

  const load = () => api.getRationalization().then((r) => setItems(r.items));
  useEffect(() => {
    load();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await api.proposeRationalization({
        tag_name: tag,
        current_priority: currPrio,
        proposed_priority: propPrio,
        justification,
        impact_analysis: impact,
      });
      setJustification("");
      await load();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to submit proposal",
      );
    }
  };

  const handleReview = async (id: string, status: string) => {
    setError("");
    try {
      await api.reviewRationalization(
        id,
        status,
        `Reviewed via workspace (${status})`,
      );
      await load();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Independent review permission required.",
      );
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

      {error && (
        <div className="p-3 rounded-lg bg-[rgba(240,93,112,0.14)] border border-[rgba(240,93,112,0.35)] text-xs text-[#F05D70] flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0" /> {error}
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
              </label>
              <input
                aria-label="Alarm tag"
                value={tag}
                onChange={(e) => setTag(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                required
              />
            </div>
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Current Priority / Setting
              </label>
              <input
                value={currPrio}
                onChange={(e) => setCurrPrio(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                required
              />
            </div>
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Proposed Priority / Deadband
              </label>
              <input
                value={propPrio}
                onChange={(e) => setPropPrio(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                required
              />
            </div>
            <div>
              <label className="block text-[var(--text-secondary)] mb-1">
                Engineering Justification
              </label>
              <textarea
                value={justification}
                onChange={(e) => setJustification(e.target.value)}
                rows={3}
                className="w-full px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
                placeholder="Document root cause & safety review..."
                required
              />
            </div>
            <input
              className="field w-full"
              placeholder="Impact and supporting evidence"
              value={impact}
              onChange={(e) => setImpact(e.target.value)}
              required
            />
            <button
              disabled={role === "operator"}
              type="submit"
              className="w-full py-2.5 rounded-lg bg-[var(--primary)] text-[#07111B] font-semibold"
            >
              Submit for Review
            </button>
          </form>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-8">
          <h2 className="text-sm font-semibold mb-3">
            Change Requests &amp; Audit Trail ({items.length})
          </h2>
          <div className="space-y-3 text-xs">
            {items.map((item) => (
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
                  </div>
                  <span className="px-2 py-0.5 rounded bg-[rgba(255,181,71,0.14)] text-[#FFB547] font-semibold">
                    {String(item.status)}
                  </span>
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
                      (role === "engineer" && profile.engineer_review)) && (
                      <button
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
                        !(role === "engineer" && profile.engineer_review)) ||
                      item.engineer === username ||
                      item.status !== "PENDING_REVIEW"
                    }
                    className="flex gap-2"
                  >
                    <button
                      onClick={() =>
                        handleReview(String(item.request_id), "APPROVED")
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[rgba(34,201,138,0.15)] text-[#22C98A]"
                    >
                      <Check className="w-3 h-3" /> Approve
                    </button>
                    <button
                      onClick={() =>
                        handleReview(String(item.request_id), "REJECTED")
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[rgba(240,93,112,0.15)] text-[#F05D70]"
                    >
                      <X className="w-3 h-3" /> Reject
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </AnimatedCard>
      </div>
    </div>
  );
}
