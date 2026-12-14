import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { AppShell } from "@/components/layout/AppShell";
import { SessionGate } from "@/components/layout/SessionGate";
import { request, activate, scoped, api } from "@/services/api";
vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn() }),
}));

afterEach(() => {
  vi.useRealTimers();
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});
it("renders sign-in when unauthorized and replaces it with the server profile", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({ detail: "Sign in" }, { status: 401 }),
    )
    .mockResolvedValueOnce(Response.json({}))
    .mockResolvedValueOnce(
      Response.json({
        user: {
          username: "tester",
          role: "operator",
          site_id: "S",
          sites: [],
          expires: Date.now() / 1000 + 500,
        },
      }),
    );
  vi.stubGlobal("fetch", fetch);
  render(<SessionGate>{(u) => <span>{u.username}</span>}</SessionGate>);
  const button = await screen.findByRole("button", { name: "Sign in" });
  fireEvent.change(screen.getByLabelText("Username"), {
    target: { value: "tester" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "isolated" },
  });
  fireEvent.click(button);
  await waitFor(() => expect(screen.getByText("tester")).toBeDefined());
});
it("sends CSRF on mutations and surfaces API errors", async () => {
  document.cookie = "drishya_csrf=testonly";
  const fetch = vi
    .fn()
    .mockResolvedValue(
      Response.json({ detail: "Permission denied" }, { status: 403 }),
    );
  vi.stubGlobal("fetch", fetch);
  await expect(request("/api/v1/alarms", { method: "POST" })).rejects.toThrow(
    "Permission denied",
  );
  expect(fetch.mock.calls[0][1].headers.get("X-CSRF-Token")).toBe("testonly");
  expect(fetch.mock.calls[0][1].credentials).toBe("include");
});

it("binds a request to the selected plant and preserves deliberate site switches", () => {
  activate({
    user_id: "1",
    username: "tester",
    full_name: "Test",
    role: "operator",
    site_id: "East",
    expires: 100,
    sites: [],
  });
  expect(scoped("/api/v1/events?limit=25")).toBe(
    "/api/v1/events?limit=25&site_id=East",
  );
  expect(scoped("/api/v1/auth/me?site_id=West")).toBe(
    "/api/v1/auth/me?site_id=West",
  );
  expect(scoped("/api/v1/auth/login")).toBe("/api/v1/auth/login");
});

it("encodes filters without changing the site", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValue(Response.json({ items: [], total: 0 }));
  vi.stubGlobal("fetch", fetch);
  await api.getEvents({
    site_id: "West",
    search: "Tag&site_id=East",
    priority: "HIGH",
  });
  const url = new URL(fetch.mock.calls[0][0], location.origin);
  expect(url.searchParams.getAll("site_id")).toEqual(["West"]);
  expect(url.searchParams.get("search")).toBe("Tag&site_id=East");
});

it("terminates an unresponsive request and dispatches a retryable error", async () => {
  vi.useFakeTimers();
  vi.stubGlobal(
    "fetch",
    vi.fn(
      (_path, init) =>
        new Promise((_resolve, reject) => {
          init.signal.addEventListener("abort", () =>
            reject(new Error("aborted")),
          );
        }),
    ),
  );
  const listener = vi.fn();
  window.addEventListener("api-failure", listener, { once: true });
  const pending = expect(request("/api/v1/metrics/overview")).rejects.toThrow(
    /timed out/,
  );
  await vi.advanceTimersByTimeAsync(15001);
  await pending;
  expect(listener).toHaveBeenCalledTimes(1);
});

it("discards a superseded plant response in the real shell", async () => {
  class MockEventSource extends EventTarget {
    close() {}
  }
  vi.stubGlobal("EventSource", MockEventSource);
  const plants = ["East", "West", "North"].map((name) => ({
    name, site_id: name, environment: "SIMULATION", timezone: "UTC",
  }));
  const profile = (site_id: string) => ({
    user_id: "1", username: "tester", full_name: "Test", role: "operator",
    site_id, expires: Date.now() / 1000 + 500, sites: plants,
  });
  const complete = new Map<string, (response: Response) => void>();
  const signals = new Map<string, AbortSignal | null | undefined>();
  vi.stubGlobal("fetch", vi.fn((path: string, init?: RequestInit) => {
    const target = new URL(path, location.origin).searchParams.get("site_id");
    if (!target || target === "East") return Promise.resolve(Response.json(profile("East")));
    signals.set(target, init?.signal);
    return new Promise<Response>((resolve) => complete.set(target, resolve));
  }));
  render(<AppShell><span>Operations</span></AppShell>);
  let plant = await screen.findByRole("combobox", { name: "Plant" });
  fireEvent.change(plant, { target: { value: "West" } });
  expect((screen.getByRole("combobox", { name: "Time range" }) as HTMLSelectElement).disabled).toBe(true);
  fireEvent.change(plant, { target: { value: "North" } });
  expect(signals.get("West")?.aborted).toBe(true);
  await act(async () => complete.get("North")?.(Response.json(profile("North"))));
  plant = screen.getByRole("combobox", { name: "Plant" });
  expect((plant as HTMLSelectElement).value).toBe("North");
  await act(async () => complete.get("West")?.(Response.json(profile("West"))));
  expect((plant as HTMLSelectElement).value).toBe("North");
  expect(sessionStorage.getItem("plant")).toBe("North");
});
