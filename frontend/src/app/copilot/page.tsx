"use client";

import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Bot,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { useSession } from "@/components/layout/SessionGate";
import { api } from "@/services/api";
import type {
  AssistantContext,
  AssistantStatus,
  InvestigationRecord,
} from "@/types/plant";

const SUGGESTED_QUESTIONS = [
  "What is alarm chattering?",
  "What is the difference between an alarm flood and chattering?",
  "Which alarm tags generated the most repeated observations?",
  "Which evaporator group contributed the most alarms?",
  "What happened on 11 December 2020?",
  "Why does the case report 39 distinct alarms while the workbook records 38 unique tag names?",
  "Why is the percentage of monitored time in flood unavailable?",
  "Why was Decision Tree recommended instead of Random Forest?",
  "Did the project achieve 90% recall?",
  "Does Markov Chain outperform persistence?",
  "Why is ATD unsuitable for advance chattering prediction?",
  "What additional data is required for a live pilot?",
];

const SECTION_LINKS: Record<string, { href: string; label: string }> = {
  overview: { href: "/", label: "Open Overview" },
  historical: { href: "/historical", label: "Open Historical Alarm Analysis" },
  chattering: { href: "/chattering", label: "Open Chattering Analysis" },
  predictions: { href: "/predictions", label: "Open Next Alarm Prediction" },
  models: { href: "/models", label: "Open Model Evaluation" },
  "data-health": { href: "/data-health", label: "Open Data Management" },
};

function readInitialContext(): { context: AssistantContext; prompt: string } {
  if (typeof window === "undefined") return { context: {}, prompt: "" };
  const params = new URLSearchParams(window.location.search);
  const ctx: AssistantContext = {};
  for (const key of [
    "section",
    "revision_id",
    "plant_area",
    "alarm_group",
    "alarm_type",
    "tag_name",
    "date_start",
    "date_end",
  ] as const) {
    const val = params.get(key);
    if (val) ctx[key] = val;
  }
  const q = params.get("q") || "";
  return { context: ctx, prompt: q };
}

function statusStyle(status?: string) {
  switch (status) {
    case "ANSWERED":
      return "border-[var(--success)]/40 bg-[var(--success)]/10 text-[var(--success)]";
    case "SAFETY_RESTRICTED":
    case "OUT_OF_SCOPE":
      return "border-[var(--warning)]/40 bg-[var(--warning)]/10 text-[var(--warning)]";
    case "PROVIDER_UNAVAILABLE":
    case "INSUFFICIENT_EVIDENCE":
      return "border-[var(--border)] bg-[var(--surface)] text-[var(--text-secondary)]";
    default:
      return "border-[var(--primary)]/40 bg-[var(--primary-soft)] text-[var(--primary)]";
  }
}

