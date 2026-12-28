import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "@/components/layout/AppShell";
import * as apiModule from "@/services/api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("@/components/ui/PlantTopologyScene", () => ({
  default: () => <div data-testid="scene" />,
}));

class FakeEventSource {
  addEventListener = vi.fn();
  close = vi.fn();
  onerror: (() => void) | null = null;
}

const siteA = { site_id: "site-a", name: "Plant Alpha", role: "admin", environment: "SIMULATION" };
const siteB = { site_id: "site-b", name: "Plant Beta", role: "admin", environment: "SIMULATION" };

function makeProfile(siteId: string) {
  return {
    user_id: "u1",
    username: "admin",
    full_name: "Admin",
    role: "admin",
    site_id: siteId,
    expires: Math.floor(Date.now() / 1000) + 3600,
    sites: [siteA, siteB],
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  sessionStorage.clear();
  apiModule.deactivate();
});

describe("AppShell site-switch race protection and non-destructive errors", () => {
  it("ignores late site-switch responses when operator switches A -> B -> A rapidly", async () => {
    vi.stubGlobal("EventSource", FakeEventSource);
    const resolvers: Record<string, (p: apiModule.Profile) => void> = {};
    const signals: AbortSignal[] = [];

    vi.spyOn(apiModule, "request").mockImplementation((path, init) => {
      if (path === "/api/v1/auth/me") return Promise.resolve(makeProfile("site-a"));
      if (path.includes("site_id=site-b")) {
        if (init?.signal) signals.push(init.signal);
        return new Promise((resolve) => {
          resolvers.b = resolve;
        });
      }
      if (path.includes("site_id=site-a")) {
        if (init?.signal) signals.push(init.signal);
        return new Promise((resolve) => {
          resolvers.a2 = resolve;
        });
      }
      return Promise.resolve({} as never);
    });

    render(
      <AppShell>
        <div data-testid="workspace-body">Active operator workspace</div>
      </AppShell>,
    );

    const plantSelect = (await screen.findByLabelText("Plant")) as HTMLSelectElement;
    fireEvent.change(plantSelect, { target: { value: "site-b" } });
    fireEvent.change(plantSelect, { target: { value: "site-a" } });

    expect(signals[0]?.aborted).toBe(true);
    resolvers.a2(makeProfile("site-a"));
    resolvers.b(makeProfile("site-b"));

    await waitFor(() => {
      expect(apiModule.site).toBe("site-a");
    });
    expect(screen.getByTestId("workspace-body")).toBeDefined();
  });

  it("shows non-destructive alert banner on non-401 api-failure without unmounting workspace", async () => {
    vi.stubGlobal("EventSource", FakeEventSource);
    vi.spyOn(apiModule, "request").mockResolvedValue(makeProfile("site-a"));

    render(
      <AppShell>
        <div data-testid="workspace-body">Important operator form</div>
      </AppShell>,
    );

    await screen.findByTestId("workspace-body");
    window.dispatchEvent(
      new CustomEvent("api-failure", {
        detail: new apiModule.ApiError("Drift endpoint timed out", 504),
      }),
    );

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Drift endpoint timed out");
    expect(screen.getByTestId("workspace-body")).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText(/Drift endpoint timed out/)).toBeNull();
  });
});
