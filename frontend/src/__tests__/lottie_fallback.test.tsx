import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ImportJobIndicator } from "@/components/animation/ImportJobIndicator";

afterEach(cleanup);

describe("ImportJobIndicator static fallback", () => {
  it("renders accessible status and progress bar without mounting Lottie when animate is false", () => {
    render(
      <ImportJobIndicator
        jobId="job-1"
        status="RUNNING"
        progress={42}
        animate={false}
      />,
    );
    expect(screen.getByRole("status").textContent).toBe("Import processing");
    const bar = screen.getByRole("progressbar") as HTMLProgressElement;
    expect(bar.value).toBe(42);
    expect(document.querySelector("canvas")).toBeNull();
  });

  it("renders PENDING, COMPLETED, and FAILED labels accurately", () => {
    const { rerender } = render(
      <ImportJobIndicator jobId="j2" status="PENDING" animate={false} />,
    );
    expect(screen.getByRole("status").textContent).toBe("Import queued");

    rerender(
      <ImportJobIndicator jobId="j2" status="COMPLETED" animate={false} />,
    );
    expect(screen.getByRole("status").textContent).toBe("Import completed");

    rerender(
      <ImportJobIndicator jobId="j2" status="FAILED" animate={false} />,
    );
    expect(screen.getByRole("status").textContent).toBe("Import failed");
  });
});
