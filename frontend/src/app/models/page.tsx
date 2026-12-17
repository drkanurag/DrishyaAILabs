"use client";

import { ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, role, post } from "@/services/api";

import { LoadError, useData, Facts } from "@/components/ui/Workspace";
import {
  CartesianGrid,
  LineChart,
  Line,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";

function Research() {
  type Curve = { x: number; y: number }[];
  const { data, error, refresh } = useData<{
    evaluated: string;
    model: string;
    diagnostics?: {
      roc: Curve;
      pr: Curve;
      validation_permutation_importance: Record<string, number>;
    };
    audit: { rows: number; two_more_within_30m: number };
    validation: Record<string, unknown>;
    baseline: Record<string, unknown>;
    calibration: Record<string, unknown>;
    test: Record<string, unknown>;
    sequence: Record<string, unknown>;
  }>("models/evaluation");
  if (error) return <LoadError error={error} retry={refresh} />;
  if (!data) return <div role="status">Loading research results…</div>;
  return (
    <section className="panel">
      <h2>Synthetic label audit · {data.model}</h2>
      <p>
        {data.audit.two_more_within_30m} observed bursts in {data.audit.rows}{" "}
        records. The training label is based on a random prior count. These
        curves evaluate that proxy only. Deployment is blocked.
      </p>
      <Facts
        items={{
          validation: data.validation,
          majority_baseline: data.baseline,
          calibration: data.calibration,
          specificity: data.test.specificity,
          recall: data.test.recall,
          balanced_accuracy: data.test.balanced_accuracy,
          confusion_matrix: data.test.confusion_matrix,
        }}
      />
      {data.diagnostics && (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            {(["roc", "pr"] as const).map((k) => (
              <div key={k}>
                <h2>
                  {k === "roc"
                    ? "ROC · False positive rate vs recall"
                    : "Precision–recall · Recall vs precision"}
                </h2>
                <ResponsiveContainer width="100%" height={180}>
                  <LineChart data={data.diagnostics?.[k]}>
                    <CartesianGrid stroke="#213648" />
                    <XAxis dataKey="x" type="number" domain={[0, 1]} />
                    <YAxis domain={[0, 1]} />
                    <Tooltip contentStyle={{ background: "#102538" }} />
                    <Line
                      dataKey="y"
                      dot={false}
                      stroke="#18d7cb"
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ))}
          </div>
          <details>
            <summary>
              Validation feature importance · change in average precision
            </summary>
            <Facts items={data.diagnostics.validation_permutation_importance} />
          </details>
        </>
      )}
      <details>
        <summary>
          Experimental transition evaluation ·{" "}
          {new Date(data.evaluated).toLocaleDateString()}
        </summary>
        <Facts items={data.sequence} />
      </details>
    </section>
  );
}
type Registry = {
  updated_at?: string;
  simulation?: boolean;
  history?: Record<string, unknown>[];
  selected_version?: string | null;
  models?: Array<Record<string, unknown>>;
};

type ResourceState<T> = {
  data: T | null;
  loading: boolean;
  error: string | null;
};

/** Load one section on its own, so a failing endpoint cannot hide the other. */
function useResource<T>(load: () => Promise<T>, key: string) {
  const [state, setState] = useState<ResourceState<T>>({
    data: null,
    loading: true,
    error: null,
  });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setState({ data: null, loading: true, error: null });
    load()
      .then((data) => {
        if (live) setState({ data, loading: false, error: null });
      })
      .catch(() => {
        if (live) {
          setState({
            data: null,
            loading: false,
            error: "Unable to load this section.",
          });
        }
      });
    return () => {
      live = false;
    };
  }, [load, key, attempt]);

  return { ...state, retry: () => setAttempt((n) => n + 1) };
}

function SectionError({
  message,
  retry,
}: {
  message: string;
  retry: () => void;
}) {
  return (
    <section className="panel text-xs" role="alert">
      <p>{message}</p>
      <button className="action mt-2" onClick={retry}>
        Retry
      </button>
    </section>
  );
}

