import { describe, expect, it } from "vitest";
import {
  ageLabel,
  priorityRank,
  shiftName,
  sortAttention,
} from "@/lib/operator";

const at = (hour: number) => new Date(Date.UTC(2026, 11, 13, hour));

describe("operator helpers", () => {
  it("maps the three shifts with a 06:00 first start", () => {
    expect(shiftName(at(6), "UTC")).toContain("Shift 1");
    expect(shiftName(at(13), "UTC")).toContain("Shift 1");
    expect(shiftName(at(14), "UTC")).toContain("Shift 2");
    expect(shiftName(at(21), "UTC")).toContain("Shift 2");
    expect(shiftName(at(22), "UTC")).toContain("Shift 3");
    expect(shiftName(at(5), "UTC")).toContain("Shift 3");
  });

  it("uses plant wall-clock time across DST and rejects unknown zones", () => {
    const zone = "America/Edmonton";
    expect(shiftName(new Date("2026-03-08T11:59:00Z"), zone)).toContain("Shift 3");
    expect(shiftName(new Date("2026-03-08T12:00:00Z"), zone)).toContain("Shift 1");
    expect(shiftName(new Date("2026-11-01T07:30:00Z"), zone)).toContain("Shift 3");
    expect(shiftName(new Date("2026-11-01T08:30:00Z"), zone)).toContain("Shift 3");
    expect(shiftName(at(6), "Not/AZone")).toBe("Plant shift unavailable");
    expect(shiftName(at(6), null)).toBe("Plant shift unavailable");
  });

  it("reads priority from the plant value only", () => {
    expect(priorityRank("CRITICAL")).toBe(0);
    expect(priorityRank("low")).toBe(3);
    expect(priorityRank(null)).toBe(2);
  });

  it("writes plain ages", () => {
    const now = new Date("2026-12-13T12:00:00Z").getTime();
    expect(ageLabel("2026-12-13T11:59:40Z", now)).toBe("just now");
    expect(ageLabel("2026-12-13T11:30:00Z", now)).toBe("30 min ago");
    expect(ageLabel("2026-12-13T09:15:00Z", now)).toBe("2 h 45 min ago");
    expect(ageLabel("2026-12-11T12:00:00Z", now)).toBe("2 d ago");
  });

  it("puts priority first, then the newest, and can sort by age", () => {
    const events = [
      { event_id: "a", priority: "LOW", occurred_at: "2026-12-13T10:00:00Z" },
      {
        event_id: "b",
        priority: "CRITICAL",
        occurred_at: "2026-12-13T09:00:00Z",
      },
      {
        event_id: "c",
        priority: "CRITICAL",
        occurred_at: "2026-12-13T11:00:00Z",
      },
    ];
    expect(sortAttention(events).map((event) => event.event_id)).toEqual([
      "c",
      "b",
      "a",
    ]);
    expect(
      sortAttention(events, "oldest").map((event) => event.event_id),
    ).toEqual(["b", "a", "c"]);
  });
});
