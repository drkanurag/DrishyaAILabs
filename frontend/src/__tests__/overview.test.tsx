import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import Overview from "@/app/page";
import { activate, api } from "@/services/api";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("overview attention loading", () => {
  it("shows and pages alarms before metrics have completed", async () => {
    activate({
      user_id: "u",
      username: "u",
      full_name: "Operator",
      role: "operator",
      site_id: "site-a",
      expires: 9999999999,
      sites: [],
    });
    vi.stubGlobal(
      "fetch",
      vi.fn((path: string) => {
        if (path.includes("/metrics/overview")) return new Promise(() => {});
        if (path.includes("/metrics/bad-actors")) return Promise.resolve(Response.json({ bad_actors: [] }));
        const offset = Number(
          new URL(path, location.origin).searchParams.get("offset"),
        );
        return Promise.resolve(
          Response.json({
            items: [
              {
                alarm_id: `alarm-${offset}`,
                instance_id: `instance-${offset}`,
                tag_name: `PUMP-${offset}`,
                priority: "CRITICAL",
                state: "ACTIVE",
                occurred_at: "2026-01-01T12:00:00Z",
                acknowledged_at: "2026-01-01T12:00:01Z",
                repeat_count: 3,
              },
            ],
            limit: 8,
            offset,
            next_offset: offset === 0 ? 8 : null,
          }),
        );
      }),
    );
    render(<Overview />);
    expect(await screen.findByText("PUMP-0")).toBeDefined();
    expect(screen.getByRole("link", { name: "Open detail" }).getAttribute("href")).toBe("/alarms?event=alarm-0");
    expect(screen.getByText("3 repetitions")).toBeDefined();
    expect(screen.queryByRole("button", { name: "Acknowledge" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("PUMP-8")).toBeDefined();
    expect(screen.queryByText("PUMP-0")).toBeNull();
    const mockedFetch = vi.mocked(fetch);
    expect(mockedFetch.mock.calls.filter(([url]) => String(url).includes("/metrics/overview"))).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Show analytics" }));
    await waitFor(() => expect(mockedFetch.mock.calls.filter(([url]) => String(url).includes("/metrics/overview"))).toHaveLength(1));
    const before = mockedFetch.mock.calls.length;
    window.dispatchEvent(new Event("alarm-update"));
    window.dispatchEvent(new Event("alarm-update"));
    await waitFor(() => expect(mockedFetch).toHaveBeenCalledTimes(before + 1));
    expect(mockedFetch.mock.calls.filter(([url]) => String(url).includes("/metrics/overview"))).toHaveLength(1);
  });

  it("coalesces identical reads within one session but not across sites", async () => {
    const fetch = vi.fn(async () =>
      Response.json({ items: [], limit: 8, offset: 0, next_offset: null }),
    );
    vi.stubGlobal("fetch", fetch);
    const a = api.getUnresolvedAlarms("site-a");
    expect(a).toBe(api.getUnresolvedAlarms("site-a"));
    await Promise.all([a, api.getUnresolvedAlarms("site-b")]);
    expect(fetch).toHaveBeenCalledTimes(2);
    await api.getUnresolvedAlarms("site-a");
    expect(fetch).toHaveBeenCalledTimes(3);
  });
});
