import { describe, expect, it } from "vitest";
import {
  ageLabel,
  priorityRank,
  shiftName,
  sortAttention,
} from "@/lib/operator";

const at = (hour: number) => new Date(2026, 11, 13, hour, 0, 0);

describe("operator helpers", () => {
  it("maps the three shifts with a 06:00 first start", () => {
    expect(shiftName(at(6))).toContain("Shift 1");
    expect(shiftName(at(13))).toContain("Shift 1");
    expect(shiftName(at(14))).toContain("Shift 2");
    expect(shiftName(at(21))).toContain("Shift 2");
    expect(shiftName(at(22))).toContain("Shift 3");
    expect(shiftName(at(5))).toContain("Shift 3");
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
