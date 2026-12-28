"use client";

import dynamic from "next/dynamic";
import { useEffect, useState, type ReactNode, Component } from "react";
import { useReducedMotion } from "motion/react";

const LottieVisual = dynamic(() => import("./LottieVisual"), {
  ssr: false,
  loading: () => <span aria-hidden="true">◌</span>,
});

class IndicatorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { error: boolean }
> {
  state = { error: false };
  static getDerivedStateFromError() {
    return { error: true };
  }
  render() {
    return this.state.error ? this.props.fallback : this.props.children;
  }
}

export function ImportJobIndicator({
  status,
  progress,
  jobId,
}: {
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED";
  progress?: number | null;
  jobId: string;
}) {
  const reduced = Boolean(useReducedMotion());
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const check = () => setVisible(!document.hidden);
    check();
    document.addEventListener("visibilitychange", check);
    return () => document.removeEventListener("visibilitychange", check);
  }, []);

  const running = status === "QUEUED" || status === "RUNNING";
  const done = status === "COMPLETED";
  const staticIcon = (
    <span aria-hidden="true">{done ? "✓" : status === "FAILED" ? "!" : "◌"}</span>
  );
  const hasProgress =
    typeof progress === "number" &&
    Number.isFinite(progress) &&
    progress >= 0 &&
    progress <= 100;
  const label =
    status === "QUEUED"
      ? "Import queued"
      : status === "RUNNING"
        ? "Import processing"
        : status === "COMPLETED"
          ? "Import completed"
          : "Import failed";
  return (
    <div className="flex gap-2 items-center">
      <span className="inline-flex w-8 h-8 shrink-0 items-center justify-center">
        {visible && !reduced && (running || done) ? (
          <IndicatorBoundary key={jobId + ":" + status} fallback={staticIcon}>
            <LottieVisual kind={done ? "completed" : "processing"} />
          </IndicatorBoundary>
        ) : (
          staticIcon
        )}
      </span>
      <span>
        <span role="status" aria-live="polite">{label}</span>
        {running && hasProgress && (
          <progress
            value={progress ?? 0}
            max={100}
            aria-label="Server-reported import progress"
          />
        )}
      </span>
    </div>
  );
}
