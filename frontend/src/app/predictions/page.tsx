"use client";

import { Cpu, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { LoadError, useData, Empty } from "@/components/ui/Workspace";
import { api, hours, environment } from "@/services/api";
import type { ChatteringPrediction, NextAlarmPrediction } from "@/types/plant";

function EquipmentWatch() {
  const { data, error, refresh } = useData<{
    items: {
      asset_id: string;
      recent: number;
      previous: number;
      incidents: number;
      tags: number;
      latest: string;
    }[];
  }>("predictions/equipment?hours=" + hours);
  return (
    <section className="panel space-y-3">
      <h2>Equipment to review</h2>
      <p>
        At least three activations in {hours} hours and either rising counts or
        multiple incidents across both periods. Check data coverage before
        interpreting a rise. These counts cannot establish equipment
        degradation.
      </p>
      {error ? (
        <LoadError error={error} retry={refresh} />
      ) : !data?.items.length && (
        <Empty loaded={!!data} />
      )}
      {data?.items.map((r) => (
        <div
          key={r.asset_id}
          className="flex gap-4 flex-wrap border-t border-[var(--border)] py-3 items-center"
        >
          <a href={"/alarms?asset=" + encodeURIComponent(r.asset_id)}>
            {r.asset_id}
          </a>
          <span>
            {r.previous} previous / {r.recent} current activations
          </span>
          <span>{r.tags} tags</span>
          <span>
            {r.incidents} incidents over {hours * 2}h
          </span>
          <small>Last activation {new Date(r.latest).toLocaleString()}</small>
        </div>
      ))}
    </section>
  );
}
export default function PredictiveIntelligencePage() {
  const [tagName, setTagName] = useState(
    new URLSearchParams(location.search).get("tag") || "",
  );
  const [assetId, setAssetId] = useState(
    new URLSearchParams(location.search).get("asset") || "",
  );
  const [chatteringRes, setChatteringRes] =
    useState<ChatteringPrediction | null>(null);

  const { data: registry, error: registryError, refresh: retryRegistry } = useData<{ selected_version: string | null }>(
    "models/registry",
  );
  const [alarmType, setAlarmType] = useState("Pressure_Alarm");
  const [seqRes, setSeqRes] = useState<NextAlarmPrediction | null>(null);
  const [fbMsg, setFbMsg] = useState("");

  const runChattering = async () => {
    const res = await api.predictChattering(tagName, assetId);
    setChatteringRes(res);
  };

  const runSequence = async () => {
    const res = await api.predictNextAlarm(alarmType, assetId);
    setSeqRes(res);
  };

  const sendFeedback = async (targetId: string, category: string) => {
    await api.submitFeedback({
      target_type: "PREDICTION",
      target_id: targetId,
      feedback_category: category,
    });
    setFbMsg(
      `Feedback recorded (${category}). Stored separately from event data.`,
    );
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <Cpu className="w-5 h-5 text-[var(--primary)]" /> Predictive
          Intelligence Engine
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Historical recurrence and experimental sequence analysis. No validated
          forecast is available.
        </p>
      </div>

      {fbMsg && (
        <div className="p-3 rounded-lg bg-[rgba(34,201,138,0.14)] border border-[rgba(34,201,138,0.3)] text-xs text-[#22C98A]">
          {fbMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Historical recurrence */}
        <AnimatedCard glow>
          <h2 className="text-sm font-semibold mb-1">Observed alarm cadence</h2>
          <p className="text-xs text-[var(--text-secondary)] mb-4">
            This check uses the operational 30-minute cadence threshold on
            prior events. It is not the PDF study rule of 3 occurrences in
            60 seconds and does not forecast future alarms.
          </p>
          <div className="grid grid-cols-2 gap-3 text-xs mb-4">
            <input
              value={tagName}
              onChange={(e) => setTagName(e.target.value)}
              placeholder="Tag Name"
              className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
            />
            <input
              value={assetId}
              onChange={(e) => setAssetId(e.target.value)}
              placeholder="Asset ID"
              className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
            />
          </div>
          <button
            onClick={runChattering}
            className="w-full py-2.5 rounded-lg bg-[var(--primary)] text-[#07111B] font-semibold text-xs"
          >
            Check observed chattering
          </button>

          {chatteringRes && (
            <div className="mt-4 pt-4 border-t border-[var(--border)] space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-sm">
                  {chatteringRes.prediction}
                </span>
                <span className="px-2.5 py-0.5 rounded bg-[rgba(24,215,203,0.14)] text-[var(--primary)] font-semibold">
                  30-min operational threshold · {chatteringRes.threshold} activations
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-[var(--text-secondary)]">
                <div>
                  Horizon:{" "}
                  <strong className="text-[var(--text-primary)]">
                    {chatteringRes.prediction_horizon}
                  </strong>
                </div>
                <div>
                  Model:{" "}
                  <strong className="text-[var(--text-primary)]">
                    {chatteringRes.model_version}
                  </strong>
                </div>
                <div>
                  30m activations ·{" "}
                  <strong className="text-[var(--text-primary)]">
                    {chatteringRes.historical_evidence.repeat_30m}
                  </strong>
                </div>
                <div>
                  Since Prev:{" "}
                  <strong className="text-[var(--text-primary)]">
                    {chatteringRes.historical_evidence.minutes_since_previous}{" "}
                    min
                  </strong>
                </div>
              </div>
              <div>
                <div className="text-[var(--text-secondary)] mb-1">
                  Historical evidence
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {chatteringRes.contributing_features.map((cf) => (
                    <span
                      key={cf.feature}
                      className="px-2 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)]"
                    >
                      {cf.feature.replace("repeat_", "activations_")} ·{" "}
                      {Number(cf.value.toFixed(2))}
                    </span>
                  ))}
                </div>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] italic">
                {chatteringRes.limitations}
              </p>
              <div className="flex gap-2 pt-1">
                <button
                  onClick={() =>
                    sendFeedback(chatteringRes.tag_name, "PREDICTION_CORRECT")
                  }
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[rgba(34,201,138,0.14)] text-[#22C98A]"
                >
                  <ThumbsUp className="w-3 h-3" /> Accurate
                </button>
                <button
                  onClick={() =>
                    sendFeedback(chatteringRes.tag_name, "FALSE_ALERT")
                  }
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[rgba(240,93,112,0.14)] text-[#F05D70]"
                >
                  <ThumbsDown className="w-3 h-3" /> False Alert
                </button>
              </div>
            </div>
          )}
        </AnimatedCard>

        {/* Next Alarm Markov */}
        <AnimatedCard>
          <h2 className="text-sm font-semibold mb-1">
            Next-alarm sequence {registry?.selected_version || "disabled"}
          </h2>
          <p className="text-xs text-[var(--text-secondary)] mb-4">
            Hierarchical per-asset + plant-level transition probabilities (no
            wrap-around leakage)
          </p>
          <div className="grid grid-cols-2 gap-3 text-xs mb-4">
            <select
              value={alarmType}
              onChange={(e) => setAlarmType(e.target.value)}
              className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
            >
              {[
                "Pressure_Alarm",
                "Flow_Deviation",
                "Motor_Overheat",
                "Temperature_High",
                "Network_Outage",
                "Power_Failure",
                "Safety_Interlock",
                "Valve_Open",
              ].map((category) => (
                <option key={category} value={category}>
                  {category.replaceAll("_", " ")}
                </option>
              ))}
            </select>
            <input
              value={assetId}
              onChange={(e) => setAssetId(e.target.value)}
              placeholder="Asset (optional)"
              className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
            />
          </div>
          <button
            disabled={
              environment !== "SIMULATION" || !registry?.selected_version
            }
            onClick={runSequence}
            className="w-full py-2.5 rounded-lg bg-[#36A9F5] text-[#07111B] font-semibold text-xs"
          >
            Predict Next-Alarm Distribution
          </button>

          {seqRes && (
            <div className="mt-4 pt-4 border-t border-[var(--border)] space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span>
                  Experimental ranking ·{" "}
                  <strong className="text-sm text-[var(--primary)]">
                    {seqRes.predicted_next_alarm_type}
                  </strong>
                </span>
                <span className="text-[var(--text-secondary)]">
                  Scope: {seqRes.scope_used}
                </span>
              </div>
              <div className="space-y-1.5">
                <div className="text-[var(--text-secondary)]">
                  Top-3 Next Category Probabilities:
                </div>
                {seqRes.top_k.map((item) => (
                  <div
                    key={item.alarm_type}
                    className="flex items-center gap-2"
                  >
                    <span className="w-24">{item.alarm_type}</span>
                    <div className="flex-1 h-2 rounded-full bg-[var(--surface)] overflow-hidden">
                      <div
                        className="h-full bg-[var(--primary)]"
                        style={{
                          width: `${Math.round(item.probability * 100)}%`,
                        }}
                      />
                    </div>
                    <span className="w-12 text-right tabular-nums">
                      {(item.probability * 100).toFixed(1)}%
                    </span>
                  </div>
                ))}
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] italic">
                {seqRes.limitations}
              </p>
            </div>
          )}
        </AnimatedCard>
      </div>
      {registryError && <LoadError error={registryError} retry={retryRegistry} />}
      <EquipmentWatch />
    </div>
  );
}
