import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useScopedResource } from "@/lib/useScopedResource";

function Probe({
  scopeKey,
  loader,
  tick,
}: {
  scopeKey: string;
  loader: (signal: AbortSignal) => Promise<string>;
  tick: number;
}) {
  const res = useScopedResource(scopeKey, true, loader, tick);
  return (
    <div>
      <span data-testid="data">{res.data ?? "EMPTY"}</span>
      <span data-testid="stale">{String(res.stale)}</span>
      <span data-testid="refreshing">{String(res.refreshing)}</span>
      <span data-testid="refreshedAt">{res.refreshedAt ?? "NONE"}</span>
      <span data-testid="error">{res.error ?? "OK"}</span>
    </div>
  );
}

afterEach(cleanup);

describe("useScopedResource metadata and scope clearing", () => {
  it("clears previous-scope data immediately on scope change and marks same-scope failure stale", async () => {
    const loaderA = vi
      .fn()
      .mockResolvedValueOnce("Alpha Data")
      .mockRejectedValueOnce(new Error("Refresh 503"));
    const loaderB = vi.fn().mockImplementation(
      () => new Promise<string>(() => {}),
    );

    const { rerender } = render(<Probe scopeKey="site-a" loader={loaderA} tick={0} />);
    await waitFor(() => {
      expect(screen.getByTestId("data").textContent).toBe("Alpha Data");
    });
    expect(screen.getByTestId("refreshedAt").textContent).not.toBe("NONE");

    rerender(<Probe scopeKey="site-a" loader={loaderA} tick={1} />);
    await waitFor(() => {
      expect(screen.getByTestId("stale").textContent).toBe("true");
    });
    expect(screen.getByTestId("data").textContent).toBe("Alpha Data");
    expect(screen.getByTestId("error").textContent).toBe("Refresh 503");

    rerender(<Probe scopeKey="site-b" loader={loaderB} tick={0} />);
    expect(screen.getByTestId("data").textContent).toBe("EMPTY");
    expect(screen.getByTestId("stale").textContent).toBe("false");
    expect(screen.getByTestId("refreshedAt").textContent).toBe("NONE");
  });
});
