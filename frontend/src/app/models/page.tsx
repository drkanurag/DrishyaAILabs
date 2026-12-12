"use client";

import { ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api } from "@/services/api";

export default function ModelPerformancePage() {
  const [registry, setRegistry] = useState<{
    updated_at?: string;
    models?: Array<Record<string, unknown>>;
  }>({});
  const [drift, setDrift] = useState<Record<string, unknown>>({});

  useEffect(() => {
    Promise.all([api.getModelRegistry(), api.getModelDrift()]).then(
      ([r, d]) => {
        setRegistry(r);
        setDrift(d);
      },
    );
  }, []);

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

      <AnimatedCard glow>
        <h2 className="text-sm font-semibold mb-2">
          Live Drift &amp; Feedback Governance
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <div className="text-[var(--text-secondary)]">Drift Status</div>
            <div className="text-base font-bold text-[#22C98A] mt-1">
              {String(drift.drift_status || "Loading…")}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <div className="text-[var(--text-secondary)]">
              False Alert Feedback Ratio
            </div>
            <div className="text-base font-bold mt-1">
              {String(drift.false_alert_feedback_ratio ?? 0)}
            </div>
          </div>
          <div className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <div className="text-[var(--text-secondary)]">
              Total Events Stored
            </div>
            <div className="text-base font-bold mt-1">
              {String(drift.total_events_stored ?? 0)}
            </div>
          </div>
        </div>
        <p className="text-xs text-[var(--text-secondary)] mt-3">
          {String(drift.retraining_policy || "")}
        </p>
      </AnimatedCard>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {(registry.models || []).map((m) => (
          <AnimatedCard key={String(m.model_name)}>
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-sm font-bold text-[var(--primary)]">
                {String(m.model_name)}
              </h3>
              <span className="px-2 py-0.5 rounded bg-[rgba(54,169,245,0.14)] text-[#36A9F5] text-[11px] font-semibold">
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
                  {m.dataset_available ? "present" : "unavailable"}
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
