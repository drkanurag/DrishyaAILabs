import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AssistantPage from "@/app/copilot/page";
import { api } from "@/services/api";

vi.mock("@/components/layout/SessionGate", () => ({
  useSession: () => ({ siteId: "plant-a", role: "engineer", user: null, environment: "SIMULATION", hours: 24, change: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Drishya AI Assistant page", () => {
  it("shows Local Evidence Only mode, submits question, renders structured fields and citations", async () => {
    vi.spyOn(api, "assistantStatus").mockResolvedValue({
      enabled: false,
      external_evidence_approved: false,
      gemini_available: false,
      model: null,
      provider_mode: "LOCAL_EVIDENCE",
      reason: "AI_DISABLED",
    });
    vi.spyOn(api, "getInvestigations").mockResolvedValue({ items: [] });
    const askSpy = vi.spyOn(api, "askCopilot").mockResolvedValue({
      investigation_id: "inv-1",
      site_id: "plant-a",
      question: "What is alarm chattering?",
      answer: "Summary",
      status: "ANSWERED",
      provider_mode: "LOCAL_EVIDENCE",
      summary: "Alarm chattering proxy means 3+ same-tag records in a closed 60s window.",
      verified_findings: ["Distinct from CHB labels without timestamps."],
      suggested_review_steps: ["Verify dataset revision and shift clustering."],
      limitations: ["No ACTIVE/CLEARED transitions available."],
      related_dashboard_section: "chattering",
      citations: [
        {
          source_id: "KB:chattering-definition",
          source_type: "PROJECT",
          reference_id: "Definitions",
          title: "Alarm Chattering vs Flood Definitions",
          excerpt: "3 or more records in 60 seconds.",
        },
      ],
      confidence: "VERIFIED_LOCAL",
      created_at: "2026-12-30T10:00:00Z",
    });

    render(<AssistantPage />);
    await waitFor(() => expect(screen.getAllByText("Local Evidence Only").length).toBeGreaterThan(0));

    fireEvent.change(screen.getByLabelText("Ask Drishya AI Assistant"), {
      target: { value: "What is alarm chattering?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Send/i }));

    await waitFor(() =>
      expect(screen.getByText(/closed 60s window/i)).toBeTruthy(),
    );
    expect(askSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Supporting Evidence")).toBeTruthy();
    expect(screen.getByText("Suggested Human-Led Investigation Steps")).toBeTruthy();
    expect(screen.getByText(/Alarm Chattering vs Flood Definitions/i)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Open Chattering Analysis/i })).toBeTruthy();
  });

  it("clears private conversation history on confirmation", async () => {
    vi.spyOn(globalThis, "confirm").mockReturnValue(true);
    vi.spyOn(api, "assistantStatus").mockResolvedValue({
      enabled: false,
      external_evidence_approved: false,
      gemini_available: false,
      model: null,
      provider_mode: "LOCAL_EVIDENCE",
      reason: "AI_DISABLED",
    });
    vi.spyOn(api, "getInvestigations").mockResolvedValue({
      items: [
        {
          investigation_id: "inv-1",
          site_id: "plant-a",
          question: "Old question",
          answer: "Old answer",
          citations: [],
          confidence: "VERIFIED_LOCAL",
          created_at: "2026-12-30T10:00:00Z",
        },
      ],
    });
    const clearSpy = vi.spyOn(api, "clearInvestigations").mockResolvedValue({ deleted: 1 });

    render(<AssistantPage />);
    await waitFor(() => expect(screen.getAllByText("Old question").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: /Clear/i }));
    await waitFor(() => expect(clearSpy).toHaveBeenCalledWith("plant-a"));
    await waitFor(() => expect(screen.getByText(/No questions asked yet/i)).toBeTruthy());
  });
});
