"use client";

import { AlertTriangle, CheckCircle2, Database, Inbox, RefreshCw, ShieldAlert } from "lucide-react";
import Link from "next/link";
import type { EvidenceItem } from "@/types/plant";

export function LoadingState({ label = "Loading plant telemetry..." }: { label?: string }) {
  return (
    <div className="glass-card rounded-xl p-6 space-y-3 animate-pulse">
      <div className="h-4 w-48 rounded bg-white/10" />
      <div className="h-24 w-full rounded bg-white/5" />
      <div className="text-xs text-[var(--text-secondary)]">{label}</div>
    </div>
  );
}

export function ErrorState({
  title = "Unable to load data",
  message,
  status,
  onRetry,
}: {
  title?: string;
  message: string;
  status?: number;
  onRetry?: () => void;
}) {
  const isUnauth = status === 401;
  return (
    <div className="glass-card rounded-xl p-6 border border-rose-500/30 bg-rose-950/20 space-y-3">
      <div className="flex items-center gap-2 text-rose-300 font-semibold">
        {isUnauth ? <ShieldAlert className="w-5 h-5" /> : <AlertTriangle className="w-5 h-5" />}
        <span>{isUnauth ? "Authentication Required" : title}</span>
      </div>
      <p className="text-sm text-[var(--text-secondary)]">{message}</p>
      <div className="flex items-center gap-3">
        {isUnauth ? (
          <Link
            href="/login"
            className="px-4 py-2 rounded-lg bg-[var(--primary)] text-[#07111B] text-xs font-semibold hover:opacity-90"
          >
            Sign In to Drishya
          </Link>
        ) : null}
        {onRetry ? (
          <button
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border)] text-xs hover:bg-[var(--surface-elevated)]"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Retry
          </button>
        ) : null}
      </div>
    </div>
  );
}

export function EmptyState({
  title = "No records available",
  description = "No matching events or records were found for the selected site and window.",
}: {
  title?: string;
  description?: string;
}) {
  return (
    <div className="glass-card rounded-xl p-8 text-center space-y-2">
      <Inbox className="w-8 h-8 mx-auto text-[var(--text-secondary)] opacity-70" />
      <div className="text-sm font-semibold">{title}</div>
      <p className="text-xs text-[var(--text-secondary)] max-w-md mx-auto">{description}</p>
    </div>
  );
}

export function EnvironmentBadge({ environment }: { environment: string }) {
  const env = (environment || "SIMULATION").toUpperCase();
  const isProd = env === "PRODUCTION";
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold tracking-wide border ${
        isProd
          ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
          : "bg-amber-500/15 text-amber-300 border-amber-500/30"
      }`}
    >
      <Database className="w-3 h-3" />
      {env}
    </span>
  );
}

export function ConnectionStatus({ connected }: { connected: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border ${
        connected
          ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
          : "bg-slate-500/10 text-slate-300 border-slate-500/30"
      }`}
    >
      <CheckCircle2 className="w-3 h-3" />
      {connected ? "SSE Connected" : "Polling / Standby"}
    </span>
  );
}

export function EvidencePanel({ citations }: { citations: EvidenceItem[] }) {
  if (!citations.length) {
    return (
      <div className="text-xs text-[var(--text-secondary)] italic">
        No verified citations retrieved for this query.
      </div>
    );
  }
  return (
    <div className="space-y-2">
      {citations.map((c) => (
        <div key={c.source_id} className="p-3 rounded-lg bg-[#08131F] border border-[var(--border)] space-y-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[var(--primary)]/15 text-[var(--primary)]">
              {c.source_type}
            </span>
            <span className="text-[11px] text-[var(--text-secondary)]">
              Relevance {(c.relevance_score * 100).toFixed(0)}%
            </span>
          </div>
          <div className="text-xs font-medium">{c.title}</div>
          <div className="text-xs text-[var(--text-secondary)]">{c.excerpt}</div>
        </div>
      ))}
    </div>
  );
}
