"use client";

import { BookOpen, Bot, Send, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, environment } from "@/services/api";
import type { InvestigationRecord } from "@/types/plant";

const QUICK_PROMPTS = [
  "Why has the alarm rate increased on Pump P-204?",
  "Which tags are generating the most repeated alarms?",
  "What approved operating procedure applies to PI-204A?",
  "Have we experienced a similar incident on Evaporator Train A?",
];

export default function CopilotPage() {
  const [question, setQuestion] = useState(() => {
    const asset = new URLSearchParams(location.search).get("asset");
    return asset ? "Investigate related alarms for " + asset : "";
  });
  const [loading, setLoading] = useState(false);
  const [active, setActive] = useState<InvestigationRecord | null>(null);
  const [history, setHistory] = useState<InvestigationRecord[]>([]);

  useEffect(() => {
    api.getInvestigations().then((r) => {
      setHistory(r.items);
      if (r.items.length > 0) setActive(r.items[0]);
    });
  }, []);

  const submitQuestion = async (q: string) => {
    if (!q.trim()) return;
    setLoading(true);
    try {
      const res = await api.askCopilot(q);
      setActive(res);
      setHistory((prev) => [res, ...prev]);
      setQuestion("");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <Bot className="w-5 h-5 text-[var(--primary)]" /> Drishya AI Copilot
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Retrieval-only by default · Inspect cited records before drawing
          conclusions
        </p>
      </div>

      {active && (
        <div className="flex gap-4 text-xs">
          <button
            onClick={() =>
              navigator.clipboard.writeText(JSON.stringify(active, null, 2))
            }
          >
            Copy evidence
          </button>
          {["USEFUL_RECOMMENDATION", "MISSING_CONTEXT"].map((v) => (
            <button
              key={v}
              onClick={() =>
                api.submitFeedback({
                  target_type: "COPILOT",
                  target_id: active.investigation_id,
                  feedback_category: v,
                })
              }
            >
              {v.replaceAll("_", " ")}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {(environment === "SIMULATION"
          ? QUICK_PROMPTS
          : [QUICK_PROMPTS[1]]
        ).map((p) => (
          <button
            key={p}
            onClick={() => submitQuestion(p)}
            className="px-3 py-1.5 rounded-full text-xs bg-[var(--surface)] border border-[var(--border)] hover:border-[var(--primary)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors"
          >
            {p}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 space-y-4">
          <AnimatedCard glow>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                submitQuestion(question);
              }}
              className="flex gap-2"
            >
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask an operational investigation question..."
                className="flex-1 px-4 py-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm focus:outline-none focus:border-[var(--primary)]"
              />
              <button
                type="submit"
                disabled={loading}
                className="px-4 py-2.5 rounded-lg bg-[var(--primary)] text-[#07111B] font-semibold text-xs inline-flex items-center gap-1.5"
              >
                <Send className="w-3.5 h-3.5" />{" "}
                {loading ? "Investigating..." : "Investigate"}
              </button>
            </form>
          </AnimatedCard>

          {active && (
            <AnimatedCard>
              <div className="flex items-center justify-between mb-3">
                <div className="text-sm font-semibold">{active.question}</div>
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] bg-[rgba(34,201,138,0.14)] text-[#22C98A]">
                  <ShieldCheck className="w-3.5 h-3.5" /> {active.confidence}
                </span>
              </div>
              <div className="text-sm leading-relaxed whitespace-pre-line text-[var(--text-primary)]">
                {active.answer}
              </div>

              <div className="mt-5 pt-4 border-t border-[var(--border)]">
                <h3 className="text-xs font-semibold text-[var(--text-secondary)] flex items-center gap-1.5 mb-2.5">
                  <BookOpen className="w-3.5 h-3.5 text-[var(--primary)]" />{" "}
                  Cited Source Records ({active.citations.length})
                </h3>
                <div className="space-y-2">
                  {active.citations.map((c, idx) => (
                    <div
                      key={idx}
                      className="p-2.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
                    >
                      <span className="font-semibold text-[var(--primary)] mr-2">
                        [{c.source_type}] {c.reference_id}
                      </span>
                      <span className="text-[var(--text-secondary)]">
                        {c.excerpt}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </AnimatedCard>
          )}
        </div>

        <AnimatedCard className="lg:col-span-4">
          <h2 className="text-sm font-semibold mb-3">
            Investigation History ({history.length})
          </h2>
          <div className="space-y-2 max-h-[480px] overflow-y-auto">
            {history.map((item) => (
              <button
                key={item.investigation_id}
                onClick={() => setActive(item)}
                className={`w-full text-left p-2.5 rounded-lg border text-xs transition-colors ${
                  active?.investigation_id === item.investigation_id
                    ? "bg-[rgba(24,215,203,0.1)] border-[var(--primary)]"
                    : "bg-[var(--surface)] border-[var(--border)] hover:bg-[var(--surface-elevated)]"
                }`}
              >
                <div className="font-medium line-clamp-2">{item.question}</div>
                <div className="text-[11px] text-[var(--text-secondary)] mt-1">
                  {new Date(item.created_at).toLocaleString()}
                </div>
              </button>
            ))}
          </div>
        </AnimatedCard>
      </div>
    </div>
  );
}
