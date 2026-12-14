export const PRIORITY_RANK: Record<string, number> = {
  CRITICAL: 0,
  HIGH: 1,
  MEDIUM: 2,
  LOW: 3,
};

/** Three wall-clock shifts in the plant's configured timezone. */
export function shiftName(date: Date, plantTimezone?: string | null) {
  if (!plantTimezone || !Number.isFinite(date.getTime()))
    return "Plant shift unavailable";
  let hour: number;
  try {
    hour = Number(
      new Intl.DateTimeFormat("en-GB", {
        timeZone: plantTimezone,
        hour: "2-digit",
        hourCycle: "h23",
      }).format(date),
    );
  } catch (err) {
    if (err instanceof RangeError) return "Plant shift unavailable";
    throw err;
  }
  if (hour >= 6 && hour < 14) return "Shift 1 · 06:00-14:00";
  if (hour >= 14 && hour < 22) return "Shift 2 · 14:00-22:00";
  return "Shift 3 · 22:00-06:00";
}

/** Plain-language age of an event. */
export function ageLabel(iso: string, now = Date.now()) {
  const minutes = Math.max(
    0,
    Math.round((now - new Date(iso).getTime()) / 60000),
  );
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ${minutes % 60} min ago`;
  return `${Math.floor(hours / 24)} d ago`;
}

export function priorityRank(priority: string | null | undefined) {
  return PRIORITY_RANK[(priority || "MEDIUM").toUpperCase()] ?? 9;
}

type AttentionEvent = {
  event_id: string;
  priority?: string | null;
  occurred_at: string;
};

/** Active, unacknowledged alarms in the order the operator asked for. */
export function sortAttention<T extends AttentionEvent>(
  events: T[],
  sort: "priority" | "oldest" = "priority",
) {
  return [...events].sort((left, right) => {
    if (sort === "oldest")
      return (
        new Date(left.occurred_at).getTime() -
        new Date(right.occurred_at).getTime()
      );
    const rank = priorityRank(left.priority) - priorityRank(right.priority);
    return (
      rank ||
      new Date(right.occurred_at).getTime() -
        new Date(left.occurred_at).getTime()
    );
  });
}