export default function ModelPerformancePage() {
  const loadRegistry = useCallback(() => api.getModelRegistry(), []);
  const loadDrift = useCallback(() => api.getModelDrift(), []);
  const registry = useResource<Registry>(loadRegistry, "model-registry");
  const drift = useResource<Record<string, unknown>>(loadDrift, "model-drift");
  const registryData = registry.data;
  const driftData = drift.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <ShieldCheck className="w-5 h-5 text-[var(--primary)]" /> Model
          Registry &amp; Drift Monitoring
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Historical evaluations · Experimental and retired models are excluded
          from operational forecasts.
        </p>
      </div>

      {role !== "operator" && <Research />}
      {registry.error && (
        <SectionError message={registry.error} retry={registry.retry} />
      )}
      {registry.loading && <p role="status">Loading model registry…</p>}
      {registryData?.simulation && role === "admin" && (
        <section className="panel">
          <h2>Sequence experiment</h2>
          <p>
            Selected version {registryData.selected_version || "disabled"}. To roll
            back, select an earlier verified version. This affects simulation
            estimates only.
          </p>
          <form
            className="flex flex-wrap gap-3"
            onSubmit={async (e) => {
              e.preventDefault();
              const fields = new FormData(e.currentTarget);
              if (!confirm("Change this site's simulation estimate?")) return;
              try {
                await post("models/sequence", {
                  version: fields.get("version") || null,
                  reason: fields.get("reason"),
                });
                location.reload();
              } catch {
                return;
              }
            }}
          >
            <select
              aria-label="Sequence version"
              name="version"
              className="field"
              defaultValue={registryData.selected_version || ""}
            >
              <option value="">Disable</option>
              {registryData.models
                ?.filter(
                  (m) =>
                    m.model_name === "next_alarm_markov_sequence" &&
                    m.artifact_verified &&
                    m.dataset_verified &&
                    m.deployment_status === "EXPERIMENTAL",
                )
                .map((m) => (
                  <option key={String(m.model_version)}>
                    {String(m.model_version)}
                  </option>
                ))}
            </select>
            <input
              required
              minLength={5}
              maxLength={300}
              className="field grow"
              name="reason"
              placeholder="Reason for comparison or rollback"
            />
            <button className="action">Save experiment</button>
          </form>
          <details>
            <summary>Selection history</summary>
            {registryData.history?.map((h) => (
              <Facts key={String(h.id)} items={h} />
            ))}
          </details>
        </section>
      )}
      <AnimatedCard glow>
        <h2 className="text-sm font-semibold mb-2">
          Feedback and data freshness
        </h2>
        {drift.error && (
          <div role="alert" className="text-xs space-y-2">
            <p>{drift.error}</p>
            <button className="action" onClick={drift.retry}>
              Retry monitoring
            </button>
          </div>
        )}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <div className="text-[var(--text-secondary)]">Feedback status</div>
            <div className="text-base font-bold text-[#22C98A] mt-1">
              {String(
                drift.loading
                  ? "Loading…"
                  : (driftData?.drift_status ?? "Unavailable"),
              )}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <div className="text-[var(--text-secondary)]">
              False Alert Feedback Ratio
            </div>
            <div className="text-base font-bold mt-1">
              {String(driftData?.false_alert_feedback_ratio ?? "Unavailable")}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <div className="text-[var(--text-secondary)]">
              Total Events Stored
            </div>
            <div className="text-base font-bold mt-1">
              {String(
                drift.loading
                  ? "Loading…"
                  : (driftData?.total_events_stored ?? "Unavailable"),
              )}
            </div>
          </div>
        </div>
        <p className="text-xs text-[var(--text-secondary)] mt-3">
          {String(driftData?.retraining_policy || "")}
        </p>
      </AnimatedCard>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {(registryData?.models || []).map((m) => (
          <AnimatedCard key={String(m.model_name) + m.model_version}>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <h3 className="text-sm font-bold text-[var(--primary)] min-w-0 break-words">
                {String(m.model_name)}
              </h3>
              <span className="px-2 py-0.5 rounded bg-[rgba(54,169,245,0.14)] text-[#36A9F5] text-[11px] font-semibold whitespace-nowrap">
                v{String(m.model_version)} · {String(m.deployment_status)}
              </span>
            </div>
            <div className="text-xs space-y-1.5 text-[var(--text-secondary)]">
              <div>
                Algorithm:{" "}
                <strong className="text-[var(--text-primary)]">
                  {String(m.algorithm)}
                </strong>
              </div>
              <div>
                Dataset:{" "}
                <strong className="text-[var(--text-primary)]">
                  {String(m.training_dataset)}
                </strong>
              </div>
              <div>
                Artifact:{" "}
                <code className="text-[11px]">
                  {String(m.artifact_path ?? "Restricted")}
                </code>
              </div>
              <div className="pt-2">
                <div className="mb-1">
                  Artifact {m.artifact_verified ? "verified" : "unverified"} ·
                  Training data{" "}
                  {m.dataset_verified
                    ? "verified"
                    : "unverified or unavailable"}
                </div>
                <pre className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] overflow-x-auto text-[11px]">
                  {JSON.stringify(
                    {
                      validation: m.validation_metrics,
                      test: m.test_metrics,
                      calibration: m.calibration,
                    },
                    null,
                    2,
                  )}
                </pre>
              </div>
              <p className="text-[11px] italic text-[#FFB547] pt-1">
                {String(m.limitations || "")}
              </p>
            </div>
          </AnimatedCard>
        ))}
      </div>
    </div>
  );
}
