import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import LiveAlarmFeedPage from "@/app/alarms/page";
import { api, request } from "@/services/api";

vi.mock("@/services/api", () => ({
  api: {
    getEvents: vi.fn(),
    simulateEvent: vi.fn(),
    acknowledgeEvent: vi.fn(),
  },
  request: vi.fn(),
  site: "plant-a",
  hours: 24,
  role: "engineer",
  environment: "SIMULATION",
  csv: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/alarms");
});

describe("Alarms page deep-link and queue filters", () => {
  it("opens the linked alarm event drawer from ?event_id= even when the feed page is empty", async () => {
    window.history.replaceState({}, "", "/alarms?event_id=evt-99");
    vi.mocked(api.getEvents).mockResolvedValue({
      total: 0,
      limit: 100,
      offset: 0,
      items: [],
    } as never);
    vi.mocked(request).mockImplementation(async (path: string) => {
      if (path.startsWith("/api/v1/events/evt-99")) {
        return {
          event_id: "evt-99",
          source_event_id: "src-99",
          site_id: "plant-a",
          asset_id: "PUMP-99",
          console_id: "C1",
          tag_name: "PI-99",
          alarm_type: "Pressure",
          state: "ACTIVE",
          priority: "HIGH",
          message: "Linked high pressure event",
          occurred_at: "2026-01-01T10:00:00Z",
          received_at: "2026-01-01T10:00:05Z",
          provenance: "SIMULATION",
        } as never;
      }
      return { items: [] } as never;
    });

    render(<LiveAlarmFeedPage />);
    await waitFor(() => {
      expect(screen.getByText("EVENT DETAILS")).toBeDefined();
    });
    expect(screen.getByText("PI-99")).toBeDefined();
    expect(screen.getByText("PUMP-99")).toBeDefined();
  });

  it("shows a notice when a deep-linked event is missing or inaccessible", async () => {
    window.history.replaceState({}, "", "/alarms?event_id=evt-missing");
    vi.mocked(api.getEvents).mockResolvedValue({
      total: 0,
      limit: 100,
      offset: 0,
      items: [],
    } as never);
    vi.mocked(request).mockRejectedValue(new Error("404"));

    render(<LiveAlarmFeedPage />);
    await waitFor(() => {
      expect(
        screen.getByText(/Linked alarm event was not found or is inaccessible/i),
      ).toBeDefined();
    });
    expect(screen.queryByText("EVENT DETAILS")).toBeNull();
  });

  it("hides unsupported feed-only filters when switched to Operator Queue mode", async () => {
    window.history.replaceState({}, "", "/alarms");
    vi.mocked(api.getEvents).mockResolvedValue({
      total: 0,
      limit: 100,
      offset: 0,
      items: [],
    } as never);
    vi.mocked(request).mockResolvedValue({
      total: 0,
      limit: 50,
      offset: 0,
      items: [],
    } as never);

    render(<LiveAlarmFeedPage />);
    expect(screen.getByPlaceholderText("Asset ID")).toBeDefined();
    expect(
      screen.getByPlaceholderText(/Search tag, asset, or alarm message/i),
    ).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Operator Queue" }));
    await waitFor(() => {
      expect(screen.getByText("Operator Alarm Queue")).toBeDefined();
    });
    expect(screen.queryByPlaceholderText("Asset ID")).toBeNull();
    expect(
      screen.queryByPlaceholderText(/Search tag, asset, or alarm message/i),
    ).toBeNull();
    expect(screen.queryByRole("button", { name: /Newest first|Oldest first/i })).toBeNull();
  });
});
