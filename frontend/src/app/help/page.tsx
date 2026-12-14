"use client";

import {
  BookOpen,
  CheckCircle2,
  CircleHelp,
  Keyboard,
  LifeBuoy,
  ShieldAlert,
} from "lucide-react";
import Link from "next/link";
import { AnimatedCard } from "@/components/ui/AnimatedCard";

const TASKS = [
  {
    title: "1. Find the alarms that need you",
    body: "Open My Workspace. The section 'Needs Your Attention' lists alarms that no one has acknowledged. The highest priority comes first. Use the sort control to put the oldest alarm first.",
  },
  {
    title: "2. Look at one alarm in detail",
    body: "Open Alarm Centre and select Inspect on a row. The panel shows the equipment, the state, the repeat count, related incidents and the approved procedure when one exists.",
  },
  {
    title: "3. Acknowledge an alarm",
    body: "Acknowledge means you have seen the alarm. It does not mean the alarm is cleared and it does not close the incident. You must confirm the action before it is sent.",
  },
  {
    title: "4. Raise an incident",
    body: "From an alarm, use Create incident. Add a short title, the affected equipment and what you found. Assign it to an engineer when the work is not yours. The supervisor sees every open incident.",
  },
  {
    title: "5. Hand over your shift",
    body: "Open Shift Handover and prepare the record near the end of the shift. Add your comments, then review it with the incoming operator. Unresolved alarms and incidents stay open after the handover.",
  },
];

const GLOSSARY = [
  [
    "Active alarm",
    "The condition is present now. It is not acknowledged until a person confirms it.",
  ],
  [
    "Acknowledged",
    "A person has seen the alarm. The condition can still be present.",
  ],
  [
    "Cleared",
    "The plant condition has ended. A cleared alarm is not automatically a solved incident.",
  ],
  [
    "Repeat count",
    "How many times the same tag alarmed in the selected time window. The count comes from recorded events.",
  ],
  [
    "Repetition warning",
    "The same tag alarmed several times in a short window. It is a signal to look at the tag, not an automatic suppression.",
  ],
  [
    "Alarm flood",
    "More than 10 alarms in 10 minutes. The limit is configurable. The system does not hide any alarm during a flood.",
  ],
  [
    "Suggested checks",
    "Steps from an approved plant procedure. The source is shown. If no procedure exists, ask the shift supervisor.",
  ],
  [
    "Historical data",
    "Imported 2018 to 2020 case records. These are not live plant alarms and carry the label HISTORICAL CASE DATA.",
  ],
];

export default function HelpPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <LifeBuoy className="w-5 h-5 text-[var(--primary)]" /> Help and Guide
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Short instructions for the tasks that operators do most often.
        </p>
      </div>

      <AnimatedCard>
        <h2 className="text-sm font-semibold flex items-center gap-2">
          <BookOpen className="w-4 h-4" /> Five common tasks
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3 text-xs">
          {TASKS.map((task) => (
            <div
              key={task.title}
              className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
            >
              <div className="font-semibold text-[var(--text-primary)]">
                {task.title}
              </div>
              <p className="text-[var(--text-secondary)] mt-1 leading-relaxed">
                {task.body}
              </p>
            </div>
          ))}
        </div>
      </AnimatedCard>

      <AnimatedCard>
        <h2 className="text-sm font-semibold flex items-center gap-2">
          <CircleHelp className="w-4 h-4" /> Words used in this application
        </h2>
        <dl className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3 text-xs">
          {GLOSSARY.map(([term, meaning]) => (
            <div key={term}>
              <dt className="font-semibold text-[var(--text-primary)]">
                {term}
              </dt>
              <dd className="text-[var(--text-secondary)] mt-0.5 leading-relaxed">
                {meaning}
              </dd>
            </div>
          ))}
        </dl>
      </AnimatedCard>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <AnimatedCard>
          <h2 className="text-sm font-semibold flex items-center gap-2">
            <Keyboard className="w-4 h-4" /> Keyboard and screen reader
          </h2>
          <ul className="text-xs text-[var(--text-secondary)] mt-2 space-y-1.5">
            <li>
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--surface-elevated)] border border-[var(--border)]">
                Ctrl K
              </kbd>{" "}
              opens search for modules, tags, equipment and incidents.
            </li>
            <li>
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--surface-elevated)] border border-[var(--border)]">
                Escape
              </kbd>{" "}
              closes the open panel.
            </li>
            <li>
              Every button has a text label, so a screen reader can name it.
            </li>
            <li>
              Tab moves between controls. The focus outline is always visible.
            </li>
            <li>Motion is reduced when your device asks for less motion.</li>
          </ul>
        </AnimatedCard>

        <AnimatedCard>
          <h2 className="text-sm font-semibold flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-[#FFB547]" /> Limits you must
            know
          </h2>
          <ul className="text-xs text-[var(--text-secondary)] mt-2 space-y-1.5">
            <li>
              This application advises. It does not operate plant equipment and
              it does not write to a control system.
            </li>
            <li>
              A model estimate is an estimate. It is never a confirmed plant
              condition or a safety decision.
            </li>
            <li>
              Alarm priority comes from the plant configuration. The application
              does not change it on its own.
            </li>
            <li>
              When the connection drops, the screen keeps the last data and says
              so. Actions wait for the backend to confirm.
            </li>
          </ul>
          <p className="text-xs mt-3 flex items-center gap-1.5 text-[#22C98A]">
            <CheckCircle2 className="w-3.5 h-3.5" /> Simulation data stays
            labelled SIMULATION on every screen.
          </p>
        </AnimatedCard>
      </div>

      <AnimatedCard>
        <h2 className="text-sm font-semibold">Go to a task</h2>
        <div className="flex flex-wrap gap-2 mt-3 text-xs">
          {[
            ["/", "My Workspace"],
            ["/alarms", "Alarm Centre"],
            ["/floods", "Alarm Floods"],
            ["/incidents", "Incidents"],
            ["/equipment", "Equipment"],
            ["/handover", "Shift Handover"],
            ["/historical", "Historical Analytics"],
          ].map(([href, label]) => (
            <Link
              key={href}
              href={href}
              className="px-3 py-2 rounded-lg border border-[var(--border)] text-[var(--primary)] hover:bg-[var(--surface-elevated)]"
            >
              {label}
            </Link>
          ))}
        </div>
      </AnimatedCard>
    </div>
  );
}
