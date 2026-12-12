"use client";

import { AnimatePresence, motion } from "motion/react";
import { CheckCircle2, Plus, Radio, Search, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { drawerSlide } from "@/animations/variants";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api } from "@/services/api";
import type { AlarmEvent } from "@/types/plant";

export default function LiveAlarmFeedPage() {
  const [events, setEvents] = useState<AlarmEvent[]>([]);
  const [search, setSearch] = useState("");
  const [priority, setPriority] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [selected, setSelected] = useState<AlarmEvent | null>(null);
  const [sseConnected, setSseConnected] = useState(false);

  const loadEvents = useCallback(async () => {
    const res = await api.getEvents({
      site_id: "sagd-demo-01",
      search: search || undefined,
      priority: priority || undefined,
      state: stateFilter || undefined,
      limit: 100,
    });
    setEvents(res.items);
  }, [search, priority, stateFilter]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  useEffect(() => {
    const es = new EventSource("/api/v1/events/stream");
    es.addEventListener("connected", () => setSseConnected(true));
    es.addEventListener("alarm_event", (evt) => {
      try {
        const parsed = JSON.parse(evt.data) as AlarmEvent;
        setEvents((prev) => [parsed, ...prev].slice(0, 100));
      } catch {
        // ignore parse errors
      }
    });
    es.onerror = () => setSseConnected(false);
    return () => es.close();
  }, []);

  const handleSimulate = async () => {
    await api.simulateEvent("sagd-demo-01", undefined, 1);
    await loadEvents();
  };

  const handleAck = async (id: string) => {
    await api.acknowledgeAlarm(id);
    await loadEvents();
    if (selected?.event_id === id) {
      setSelected({ ...selected, state: "ACKNOWLEDGED" });
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <Radio className="w-5 h-5 text-[var(--primary)]" /> Live Alarm Feed
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Real-time SSE event stream · Stream status:{" "}
            <span className={sseConnected ? "text-[#22C98A]" : "text-[#FFB547]"}>
              {sseConnected ? "Connected (Simulation Stream)" : "Polling / Reconnecting"}
            </span>
          </p>
        </div>
        <button
          onClick={handleSimulate}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold bg-[rgba(24,215,203,0.14)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] hover:bg-[rgba(24,215,203,0.22)]"
        >
          <Plus className="w-3.5 h-3.5" /> Replay Simulated Event
        </button>
      </div>

      {/* Filters */}
      <AnimatedCard className="p-4">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <div className="md:col-span-2 flex items-center gap-2 px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
            <Search className="w-4 h-4 text-[var(--text-secondary)]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search tag, asset, or alarm message..."
              className="w-full bg-transparent text-xs focus:outline-none"
            />
          </div>
          <select
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
          >
            <option value="">All Priorities</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
          <select
            value={stateFilter}
            onChange={(e) => setStateFilter(e.target.value)}
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
          >
            <option value="">All States</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
            <option value="CLEARED">CLEARED</option>
          </select>
        </div>
      </AnimatedCard>

      {/* Feed Table */}
      <AnimatedCard className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2.5 pr-3">Occurred At</th>
                <th className="py-2.5 pr-3">Tag</th>
                <th className="py-2.5 pr-3">Asset</th>
                <th className="py-2.5 pr-3">Category</th>
                <th className="py-2.5 pr-3">Priority</th>
                <th className="py-2.5 pr-3">State</th>
                <th className="py-2.5 pr-3">Message</th>
                <th className="py-2.5 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {events.map((ev) => (
                <tr
                  key={ev.event_id}
                  onClick={() => setSelected(ev)}
                  className="hover:bg-[var(--surface-elevated)]/40 cursor-pointer"
                >
                  <td className="py-2.5 pr-3 tabular-nums text-[var(--text-secondary)]">
                    {new Date(ev.occurred_at).toLocaleString()}
                  </td>
                  <td className="py-2.5 pr-3 font-semibold text-[var(--primary)]">{ev.tag_name}</td>
                  <td className="py-2.5 pr-3">{ev.asset_id || "—"}</td>
                  <td className="py-2.5 pr-3">{ev.alarm_type}</td>
                  <td className="py-2.5 pr-3">{ev.priority || "MEDIUM"}</td>
                  <td className="py-2.5 pr-3">
                    <span className={ev.state === "ACTIVE" ? "text-[#F05D70] font-semibold" : "text-[#22C98A]"}>
                      {ev.state}
                    </span>
                  </td>
                  <td className="py-2.5 pr-3 max-w-[280px] truncate text-[var(--text-secondary)]">{ev.message}</td>
                  <td className="py-2.5 text-right">
                    <button className="text-[var(--primary)] hover:underline">Inspect</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </AnimatedCard>

      {/* Event Details Drawer */}
      <AnimatePresence>
        {selected && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setSelected(null)}
            className="fixed inset-0 z-50 bg-black/60 flex justify-end"
          >
            <motion.div
              variants={drawerSlide}
              initial="initial"
              animate="animate"
              exit="exit"
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-md bg-[#0D1B28] border-l border-[var(--border)] p-6 h-full overflow-y-auto space-y-5"
            >
              <div className="flex items-center justify-between border-b border-[var(--border)] pb-3">
                <div>
                  <div className="text-xs text-[var(--primary)] font-semibold">EVENT DETAILS</div>
                  <h2 className="text-lg font-bold">{selected.tag_name}</h2>
                </div>
                <button onClick={() => setSelected(null)} aria-label="Close drawer">
                  <X className="w-5 h-5" />
                </button>
              </div>
              <div className="space-y-2.5 text-xs">
                <div className="flex justify-between"><span className="text-[var(--text-secondary)]">Event ID</span><span className="font-mono">{selected.event_id.slice(0, 12)}…</span></div>
                <div className="flex justify-between"><span className="text-[var(--text-secondary)]">Asset</span><span>{selected.asset_id || "N/A"}</span></div>
                <div className="flex justify-between"><span className="text-[var(--text-secondary)]">Console</span><span>{selected.console_id || "N/A"}</span></div>
                <div className="flex justify-between"><span className="text-[var(--text-secondary)]">Category</span><span>{selected.alarm_type}</span></div>
                <div className="flex justify-between"><span className="text-[var(--text-secondary)]">State</span><span>{selected.state}</span></div>
                <div className="flex justify-between"><span className="text-[var(--text-secondary)]">Provenance</span><span>{selected.provenance}</span></div>
                <div className="pt-2">
                  <div className="text-[var(--text-secondary)] mb-1">Message</div>
                  <div className="p-3 rounded-lg bg-[var(--surface-elevated)]">{selected.message}</div>
                </div>
              </div>
              {selected.state === "ACTIVE" && (
                <button
                  onClick={() => handleAck(selected.event_id)}
                  className="w-full py-2.5 rounded-lg bg-[var(--primary)] text-[#07111B] font-semibold text-xs inline-flex items-center justify-center gap-2"
                >
                  <CheckCircle2 className="w-4 h-4" /> Acknowledge Alarm
                </button>
              )}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
