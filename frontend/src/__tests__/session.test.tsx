import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { SessionGate } from "@/components/layout/SessionGate";
import { request, activate, scoped, api } from "@/services/api";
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
it("uses the theme warning color for sign-in errors", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        Response.json({ detail: "Unavailable" }, { status: 500 }),
      ),
  );
  render(<SessionGate>{(u) => <span>{u.username}</span>}</SessionGate>);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe("Unavailable");
  expect(alert.getAttribute("style")).toContain("var(--warning)");
  expect(screen.getByText("DRISHYA AI LABS").getAttribute("style")).toContain("var(--primary)");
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
  await api.historicalEvents("alarm_type=Flow&tag=Tag%26site_id%3DEast", 50, 0, "occurred_at", "asc", "West");
  const url = new URL(fetch.mock.calls[0][0], location.origin);
  expect(url.searchParams.getAll("site_id")).toEqual(["West"]);
  expect(url.searchParams.get("tag")).toBe("Tag&site_id=East");
});

it("terminates an unresponsive request and dispatches a retryable error", async () => {
  vi.useFakeTimers();
  vi.stubGlobal(
    "fetch",
    vi.fn(
      (_path, init) =>
        new Promise((_resolve, reject) => {
          init.signal.addEventListener("abort", () =>
            reject(new DOMException("aborted", "AbortError")),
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
it("preserves caller cancellation without a global error", async () => {
  const controller = new AbortController();
  const listener = vi.fn();
  window.addEventListener("api-failure", listener);
  vi.stubGlobal(
    "fetch",
    vi.fn(
      (_path, init) =>
        new Promise((_resolve, reject) =>
          init.signal.addEventListener("abort", () =>
            reject(new DOMException("aborted", "AbortError")),
          ),
        ),
    ),
  );
  const pending = expect(
    request("/api/v1/metrics/overview", { signal: controller.signal }),
  ).rejects.toMatchObject({ name: "AbortError" });
  controller.abort();
  await pending;
  expect(listener).not.toHaveBeenCalled();
  window.removeEventListener("api-failure", listener);
});
