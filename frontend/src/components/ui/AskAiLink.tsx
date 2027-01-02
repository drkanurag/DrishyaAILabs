"use client";

import { Bot } from "lucide-react";
import Link from "next/link";

export type AskAiContext = {
  section: string;
  revisionId?: string | null;
  plantArea?: string | null;
  alarmGroup?: string | null;
  alarmType?: string | null;
  tagName?: string | null;
  dateStart?: string | null;
  dateEnd?: string | null;
  prompt?: string | null;
};

export function AskAiLink({
  context,
  label = "Ask AI",
  className = "",
}: {
  context: AskAiContext;
  label?: string;
  className?: string;
}) {
  const params = new URLSearchParams();
  params.set("section", context.section);
  if (context.revisionId) params.set("revision_id", context.revisionId);
  if (context.plantArea) params.set("plant_area", context.plantArea);
  if (context.alarmGroup) params.set("alarm_group", context.alarmGroup);
  if (context.alarmType) params.set("alarm_type", context.alarmType);
  if (context.tagName) params.set("tag_name", context.tagName);
  if (context.dateStart) params.set("date_start", context.dateStart);
  if (context.dateEnd) params.set("date_end", context.dateEnd);
  if (context.prompt) params.set("q", context.prompt);

  return (
    <Link
      href={`/copilot?${params.toString()}`}
      className={
        className ||
        "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-[var(--primary)]/40 bg-[var(--primary-soft)] text-[var(--primary)] hover:bg-[var(--primary)]/20 transition-colors"
      }
    >
      <Bot className="w-3.5 h-3.5 shrink-0" />
      <span>{label}</span>
    </Link>
  );
}
