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
import { request } from "@/services/api";
afterEach(() => {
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
