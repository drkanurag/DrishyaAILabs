import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { LoadError, useData } from "@/components/ui/Workspace";
import { request } from "@/services/api";

vi.mock("@/services/api", () => ({ request: vi.fn(), site: "SITE-A" }));

function Probe({ path }: { path: string }) {
  const { data, loading, error, refresh } = useData<string>(path);
  if (error) return <LoadError error={error} retry={refresh} />;
  return <span>{loading ? "Loading" : data}</span>;
}

test("failed workspace reads show a retry that starts a fresh request", async () => {
  vi.mocked(request)
    .mockRejectedValueOnce(new Error("Temporarily unavailable"))
    .mockResolvedValueOnce("Recovered");
  render(<Probe path="assets" />);
  await screen.findByRole("alert");
  expect(screen.getByText("Temporarily unavailable")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Recovered")).toBeTruthy();
});

test("changing the request aborts the former read and ignores its late result", async () => {
  let resolveFormer!: (value: string) => void;
  vi.mocked(request)
    .mockImplementationOnce(() => new Promise((resolve) => { resolveFormer = resolve as (value: string) => void; }))
    .mockResolvedValueOnce("Current asset");
  const { rerender } = render(<Probe path="assets/a" />);
  const formerSignal = vi.mocked(request).mock.lastCall?.[1]?.signal;
  rerender(<Probe path="assets/b" />);
  expect(formerSignal?.aborted).toBe(true);
  await act(async () => resolveFormer("Former asset"));
  await waitFor(() => expect(screen.getByText("Current asset")).toBeTruthy());
  expect(screen.queryByText("Former asset")).toBeNull();
});
