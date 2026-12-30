"use client";

import { GitCompareArrows } from "lucide-react";
import { useCallback, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { AskAiLink } from "@/components/ui/AskAiLink";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import { api } from "@/services/api";

const CATEGORIES = ["Level", "Flow", "Pressure", "Temperature", "Others"] as const;

type MatrixSource = "chronological_live" | "chronological_evaporator" | "published";

function fmt(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString()
    : "Unavailable";
}

export default function NextAlarmPredictionPage() {
  const { siteId } = useSession();
  const [selectedCategory, setSelectedCategory] = useState<string>("Level");
  const [source, setSource] = useState<MatrixSource>("chronological_live");
  const [retryTick, setRetryTick] = useState(0);

  const loadStatus = useCallback(
    (signal: AbortSignal) =>
      api.datasetStatus(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );
  const statusRes = useScopedResource(
    JSON.stringify(["pred-status", siteId]),
    Boolean(siteId),
    loadStatus,
    retryTick,
  );
  const revisionId = statusRes.data?.historical.active_revision_id ?? null;

  const loadMarkov = useCallback(
    (signal: AbortSignal) =>
      api.historicalMarkov(siteId, { signal, suppressGlobalError: true }, revisionId),
    [siteId, revisionId],
  );
  const loadEval = useCallback(
    (signal: AbortSignal) =>
      api.historicalModelEvaluation(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );

  const markovRes = useScopedResource(
    JSON.stringify(["markov", siteId, revisionId]),
    Boolean(siteId && revisionId),
    loadMarkov,
    retryTick,
  );
  const evalRes = useScopedResource(
    JSON.stringify(["pred-eval", siteId]),
    Boolean(siteId),
    loadEval,
    retryTick,
  );

  const markov = markovRes.data;
  const types = CATEGORIES;

  const activeMatrix =
    source === "chronological_evaporator"
      ? markov?.chronological_evaporator
      : source === "chronological_live"
        ? markov?.chronological_live
        : null;

  const counts =
    source === "published"
      ? markov?.counts
      : activeMatrix?.counts;
  const probs =
    source === "published"
      ? markov?.probabilities
      : activeMatrix?.probabilities;
  const rowTotals =
    source === "published"
      ? markov?.row_transition_counts
      : activeMatrix?.row_transition_counts;

  const selectedRowTotal = rowTotals?.[selectedCategory] ?? 0;
  const selectedProbs = probs?.[selectedCategory] ?? {};
  const sortedNext = [...types].sort(
    (a, b) => (selectedProbs[b] ?? 0) - (selectedProbs[a] ?? 0),
  );
  const presentationComparison =
    evalRes.data?.next_alarm_category.end_term_presentation_comparison ?? [
      { model: "Markov Chain", accuracy: 0.664, notes: "Ties persistence" },
      { model: "Persistence Baseline", accuracy: 0.664, notes: "Repeat current category" },
      { model: "Random Forest", accuracy: 0.659, notes: "Experimental" },
      { model: "Multiclass Logistic Regression", accuracy: 0.653, notes: "Experimental" },
      { model: "Majority Baseline", accuracy: 0.324, notes: "Always predict Level" },
    ];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <GitCompareArrows className="w-5 h-5 text-[var(--primary)]" /> Next Alarm Category Prediction
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Studies transitions between 5 alarm categories only: Flow, Level, Pressure, Temperature, and Others. Does not predict specific tags, timestamps, or root causes.
          </p>
        </div>
        <AskAiLink
          context={{
            section: "predictions",
            revisionId,
            alarmType: selectedCategory,
            plantArea: source === "chronological_evaporator" ? "Evaporator" : null,
          }}
        />
      </div>

      {/* Experimental Banner */}
      <div
        role="status"
        className="panel p-3.5 text-xs border border-[var(--warning)]/40 bg-[var(--warning)]/8 flex flex-wrap items-center justify-between gap-2"
      >
        <div>
          <strong className="text-[var(--warning)]">
            KPI 3 NOT ACHIEVED · Experimental Probabilities Only
          </strong>{" "}
          — Target ≥75% accuracy beating persistence has not been achieved (Markov Chain 66.4% ties persistence baseline 66.4%). Authoritative operational prediction alerts are disabled.
        </div>
      </div>

      {markovRes.error ? (
        <div role="alert" className="panel p-4 text-xs flex items-center justify-between gap-2 border border-[var(--danger)]/40">
          <span className="text-[var(--danger)]">Transition matrix unavailable: {markovRes.error}</span>
          <button
            type="button"
            className="px-2.5 py-1 rounded border border-[var(--border)]"
            onClick={() => setRetryTick((n) => n + 1)}
          >
            Retry
          </button>
        </div>
      ) : null}

      {/* Matrix Source Selector */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Transition matrix source" className="inline-flex flex-wrap rounded-lg border border-[var(--border)] bg-[var(--surface)] p-0.5 text-xs">
          {[
            ["chronological_live", "Chronological (Full Plant)"],
            ["chronological_evaporator", "Chronological (Evaporators 1–4)"],
            ["published", "Published Sheet Order (Ref Only)"],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={source === key}
              onClick={() => setSource(key as MatrixSource)}
              className={`px-3 py-1.5 rounded-md font-medium transition-colors ${
                source === key
                  ? "bg-[var(--primary-soft)] text-[var(--primary)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        {activeMatrix ? (
          <div className="text-[11px] text-[var(--text-secondary)]">
            Eligible transitions:{" "}
            <strong className="text-[var(--text-primary)] tabular-nums">
              {fmt(activeMatrix.eligible_transitions)}
            </strong>{" "}
            · Excluded equal-timestamp ties:{" "}
            <span className="tabular-nums">{fmt(activeMatrix.excluded_equal_timestamps)}</span>{" "}
            · Excluded gaps &gt;{activeMatrix.max_gap_minutes}m:{" "}
            <span className="tabular-nums">{fmt(activeMatrix.excluded_large_gaps)}</span>
          </div>
        ) : source === "published" ? (
          <div className="text-[11px] text-[var(--warning)]">
            Workbook sheet order includes wrap-around; descriptive reference only, not independent test evidence.
          </div>
        ) : null}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Category Selector & Probability Bars */}
        <AnimatedCard className="lg:col-span-5 space-y-4">
          <div>
            <h2 className="text-sm font-semibold">Current Alarm Category</h2>
            <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
              P(next = j | current = i) = eligible i→j transitions / total from i
            </p>
            <div className="flex flex-wrap gap-2 mt-3" role="group" aria-label="Select current category">
              {types.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  aria-pressed={selectedCategory === cat}
                  onClick={() => setSelectedCategory(cat)}
                  className={`px-3 py-1.5 rounded-lg text-xs border font-medium transition-colors ${
                    selectedCategory === cat
                      ? "border-[var(--primary)] bg-[var(--primary-soft)] text-[var(--primary)]"
                      : "border-[var(--border)] bg-[var(--surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          <div className="border-t border-[var(--border)] pt-3 space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold">
                Historical distribution from {selectedCategory}
              </span>
              <span className="text-[var(--text-secondary)] tabular-nums">
                n = {fmt(selectedRowTotal)}
              </span>
            </div>

            {!markov?.available ? (
              <p className="text-xs text-[var(--text-secondary)]">
                {markovRes.pending
                  ? "Loading transition matrix…"
                  : markov?.reason || "Import the workbook to view transitions."}
              </p>
            ) : selectedRowTotal === 0 ? (
              <p className="text-xs text-[var(--text-secondary)]">
                Insufficient evidence — zero eligible outgoing transitions recorded for {selectedCategory}.
              </p>
            ) : (
              sortedNext.map((nextCat) => {
                const p = selectedProbs[nextCat] ?? 0;
                const c = counts?.[selectedCategory]?.[nextCat] ?? 0;
                return (
                  <div key={nextCat} className="space-y-1 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-medium">{nextCat}</span>
                      <span className="tabular-nums text-[var(--text-secondary)]">
                        {(p * 100).toFixed(1)}% ({fmt(c)})
                      </span>
                    </div>
                    <div className="h-2.5 rounded-full bg-[var(--surface)] overflow-hidden">
                      <div
                        className="h-full bg-[var(--primary)]"
                        style={{ width: `${Math.min(100, p * 100)}%` }}
                      />
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </AnimatedCard>

        {/* 5x5 Heatmap */}
        <AnimatedCard className="lg:col-span-7">
          <h2 className="text-sm font-semibold mb-1">
            5×5 Transition Probability Matrix
          </h2>
          <p className="text-[11px] text-[var(--text-secondary)] mb-3">
            Rows = current category; columns = next category. Cells show probability (%) and sample count.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-center border-collapse">
              <thead>
                <tr className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <th className="py-2 pr-2 text-left">Current \ Next</th>
                  {types.map((col) => (
                    <th key={col} className="py-2 px-1.5 font-medium">
                      {col}
                    </th>
                  ))}
                  <th className="py-2 pl-2 text-right font-medium">n</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {types.map((row) => {
                  const n = rowTotals?.[row] ?? 0;
                  return (
                    <tr key={row}>
                      <th className="py-2.5 pr-2 text-left font-medium">{row}</th>
                      {types.map((col) => {
                        const p = probs?.[row]?.[col] ?? 0;
                        const c = counts?.[row]?.[col] ?? 0;
                        return (
                          <td
                            key={col}
                            className="py-2 px-1.5 tabular-nums rounded"
                            style={{
                              backgroundColor:
                                n > 0 && p > 0
                                  ? `rgba(24, 215, 203, ${Math.max(0.06, Math.min(0.45, p * 0.6))})`
                                  : "transparent",
                            }}
                          >
                            {n === 0 ? (
                              <span className="text-[var(--text-secondary)]">—</span>
                            ) : (
                              <div>
                                <div className="font-semibold">{(p * 100).toFixed(1)}%</div>
                                <div className="text-[10px] text-[var(--text-secondary)]">
                                  {fmt(c)}
                                </div>
                              </div>
                            )}
                          </td>
                        );
                      })}
                      <td className="py-2 pl-2 text-right tabular-nums text-[var(--text-secondary)]">
                        {n === 0 ? "No evidence" : fmt(n)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </AnimatedCard>
      </div>

      {/* Model & Baseline Comparison */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <AnimatedCard className="lg:col-span-7">
          <h2 className="text-sm font-semibold mb-1">
            Model &amp; Baseline Comparison (End-Term Presentation Protocol)
          </h2>
          <p className="text-[11px] text-[var(--text-secondary)] mb-3">
            Separate from the earlier ~66.3% / 32.6% protocol and in-sample workbook counts. Target: ≥75.0%.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="py-2 pr-3">Model / Baseline</th>
                  <th className="py-2 pr-3 text-right">Accuracy</th>
                  <th className="py-2">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {presentationComparison.map((row) => (
                  <tr key={row.model}>
                    <td className="py-2 pr-3 font-medium">{row.model}</td>
                    <td className="py-2 pr-3 text-right tabular-nums font-semibold">
                      {(row.accuracy * 100).toFixed(1)}%
                    </td>
                    <td className="py-2 text-[var(--text-secondary)]">{row.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </AnimatedCard>

        <AnimatedCard className="lg:col-span-5 text-xs space-y-2">
          <h2 className="text-sm font-semibold">Prediction Limitations</h2>
          <ul className="space-y-1.5 text-[var(--text-secondary)] list-disc pl-4">
            <li>High diagonal probabilities reflect consecutive same-category bursts (persistence).</li>
            <li>Markov Chain does not outperform simply repeating the current category.</li>
            <li>Ambiguous equal-timestamp ties and gaps &gt;120 min are excluded in chronological views.</li>
            <li>Source timezone is unverified; historical probabilities do not authorize operational alerts.</li>
          </ul>
          {markov?.chronological_evaluation?.top1_accuracy !== undefined &&
          markov?.chronological_evaluation?.top1_accuracy !== null ? (
            <div className="pt-2 border-t border-[var(--border)] text-[11px]">
              Active revision holdout accuracy:{" "}
              <strong className="tabular-nums">
                {(markov.chronological_evaluation.top1_accuracy * 100).toFixed(1)}%
              </strong>{" "}
              ({fmt(markov.chronological_evaluation.scored_holdout_transitions)} holdout transitions)
            </div>
          ) : null}
        </AnimatedCard>
      </div>
    </div>
  );
}
