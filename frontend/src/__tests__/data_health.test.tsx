import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import DataHealthPage from "@/app/data-health/page";
import { api, ApiError, type DatasetImportJob } from "@/services/api";
vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => ({ siteId: "test", role: "admin" }),
}));
vi.mock("@/lib/useScopedResource", () => ({
  useScopedResource: () => ({ data: null }),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
it("retries transient status errors without uploading again", async () => {
  const queued = { job_id: "j1", status: "PENDING" } as DatasetImportJob;
  const done = {
    ...queued,
    status: "COMPLETED",
    result: { imported_rows: 3, rejected_rows: 0, duplicate_rows: 0 },
  } as DatasetImportJob;
  const upload = vi.spyOn(api, "uploadDataset").mockResolvedValue(queued);
  const poll = vi
    .spyOn(api, "datasetImportJob")
    .mockRejectedValueOnce(new ApiError("offline", 0))
    .mockResolvedValueOnce(done);
  render(<DataHealthPage />);
  const status = screen.getByRole("status");
  expect(status.textContent).toBe("");
  fireEvent.change(screen.getByLabelText("Workbook"), {
    target: { files: [new File(["x"], "case.xlsx")] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Validate" }));
  await screen.findByText(
    /Status temporarily unavailable/,
    {},
    { timeout: 4000 },
  );
  expect(
    (screen.getByRole("button", { name: "Validating…" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await screen.findByText(/Validated 3 rows/, {}, { timeout: 5000 });
  expect(status.textContent).toContain("Validated 3 rows");
  expect(upload).toHaveBeenCalledTimes(1);
  expect(poll).toHaveBeenCalledTimes(2);
}, 10000);

it("keeps Import disabled when a stale preview for file A resolves after selecting file B", async () => {
  let resolveA!: (job: DatasetImportJob) => void;
  const deferredA = new Promise<DatasetImportJob>((resolve) => {
    resolveA = resolve;
  });
  const upload = vi.spyOn(api, "uploadDataset").mockReturnValue(deferredA);
  render(<DataHealthPage />);

  const input = screen.getByLabelText("Workbook");
  fireEvent.change(input, {
    target: { files: [new File(["a"], "a.xlsx")] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Validate" }));
  expect(upload).toHaveBeenCalledTimes(1);

  fireEvent.change(input, {
    target: { files: [new File(["b"], "b.xlsx")] },
  });
  resolveA({
    job_id: "j-a",
    status: "COMPLETED",
    result: { imported_rows: 10, rejected_rows: 0, duplicate_rows: 0 },
  } as DatasetImportJob);
  await Promise.resolve();
  await Promise.resolve();

  const importBtn = screen.getByRole("button", {
    name: "Import",
  }) as HTMLButtonElement;
  expect(importBtn.disabled).toBe(true);
});

it("sends the selected file name as provenance", async () => {
  const fetchMock = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(
      new Response(JSON.stringify({ job_id: "j1", status: "PENDING" }), {
        status: 202,
      }),
    );
  await api.uploadDataset(new File(["x"], "Plant A.xlsx"), "dry_run", "v1");
  expect(String(fetchMock.mock.calls[0][0])).toContain("filename=Plant+A.xlsx");
  fetchMock.mockRestore();
});
