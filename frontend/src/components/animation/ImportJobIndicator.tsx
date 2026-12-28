"use client";

import dynamic from "next/dynamic";
import { Component, useEffect, useRef, useState, type ReactNode } from "react";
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

export type ImportJobVisualStatus =
  | "PENDING"
  | "QUEUED"
  | "RUNNING"
  | "COMPLETED"
  | "FAILED";

export function ImportJobIndicator({
  status,
  progress,
  jobId,
  animate = false,
}: {
  status: ImportJobVisualStatus;
  progress?: number | null;
  jobId: string;
  /** Enable Lottie only for the single active/just-completed job on the page. */
  animate?: boolean;
}) {
  const reduced = Boolean(useReducedMotion());
  const [visible, setVisible] = useState(false);
  const completedLatchedRef = useRef<string | null>(null);

  useEffect(() => {
    const check = () => setVisible(!document.hidden);
    check();
    document.addEventListener("visibilitychange", check);
    return () => document.removeEventListener("visibilitychange", check);
  }, []);

  const running = status === "PENDING" || status === "QUEUED" || status === "RUNNING";
  const done = status === "COMPLETED";
  const shouldPlayDone =
    done && animate && completedLatchedRef.current !== jobId;
  useEffect(() => {
    if (shouldPlayDone) {
      completedLatchedRef.current = jobId;
    }
  }, [shouldPlayDone, jobId]);

  const staticIcon = (
    <span aria-hidden="true">
      {done ? "✓" : status === "FAILED" ? "!" : "◌"}
    </span>
  );
  const hasProgress =
    typeof progress === "number" &&
    Number.isFinite(progress) &&
    progress >= 0 &&
    progress <= 100;
  const label =
    status === "PENDING" || status === "QUEUED"
      ? "Import queued"
      : status === "RUNNING"
        ? "Import processing"
        : status === "COMPLETED"
          ? "Import completed"
          : "Import failed";
  const useLottie =
    animate && visible && !reduced && (running || shouldPlayDone);

  return (
    <div className="flex gap-2 items-center">
      <span className="inline-flex w-8 h-8 shrink-0 items-center justify-center">
        {useLottie ? (
          <IndicatorBoundary key={jobId + ":" + status} fallback={staticIcon}>
            <LottieVisual
              key={jobId + ":" + (done ? "completed" : "processing")}
              kind={done ? "completed" : "processing"}
            />
          </IndicatorBoundary>
        ) : (
          staticIcon
        )}
      </span>
      <span className="flex items-center gap-2">
        <span role="status" aria-live="polite">
          {label}
        </span>
        {running && hasProgress && (
          <progress
            value={progress}
            max={100}
            aria-label="Server-reported import progress"
          />
        )}
      </span>
    </div>
  );
}
