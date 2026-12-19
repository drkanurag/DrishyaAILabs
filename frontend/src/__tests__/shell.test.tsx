import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { AppShell } from "@/components/layout/AppShell";
vi.mock("next/navigation", () => ({ usePathname: () => "/", useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/layout/SessionGate", () => ({
SessionGate: ({ children }: { children: (user: { username: string; role: string; site_id: string; sites: string[] }, change: () => void) => ReactNode }) => children({ username: "tester", role: "operator", site_id: "s", sites: [] }, () => {}),
}));
it("provides a skip link to main content", () => {
vi.stubGlobal("EventSource", class { addEventListener() {} close() {} });
const { unmount } = render(<AppShell><h1>Content</h1></AppShell>);
const link = screen.getByRole("link", { name: "Skip to main content" });
const main = screen.getByRole("main");
expect(link.getAttribute("href")).toBe("#main-content");
expect(main.id).toBe("main-content");
expect(main.tabIndex).toBe(-1);
link.focus();
expect(document.activeElement).toBe(link);
unmount();
vi.unstubAllGlobals();
});