export default function AssistantPage() {
  const { siteId } = useSession();
  const [question, setQuestion] = useState(() => readInitialContext().prompt);
  const [context, setContext] = useState<AssistantContext>(
    () => readInitialContext().context,
  );
  const [statusInfo, setStatusInfo] = useState<AssistantStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [active, setActive] = useState<InvestigationRecord | null>(null);
  const [history, setHistory] = useState<InvestigationRecord[]>([]);
  const [clearing, setClearing] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const refreshHistory = useCallback(() => {
    if (!siteId) return;
    api
      .getInvestigations(siteId, { suppressGlobalError: true })
      .then((r) => {
        setHistory(r.items);
        setActive((prev) => prev || r.items[0] || null);
      })
      .catch(() => {});
  }, [siteId]);

  useEffect(() => {
    setHistory([]);
    setActive(null);
    setError("");
    if (!siteId) return;
    api
      .assistantStatus(siteId, { suppressGlobalError: true })
      .then(setStatusInfo)
      .catch(() => setStatusInfo(null));
    refreshHistory();
    return () => {
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, [siteId, refreshHistory]);

  const submitQuestion = async (raw: string) => {
    const q = raw.trim();
    if (!q || loading) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError("");
    try {
      const cleanedCtx = Object.fromEntries(
        Object.entries(context).filter(([, v]) => Boolean(v)),
      ) as AssistantContext;
      const res = await api.askCopilot(
        q,
        Object.keys(cleanedCtx).length ? cleanedCtx : undefined,
        { signal: controller.signal, suppressGlobalError: true },
      );
      if (controller.signal.aborted) return;
      setActive(res);
      setHistory((prev) => [res, ...prev]);
      setQuestion("");
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(
          err instanceof Error
            ? err.message
            : "Assistant request failed. Try again or inspect the dashboards directly.",
        );
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setLoading(false);
      }
    }
  };

  const cancelRequest = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoading(false);
    setError("Request cancelled.");
  };

  const clearHistory = async () => {
    if (clearing || !history.length) return;
    if (!confirm("Clear your private AI Assistant history for this plant?")) {
      return;
    }
    setClearing(true);
    try {
      await api.clearInvestigations(siteId);
      setHistory([]);
      setActive(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not clear history.");
    } finally {
      setClearing(false);
    }
  };

  const contextEntries = Object.entries(context).filter(([, v]) => Boolean(v));
  const mode =
    active?.provider_mode ||
    active?.mode ||
    statusInfo?.provider_mode ||
    "LOCAL_EVIDENCE";
  const sectionTarget = active?.related_dashboard_section
    ? SECTION_LINKS[active.related_dashboard_section]
    : null;

  return (
    <div className="space-y-5">
      {/* Header & Provider Badge */}
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <Bot className="w-5 h-5 text-[var(--primary)]" /> Drishya AI Assistant
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Project-specific, read-only analytical assistant · Scoped to your account and active plant · Advisory only (no plant control or alarm suppression).
          </p>
        </div>
        <div
          className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-xs font-medium shrink-0 ${
            statusInfo?.provider_mode === "GEMINI"
              ? "border-[var(--primary)]/50 bg-[var(--primary-soft)] text-[var(--primary)]"
              : "border-[var(--border)] bg-[var(--surface)] text-[var(--text-secondary)]"
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" />
          {statusInfo?.provider_mode === "GEMINI"
            ? `Gemini (${statusInfo.model ?? "configured"})`
            : "Local Evidence Only"}
        </div>
      </div>

      {statusInfo && statusInfo.provider_mode !== "GEMINI" ? (
        <div className="panel px-3.5 py-2.5 text-xs text-[var(--text-secondary)] flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 text-[var(--warning)] shrink-0 mt-0.5" />
          <span>
            <strong className="text-[var(--text-primary)]">Local retrieval mode active:</strong>{" "}
            {statusInfo.reason} Analytical dashboards and verified local evidence work without Gemini.
          </span>
        </div>
      ) : null}

      {/* Context Chips */}
      {contextEntries.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="text-[var(--text-secondary)]">Active context:</span>
          {contextEntries.map(([k, v]) => (
            <button
              key={k}
              type="button"
              onClick={() =>
                setContext((prev) => {
                  const next = { ...prev };
                  delete next[k as keyof AssistantContext];
                  return next;
                })
              }
              aria-label={`Remove ${k} context`}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-[var(--border)] bg-[var(--surface)] hover:border-[var(--primary)]"
            >
              <span>
                {k.replaceAll("_", " ")}: <strong>{String(v)}</strong>
              </span>
              <X className="w-3 h-3" />
            </button>
          ))}
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 space-y-4">
          {/* Prompt Input */}
          <AnimatedCard>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void submitQuestion(question);
              }}
              className="flex flex-col sm:flex-row gap-2"
            >
              <input
                aria-label="Ask Drishya AI Assistant"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                maxLength={1000}
                placeholder="Ask about historical alarms, 60s chattering, floods, Markov transitions, models, or KPIs…"
                className="flex-1 px-4 py-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm focus:outline-none focus:border-[var(--primary)]"
              />
              {loading ? (
                <button
                  type="button"
                  onClick={cancelRequest}
                  className="px-4 py-2.5 rounded-lg border border-[var(--danger)]/50 text-[var(--danger)] font-medium text-xs inline-flex items-center justify-center gap-1.5"
                >
                  <X className="w-3.5 h-3.5" /> Cancel
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!question.trim()}
                  className="px-4 py-2.5 rounded-lg bg-[var(--primary)] text-[#07111B] font-semibold text-xs inline-flex items-center justify-center gap-1.5 disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" /> Send
                </button>
              )}
            </form>
            {error ? (
              <p role="alert" className="text-xs text-[var(--danger)] mt-2">
                {error}
              </p>
            ) : null}
          </AnimatedCard>

          {/* Structured Response */}
          {active ? (
            <AnimatedCard className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="text-sm font-semibold">{active.question}</div>
                <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-semibold">
                  <span className={`px-2 py-0.5 rounded-full border ${statusStyle(active.status)}`}>
                    {(active.status || "ANSWERED").replaceAll("_", " ")}
                  </span>
                  <span className="px-2 py-0.5 rounded-full border border-[var(--border)] bg-[var(--surface)] text-[var(--text-secondary)]">
                    {mode === "GEMINI"
                      ? "Gemini Answer"
                      : mode === "GUARDRAIL"
                        ? "Guardrail"
                        : "Local Evidence Only"}
                  </span>
                </div>
              </div>

              <div className="text-sm leading-relaxed text-[var(--text-primary)] whitespace-pre-line">
                {active.summary || active.answer}
              </div>

              {active.verified_findings && active.verified_findings.length > 0 ? (
                <section className="space-y-1.5">
                  <h2 className="text-xs font-semibold text-[var(--text-secondary)] uppercase tracking-wide">
                    Supporting Evidence
                  </h2>
                  <ul className="list-disc pl-5 text-xs space-y-1 text-[var(--text-primary)]">
                    {active.verified_findings.map((f, i) => (
                      <li key={i}>{f}</li>
                    ))}
                  </ul>
                </section>
              ) : null}

              {active.suggested_review_steps &&
              active.suggested_review_steps.length > 0 ? (
                <section className="space-y-1.5">
                  <h2 className="text-xs font-semibold text-[var(--text-secondary)] uppercase tracking-wide">
                    Suggested Human-Led Investigation Steps
                  </h2>
                  <ol className="list-decimal pl-5 text-xs space-y-1 text-[var(--text-primary)]">
                    {active.suggested_review_steps.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ol>
                </section>
              ) : null}

              {active.limitations && active.limitations.length > 0 ? (
                <section className="rounded-lg border border-[var(--warning)]/30 bg-[var(--warning)]/5 p-3 space-y-1">
                  <h2 className="text-[11px] font-semibold text-[var(--warning)] uppercase tracking-wide">
                    Limitations
                  </h2>
                  <ul className="list-disc pl-4 text-xs text-[var(--text-secondary)] space-y-0.5">
                    {active.limitations.map((l, i) => (
                      <li key={i}>{l}</li>
                    ))}
                  </ul>
                </section>
              ) : null}

              <section className="pt-3 border-t border-[var(--border)] space-y-2">
                <h2 className="text-xs font-semibold text-[var(--text-secondary)] flex items-center gap-1.5">
                  <BookOpen className="w-3.5 h-3.5 text-[var(--primary)]" /> Verified Sources ({active.citations.length})
                </h2>
                {active.citations.length === 0 ? (
                  <p className="text-xs text-[var(--text-secondary)]">
                    No citations returned for this response.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {active.citations.map((c, idx) => (
                      <div
                        key={`${c.source_id}:${idx}`}
                        className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
                      >
                        <div className="font-semibold text-[var(--primary)]">
                          [{c.source_type}] {c.title || c.source_id}
                        </div>
                        <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                          {c.excerpt}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border)] text-xs">
                <div className="flex gap-3">
                  <button
                    type="button"
                    onClick={() => navigator.clipboard?.writeText(JSON.stringify(active, null, 2))}
                    className="text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    Copy evidence
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void api.submitFeedback({
                        target_type: "COPILOT",
                        target_id: active.investigation_id,
                        feedback_category: "USEFUL_RECOMMENDATION",
                      })
                    }
                    className="text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    Helpful
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void api.submitFeedback({
                        target_type: "COPILOT",
                        target_id: active.investigation_id,
                        feedback_category: "MISSING_CONTEXT",
                      })
                    }
                    className="text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    Missing context
                  </button>
                </div>
                {sectionTarget ? (
                  <Link
                    href={sectionTarget.href}
                    className="inline-flex items-center gap-1 text-[var(--primary)] hover:underline font-medium"
                  >
                    {sectionTarget.label} <ArrowRight className="w-3.5 h-3.5" />
                  </Link>
                ) : null}
              </div>
            </AnimatedCard>
          ) : null}

          {/* Suggested Questions */}
          <AnimatedCard>
            <h2 className="text-xs font-semibold text-[var(--text-secondary)] mb-2.5">
              Suggested Project Questions
            </h2>
            <div className="flex flex-wrap gap-2">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  disabled={loading}
                  onClick={() => void submitQuestion(q)}
                  className="px-3 py-1.5 rounded-lg text-xs text-left bg-[var(--surface)] border border-[var(--border)] hover:border-[var(--primary)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors disabled:opacity-50"
                >
                  {q}
                </button>
              ))}
            </div>
          </AnimatedCard>
        </div>

        {/* Private History Sidebar */}
        <AnimatedCard className="lg:col-span-4 flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              My History ({history.length})
            </h2>
            <button
              type="button"
              disabled={!history.length || clearing}
              onClick={() => void clearHistory()}
              className="inline-flex items-center gap-1 text-xs text-[var(--text-secondary)] hover:text-[var(--danger)] disabled:opacity-40"
            >
              <Trash2 className="w-3.5 h-3.5" /> Clear
            </button>
          </div>
          <p className="text-[11px] text-[var(--text-secondary)]">
            Private to your account and current plant.
          </p>
          <div className="space-y-2 max-h-[540px] overflow-y-auto">
            {history.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)] py-3">
                No questions asked yet for this site.
              </p>
            ) : null}
            {history.map((item) => (
              <button
                key={item.investigation_id}
                type="button"
                onClick={() => setActive(item)}
                className={`w-full text-left p-2.5 rounded-lg border text-xs transition-colors ${
                  active?.investigation_id === item.investigation_id
                    ? "bg-[var(--primary-soft)] border-[var(--primary)]"
                    : "bg-[var(--surface)] border-[var(--border)] hover:bg-[var(--surface-elevated)]"
                }`}
              >
                <div className="font-medium line-clamp-2">{item.question}</div>
                <div className="text-[10px] text-[var(--text-secondary)] mt-1 flex items-center justify-between gap-2">
                  <span>{new Date(item.created_at).toLocaleString()}</span>
                  <span>
                    {(item.provider_mode || item.mode) === "GEMINI" ? "Gemini" : "Local"}
                  </span>
                </div>
              </button>
            ))}
          </div>
        </AnimatedCard>
      </div>
    </div>
  );
}
