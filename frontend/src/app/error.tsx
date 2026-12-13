"use client";
export default function ErrorBoundary({ reset }: { reset: () => void }) {
  return (
    <section role="alert" className="panel">
      Unable to display this view.{" "}
      <button className="action" onClick={reset}>
        Retry
      </button>
    </section>
  );
}
