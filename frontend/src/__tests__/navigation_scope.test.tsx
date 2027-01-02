import { cleanup, render, screen, within } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "@/components/layout/AppShell";

let mockRole = "operator";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("@/components/layout/SessionGate", () => ({
  SessionGate: ({
    children,
  }: {
    children: (user: Record<string, unknown>, change: () => void) => React.ReactNode;
  }) =>
    children(
      {
        user_id: "u1",
        username: "tester",
        full_name: "Tester",
        role: mockRole,
        site_id: "s1",
        expires: Math.floor(Date.now() / 1000) + 3600,
        sites: [{ site_id: "s1", name: "SAGD Plant", role: mockRole, environment: "SIMULATION" }],
      },
      () => {},
    ),
}));

afterEach(() => {
  cleanup();
  mockRole = "operator";
});

describe("Simplified navigation scope", () => {
  it("renders exactly 6 primary navigation items and hides removed enterprise modules", () => {
    render(
      <AppShell>
        <div>Body</div>
      </AppShell>,
    );
    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/",
      "/historical",
      "/chattering",
      "/predictions",
      "/models",
      "/copilot",
    ]);
    for (const removed of [
      "/twin",
      "/digital-twin",
      "/asset-graph",
      "/incidents",
      "/replay",
      "/handover",
      "/reports",
      "/rationalization",
      "/notifications",
    ]) {
      expect(document.querySelector(`a[href="${removed}"]`)).toBeNull();
    }
    expect(screen.queryByRole("link", { name: "Data Management" })).toBeNull();
  });

  it("shows Data Management and Settings outside main nav for admins", () => {
    mockRole = "admin";
    render(
      <AppShell>
        <div>Body</div>
      </AppShell>,
    );
    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    expect(within(nav).getAllByRole("link").length).toBe(6);
    expect(within(nav).queryByRole("link", { name: "Data Management" })).toBeNull();
    expect(screen.getByRole("link", { name: "Data Management" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Settings" })).toBeTruthy();
  });
});
