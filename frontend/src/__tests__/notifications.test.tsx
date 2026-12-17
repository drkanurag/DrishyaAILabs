import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Notifications from "@/app/notifications/page";
import { post, request } from "@/services/api";

vi.mock("@/services/api", () => ({
  request: vi.fn(),
  post: vi.fn(),
  site: "SITE-A",
}));

beforeEach(() => vi.clearAllMocks());

test("failed preference changes roll back and expose a retry", async () => {
  vi.mocked(request).mockResolvedValue({
    muted: [],
    items: [],
  });
  vi.mocked(post)
    .mockRejectedValueOnce(new Error("Preference service unavailable"))
    .mockResolvedValueOnce({ muted: ["ALARM"] });
  render(<Notifications />);
  const alarm = await screen.findByRole("checkbox", { name: "ALARM" });
  expect((alarm as HTMLInputElement).checked).toBe(true);
  fireEvent.click(alarm);
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Preference service unavailable",
  );
  await waitFor(() => expect((alarm as HTMLInputElement).checked).toBe(true));
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("failed read updates remain unread and can be retried", async () => {
  vi.mocked(request).mockResolvedValue({
    muted: [],
    items: [
      {
        notification_id: "n-1",
        category: "FLOOD",
        priority: "HIGH",
        message: "Flood at P-1",
        created_at: "2026-01-01T00:00:00Z",
        seen: null,
      },
    ],
  });
  vi.mocked(post)
    .mockRejectedValueOnce(new Error("Read service unavailable"))
    .mockResolvedValueOnce({ status: "read" });
  render(<Notifications />);
  fireEvent.click(await screen.findByRole("button", { name: "Mark read" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Read service unavailable",
  );
  expect(await screen.findByRole("button", { name: "Mark read" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("alert")).toBeNull();
});
