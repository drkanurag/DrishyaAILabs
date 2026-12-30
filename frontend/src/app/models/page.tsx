"use client";

import { ShieldCheck } from "lucide-react";
import { useCallback, useState, type KeyboardEvent } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { AskAiLink } from "@/components/ui/AskAiLink";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import { api } from "@/services/api";

const TABS = [
  { id: "chattering", label: "Chattering Classification" },
  { id: "flood", label: "Flood Forecast Research" },
  { id: "next-alarm", label: "Next Alarm Category Prediction" },
] as const;

type TabId = (typeof TABS)[number]["id"];

function pct(value: number | undefined | null) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toFixed(1)}%`
    : "—";
}

export default function ModelEvaluationPage() {
  const { siteId } = useSession();
  const [tab, setTab] = useState<TabId>("chattering");
  const [retryTick, setRetryTick] = useState(0);

  const loadEval = useCallback(
    (signal: AbortSignal) =>
      api.historicalModelEvaluation(siteId, {
        signal,
        suppressGlobalError: true,
      }),
    [siteId],
  );
  const loadKpis = useCallback(
    (signal: AbortSignal) =>
      api.historicalKpis(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );

  const evalRes = useScopedResource(
    JSON.stringify(["model-eval", siteId]),
    Boolean(siteId),
    loadEval,
    retryTick,
  );
  const kpisRes = useScopedResource(
    JSON.stringify(["model-kpis", siteId]),
    Boolean(siteId),
    loadKpis,
    retryTick,
  );

  const data = evalRes.data;
  const kpis = kpisRes.data?.items ?? [];

  const onTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      setTab(TABS[(idx + 1) % TABS.length].id);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      setTab(TABS[(idx - 1 + TABS.length) % TABS.length].id);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-[var(--primary)]" /> Model Evaluation
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Verified offline evaluation artifacts · Deployment eligibility:{" "}
            <strong className="text-[var(--warning)]">BLOCKED (deployment_allowed = false)</strong>
            {data?.dataset_version ? ` · Dataset: ${data.dataset_version}` : ""}
          </p>
        </div>
        <AskAiLink
          context={{
            section: "models",
            prompt: "Why was Decision Tree recommended instead of Random Forest?",
          }}
        />
      </div>

      {/* Tabs */}
      <div
        role="tablist"
        aria-label="Model evaluation categories"
        className="flex flex-wrap gap-1 border-b border-[var(--border)] min-w-0 max-w-full"
      >
        {TABS.map((t, idx) => {
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              id={`tab-${t.id}`}
              type="button"
              role="tab"
              aria-selected={active}
              aria-controls={`panel-${t.id}`}
              onKeyDown={(e) => onTabKeyDown(e, idx)}
              onClick={() => setTab(t.id)}
              className={`px-4 py-2.5 text-xs font-medium border-b-2 transition-colors ${
                active
                  ? "border-[var(--primary)] text-[var(--primary)]"
                  : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>

      {evalRes.error ? (
        <div role="alert" className="panel p-4 text-xs flex items-center justify-between gap-2 border border-[var(--danger)]/40">
          <span className="text-[var(--danger)]">Evaluation artifacts unavailable: {evalRes.error}</span>
          <button
            type="button"
            className="px-2.5 py-1 rounded border border-[var(--border)]"
            onClick={() => setRetryTick((n) => n + 1)}
          >
            Retry
          </button>
        </div>
      ) : null}

      {/* Tab 1: Chattering Classification */}
      {tab === "chattering" ? (
        <div
          id="panel-chattering"
          role="tabpanel"
          aria-labelledby="tab-chattering"
          className="space-y-4 min-w-0 max-w-full"
        >
          <AnimatedCard className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h2 className="text-sm font-semibold">
                  Grouped-by-Tag Validation (SO) · Threshold 0.50
                </h2>
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Target: ≥90% recall AND ≥70% specificity. Status:{" "}
                  <strong className="text-[var(--warning)]">NO_ACCEPTABLE_THRESHOLD</strong>
                </p>
              </div>
              <span className="px-2.5 py-1 rounded border border-[var(--warning)]/40 text-[var(--warning)] text-[11px] font-medium">
                KPI 1 NOT ACHIEVED
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="py-2 pr-3">Model</th>
                    <th className="py-2 pr-3 text-right">Recall</th>
                    <th className="py-2 pr-3 text-right">Precision</th>
                    <th className="py-2 pr-3 text-right">Specificity</th>
                    <th className="py-2 pr-3 text-right">Balanced Acc.</th>
                    <th className="py-2 pr-3 text-right">F1</th>
                    <th className="py-2 pr-3 text-right">ROC-AUC</th>
                    <th className="py-2 text-right">PR-AUC</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {(data?.chattering_classification.models || []).map((m) => (
                    <tr
                      key={m.id}
                      className={
                        m.recommended_experimental ? "bg-[var(--primary-soft)]/35" : ""
                      }
                    >
                      <td className="py-2.5 pr-3 font-medium">
                        {m.name}
                        {m.recommended_experimental ? (
                          <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-[var(--primary-soft)] text-[var(--primary)]">
                            Exp. Rec.
                          </span>
                        ) : null}
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums">
                        {pct(m.validation.recall)}
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums">
                        {pct(m.validation.precision)}
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums">
                        {pct(m.validation.specificity)}
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums font-semibold">
                        {pct(m.validation.balanced_accuracy)}
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums">
                        {pct(m.validation.f1)}
                      </td>
                      <td className="py-2.5 pr-3 text-right tabular-nums">
                        {pct(m.validation.roc_auc)}
                      </td>
                      <td className="py-2.5 text-right tabular-nums">
                        {pct(m.validation.pr_auc)}
                      </td>
                    </tr>
                  ))}
                  {!data && evalRes.pending ? (
                    <tr>
                      <td colSpan={8} className="py-4 text-[var(--text-secondary)]">
                        Loading model metrics…
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          </AnimatedCard>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <AnimatedCard className="lg:col-span-5">
              <h2 className="text-sm font-semibold mb-1">
                Decision Tree Confusion Matrix (thr = 0.50)
              </h2>
              <p className="text-[11px] text-[var(--text-secondary)] mb-3">
                Grouped validation holdout (3,389 rows · 138 positive / 3,251 negative)
              </p>
              <div className="overflow-x-auto">
              <table className="w-full text-xs text-center border border-[var(--border)]">
                <thead>
                  <tr className="bg-[var(--surface)] border-b border-[var(--border)]">
                    <th className="p-2" />
                    <th className="p-2">Predicted Positive</th>
                    <th className="p-2">Predicted Negative</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  <tr>
                    <th className="p-2.5 text-left bg-[var(--surface)]">Actual CHB = 1</th>
                    <td className="p-2.5 tabular-nums font-semibold text-[var(--success)]">
                      TP = 87
                    </td>
                    <td className="p-2.5 tabular-nums font-semibold text-[var(--danger)]">
                      FN = 51
                    </td>
                  </tr>
                  <tr>
                    <th className="p-2.5 text-left bg-[var(--surface)]">Actual CHB = 0</th>
                    <td className="p-2.5 tabular-nums font-semibold text-[var(--warning)]">
                      FP = 723
                    </td>
                    <td className="p-2.5 tabular-nums font-semibold">
                      TN = 2,528
                    </td>
                  </tr>
                </tbody>
              </table>
              </div>
            </AnimatedCard>

            <AnimatedCard className="lg:col-span-7 text-xs space-y-2.5">
              <h2 className="text-sm font-semibold">
                Protocol Comparison &amp; Overlap Warnings
              </h2>
              <p className="text-[var(--text-secondary)]">
                {data?.chattering_classification.midterm_comparison.note ||
                  "Earlier midterm Decision Tree reported 87.1% recall under a different preparation protocol; stricter grouped-by-tag validation yields 63.0% recall and 77.8% specificity."}
              </p>
              <p className="text-[var(--warning)]">
                {data?.chattering_classification.midterm_comparison
                  .overlapping_test_sheet_warning ||
                  "Designated test sheet overlaps heavily with training (1,485 shared predictor rows; ~99% seen tags). Do NOT cite 95.5% test-sheet recall as independent validation."}
              </p>
              <ul className="list-disc pl-4 text-[var(--text-secondary)] space-y-1">
                <li>4,049 exact repeated training patterns and 3,526 conflicting labels removed during cleaning.</li>
                <li>ATD is known only after alarm clearing (leakage for advance prediction); ATD units remain unverified.</li>
                <li>No timestamp link exists between CHB-labelled sheets and Data for Visualization.</li>
              </ul>
            </AnimatedCard>
          </div>
        </div>
      ) : null}

      {/* Tab 2: Flood Forecast Research */}
      {tab === "flood" ? (
        <div
          id="panel-flood"
          role="tabpanel"
          aria-labelledby="tab-flood"
          className="space-y-4 min-w-0 max-w-full"
        >
          <AnimatedCard className="space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Flood Forecast Research (Experimental)</h2>
              <span className="px-2.5 py-0.5 rounded border border-[var(--warning)]/40 text-[var(--warning)] text-[10px] font-semibold">
                {data?.flood_forecast_research.status || "PRESENTATION_REPORTED_NOT_REPRODUCED"}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded border border-[var(--border)] p-3">
                <div className="text-[var(--text-secondary)]">Recorded XGBoost Test Recall</div>
                <div className="text-2xl font-bold tabular-nums mt-1">
                  {pct(data?.flood_forecast_research.recorded_xgboost_test_recall ?? 0.533)}
                </div>
              </div>
              <div className="rounded border border-[var(--border)] p-3">
                <div className="text-[var(--text-secondary)]">Detected Targets</div>
                <div className="text-base font-semibold mt-2">
                  {data?.flood_forecast_research.recorded_xgboost_detected ||
                    "153 of 287 recorded flood targets"}
                </div>
              </div>
              <div className="rounded border border-[var(--border)] p-3">
                <div className="text-[var(--text-secondary)]">Operational Status</div>
                <div className="text-base font-semibold text-[var(--warning)] mt-2">
                  DISABLED (Research Only)
                </div>
              </div>
            </div>
            <p className="text-[var(--text-secondary)]">
              Models explored in final presentation:{" "}
              {(
                data?.flood_forecast_research.models_evaluated ?? [
                  "Logistic Regression",
                  "Random Forest",
                  "XGBoost",
                ]
              ).join(", ")}
              .
            </p>
            <p className="text-[var(--text-secondary)]">
              {data?.flood_forecast_research.note ||
                "Benchmark script is not committed in this repository; these figures are preserved transparently as presentation-reported research results rather than newly reproduced benchmarks."}
            </p>
          </AnimatedCard>
        </div>
      ) : null}

      {/* Tab 3: Next Alarm Category Prediction */}
      {tab === "next-alarm" ? (
        <div
          id="panel-next-alarm"
          role="tabpanel"
          aria-labelledby="tab-next-alarm"
          className="space-y-4 min-w-0 max-w-full"
        >
          <AnimatedCard>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <h2 className="text-sm font-semibold">
                End-Term Presentation Model &amp; Baseline Comparison (5 Categories)
              </h2>
              <span className="px-2.5 py-0.5 rounded border border-[var(--warning)]/40 text-[var(--warning)] text-[10px] font-semibold">
                BELOW 75% TARGET · DISABLED
              </span>
            </div>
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
                  {(
                    data?.next_alarm_category.end_term_presentation_comparison ?? []
                  ).map((row) => (
                    <tr key={row.model}>
                      <td className="py-2 pr-3 font-medium">{row.model}</td>
                      <td className="py-2 pr-3 text-right tabular-nums font-semibold">
                        {pct(row.accuracy)}
                      </td>
                      <td className="py-2 text-[var(--text-secondary)]">{row.notes}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-[11px] text-[var(--text-secondary)] mt-3">
              {data?.next_alarm_category.earlier_chronological_note}
            </p>
          </AnimatedCard>
        </div>
      ) : null}

      {/* Always-visible 3-KPI Summary */}
      <AnimatedCard className="min-w-0 max-w-full">
        <h2 className="text-sm font-semibold mb-3">3 Primary Business KPIs</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">KPI</th>
                <th className="py-2 pr-3">Target</th>
                <th className="py-2 pr-3">Recorded</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {kpis.map((kpi) => (
                <tr key={kpi.id}>
                  <td className="py-2 pr-3 font-medium">{kpi.title}</td>
                  <td className="py-2 pr-3 tabular-nums">
                    {kpi.id === "alarm-flood-reduction"
                      ? "25% fewer / 1,000h"
                      : `≥ ${(kpi.target * 100).toFixed(0)}%`}
                  </td>
                  <td className="py-2 pr-3 tabular-nums">
                    {kpi.actual !== null
                      ? pct(kpi.actual)
                      : kpi.presentation_reported_accuracy
                        ? `${pct(kpi.presentation_reported_accuracy)} (pres.)`
                        : "Unavailable"}
                  </td>
                  <td className="py-2 pr-3 font-semibold text-[var(--warning)]">
                    {kpi.status.replaceAll("_", " ")}
                  </td>
                  <td className="py-2 text-[var(--text-secondary)]">{kpi.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </AnimatedCard>
    </div>
  );
}
