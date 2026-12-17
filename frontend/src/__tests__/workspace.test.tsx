import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Empty, useData } from "@/components/ui/Workspace";
import * as apiModule from "@/services/api";

function Harness({ path }: { path: string }) {
  const { data, loading, error, refresh } = useData<{ label: string }>(path);
  if (error) return <Empty error={error} onRetry={refresh} />;
  if (loading || !data) return <Empty loaded={false} />;
  return <div data-testid="value">{data.label}</div>;
}

describe("Workspace useData cancellation and error handling", () => {
  it("exposes explicit error state and retry button on failure", async () => {
    vi.spyOn(apiModule, "request").mockRejectedValueOnce(new Error("Upstream 503"));
    render(<Harness path="metrics/overview?site_id=sagd-demo-01" />);
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Upstream 503");
    });
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
  });

  it("aborts in-flight request when path changes and ignores stale responses", async () => {
    const signals: AbortSignal[] = [];
    let resolveFirst!: (val: { label: string }) => void;

    vi.spyOn(apiModule, "request")
      .mockImplementationOnce(
        (_path, init) =>
          new Promise((resolve) => {
            if (init?.signal) signals.push(init.signal);
            resolveFirst = resolve;
          })
      )
      .mockImplementationOnce(async (_path, init) => {
        if (init?.signal) signals.push(init.signal);
        return { label: "Site B" };
      });

    const { rerender } = render(<Harness path="metrics/overview?site_id=site-a" />);
    rerender(<Harness path="metrics/overview?site_id=site-b" />);

    expect(signals[0]?.aborted).toBe(true);
    await waitFor(() => {
      expect(screen.getByTestId("value").textContent).toContain("Site B");
    });

    // Late resolution from aborted site-a request must not overwrite Site B
    resolveFirst({ label: "Stale Site A" });
    await Promise.resolve();
    expect(screen.getByTestId("value").textContent).toContain("Site B");
  });
});
