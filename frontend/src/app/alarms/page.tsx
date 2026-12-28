"use client";

import { AnimatePresence, motion } from "motion/react";
import { CheckCircle2, Plus, Radio, Search, X } from "lucide-react";
import { useCallback, useEffect, useState, useRef } from "react";
import { drawerSlide } from "@/animations/variants";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import {
  api,
  site,
  hours,
  role,
  environment,
  request,
  csv,
} from "@/services/api";
import type { AlarmEvent } from "@/types/plant";

import { useData } from "@/components/ui/Workspace";

type Activation = {
  instance_id: string;
  canonical_alarm_id: string;
  activated_at: string;
  cleared_at: string | null;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  can_acknowledge: boolean;
};

/** Show the current activation instance and acknowledge only that instance. */
function ActivationPanel({
  eventId,
  onChanged,
}: {
  eventId: string;
  onChanged: () => void;
}) {
  const { data, refresh } = useData<{ activation: Activation | null }>(
    "alarms/" + encodeURIComponent(eventId),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!data) return <p role="status">Checking alarm activation...</p>;
  const activation = data.activation;
  if (!activation) {
    return (
      <p className="text-xs">
        No activation instance is recorded for this event.
      </p>
    );
  }
  const stateLabel = activation.cleared_at
    ? "CLEARED"
    : activation.acknowledged_at
      ? "ACKNOWLEDGED"
      : "ACTIVE";

  return (
    <section className="text-xs space-y-2">
      <h3>Activation</h3>
      <div className="flex justify-between">
        <span className="text-[var(--text-secondary)]">State</span>
        <span>{stateLabel}</span>
      </div>
      <div className="flex justify-between">
        <span className="text-[var(--text-secondary)]">Activated</span>
        <span>{new Date(activation.activated_at).toLocaleString()}</span>
      </div>
      {activation.acknowledged_at && (
        <div className="flex justify-between">
          <span className="text-[var(--text-secondary)]">Acknowledged</span>
          <span>
            {activation.acknowledged_by} &middot;{" "}
            {new Date(activation.acknowledged_at).toLocaleString()}
          </span>
        </div>
      )}
      {error && (
        <p role="alert" className="text-[var(--warning)]">
          {error}
        </p>
      )}
      {activation.can_acknowledge && (
        <button
          disabled={busy}
          onClick={async () => {
            if (busy) return;
            setBusy(true);
            setError("");
            try {
              await api.acknowledgeAlarm(eventId);
            } catch {
              setError(
                "Alarm status may have changed. The details were refreshed.",
              );
            } finally {
              setBusy(false);
              refresh();
              onChanged();
            }
          }}
          className="w-full py-2.5 rounded-lg bg-[var(--primary)] text-[#051522] font-semibold text-xs inline-flex items-center justify-center gap-2 disabled:opacity-60"
        >
          <CheckCircle2 className="w-4 h-4" />{" "}
          {busy ? "Acknowledging..." : "Acknowledge Alarm"}
        </button>
      )}
    </section>
  );
}

function LinkedCases({ eventId }: { eventId: string }) {
  const { data } = useData<{
    incidents: { incident_id: string; title: string; status: string }[];
  }>("alarms/" + encodeURIComponent(eventId));
  if (!data) return <p role="status">Checking linked incidents...</p>;
  return (
    <section className="text-xs space-y-2">
      <h3>Linked incidents ({data.incidents.length})</h3>
      {data.incidents.map((i) => (
        <a
          className="block text-[var(--primary)] hover:underline"
          key={i.incident_id}
          href={"/incidents?id=" + encodeURIComponent(i.incident_id)}
        >
          {i.title} &middot; {i.status}
        </a>
      ))}
    </section>
  );
}

type FeedOrQueueItem = Omit<AlarmEvent, "alarm_type" | "state" | "provenance"> & {
  alarm_type?: string | null;
  state?: string | null;
  provenance?: string | null;
  instance_id?: string;
};

function readUrlParams(): URLSearchParams {
  if (typeof window === "undefined") return new URLSearchParams();
  return new URLSearchParams(window.location.search);
}

export default function LiveAlarmFeedPage() {
  const [events, setEvents] = useState<FeedOrQueueItem[]>([]);
  const [initialParams] = useState<URLSearchParams>(() => readUrlParams());
  const [viewMode, setViewMode] = useState<"feed" | "queue">(
    initialParams.get("view") === "queue" ? "queue" : "feed",
  );
  const [search, setSearch] = useState(initialParams.get("tag") || "");
  const [asset, setAsset] = useState(initialParams.get("asset") || "");
  const [consoleFilter] = useState(initialParams.get("console") || "");
  const [startFilter] = useState(initialParams.get("start") || "");
  const [endFilter] = useState(initialParams.get("end") || "");
  const [deepId] = useState(
    initialParams.get("event_id") || initialParams.get("event") || "",
  );
  const [order, setOrder] = useState("desc");
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [notice, setNotice] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loadingList, setLoadingList] = useState(false);
  const [priority, setPriority] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [selected, setSelected] = useState<FeedOrQueueItem | null>(null);
  const pageSize = viewMode === "queue" ? 50 : 100;

  const current = useRef(0);
  const listAbort = useRef<AbortController | null>(null);
  const loadEvents = useCallback(async () => {
    listAbort.current?.abort();
    const controller = new AbortController();
    listAbort.current = controller;
    const sequence = ++current.current;
    setLoadingList(true);
    setLoadError("");
    try {
      const res =
        viewMode === "queue"
          ? await request<{
              total: number;
              limit: number;
              offset: number;
              items: FeedOrQueueItem[];
            }>(
              `/api/v1/alarms/queue?site_id=${encodeURIComponent(site)}&limit=50&offset=${offset}`,
              { signal: controller.signal, suppressGlobalError: true },
            )
          : await api.getEvents({
              site_id: site,
              search: search || undefined,
              priority: priority || undefined,
              state: stateFilter || undefined,
              limit: 100,
              order,
              offset,
              asset_id: asset || undefined,
              console_id: consoleFilter || undefined,
              start: startFilter || undefined,
              end: endFilter || undefined,
              hours: startFilter ? undefined : hours,
            });
      if (sequence !== current.current || controller.signal.aborted) return;
      setEvents(res.items);
      setTotal(res.total);
    } catch (err) {
      if (
        sequence !== current.current ||
        controller.signal.aborted ||
        (err instanceof DOMException && err.name === "AbortError")
      ) {
        return;
      }
      setLoadError(
        err instanceof Error ? err.message : "Failed to load alarms.",
      );
    } finally {
      if (sequence === current.current) setLoadingList(false);
    }
  }, [
    viewMode,
    search,
    priority,
    stateFilter,
    asset,
    consoleFilter,
    startFilter,
    endFilter,
    order,
    offset,
  ]);

  useEffect(() => {
    if (!deepId) return;
    const controller = new AbortController();
    let active = true;
    request<FeedOrQueueItem>(
      `/api/v1/events/${encodeURIComponent(deepId)}?site_id=${encodeURIComponent(site)}`,
      { signal: controller.signal, suppressGlobalError: true },
    )
      .then((ev) => {
        if (active && !controller.signal.aborted) setSelected(ev);
      })
      .catch(() => {
        if (active && !controller.signal.aborted) {
          setNotice("Linked alarm event was not found or is inaccessible.");
        }
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [deepId]);

  useEffect(() => {
    if (!selected) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected]);

  useEffect(() => {
    void loadEvents();
    return () => {
      listAbort.current?.abort();
    };
  }, [loadEvents]);

  useEffect(() => {
    const refresh = () => {
      void loadEvents();
    };
    window.addEventListener("alarm-update", refresh);
    return () => window.removeEventListener("alarm-update", refresh);
  }, [loadEvents]);
  const handleSimulate = async () => {
    await api.simulateEvent(site, undefined, 1);
    await loadEvents();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold flex items-center gap-2">
            <Radio className="w-5 h-5 text-[var(--primary)]" />{" "}
            {viewMode === "queue" ? "Operator Alarm Queue" : "Live Alarm Feed"}
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            {total} matching records · Showing up to {pageSize} events per page
          </p>
        </div>
        <button
          hidden={role === "operator" || environment !== "SIMULATION"}
          onClick={handleSimulate}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold bg-[rgba(24,215,203,0.14)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] hover:bg-[rgba(24,215,203,0.22)]"
        >
          <Plus className="w-3.5 h-3.5" /> Replay Simulated Event
        </button>
      </div>

      <div className="flex items-center flex-wrap gap-3 text-xs">
        <button
          onClick={() => {
            setViewMode(viewMode === "queue" ? "feed" : "queue");
            setOffset(0);
          }}
        >
          {viewMode === "queue" ? "Switch to Live Feed" : "Operator Queue"}
        </button>
        {viewMode === "feed" && (
          <>
            <input
              className="field"
              placeholder="Asset ID"
              value={asset}
              onChange={(e) => {
                setAsset(e.target.value);
                setOffset(0);
              }}
            />
            <button onClick={() => setOrder(order === "desc" ? "asc" : "desc")}>
              {order === "desc" ? "Newest first" : "Oldest first"}
            </button>
          </>
        )}
        <button onClick={() => csv("alarms", events)}>Export page CSV</button>
        {offset > 0 && (
          <button onClick={() => setOffset(Math.max(0, offset - pageSize))}>
            Previous
          </button>
        )}
        {offset + pageSize < total && (
          <button onClick={() => setOffset(offset + pageSize)}>Next</button>
        )}
        {role !== "operator" && (
          <label>
            Import CSV{" "}
            <input
              className="max-w-48"
              type="file"
              accept=".csv"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (file) {
                  const r = await request<{ items: { status: string }[] }>(
                    "/api/v1/events/csv",
                    {
                      method: "POST",
                      headers: { "Content-Type": "text/csv" },
                      body: await file.text(),
                    },
                  );
                  setNotice(
                    r.items.length +
                      " rows · " +
                      r.items.filter((x) => x.status === "QUARANTINED").length +
                      " quarantined",
                  );
                  await loadEvents();
                }
              }}
            />
          </label>
        )}{" "}
        {notice}
      </div>

      {loadError ? (
        <div
          role="alert"
          className="panel p-3 text-xs flex flex-wrap items-center justify-between gap-2 border border-[var(--danger)]/40"
        >
          <span className="text-[var(--danger)]">
            Unable to load alarms: {loadError}
          </span>
          <button
            type="button"
            className="px-2.5 py-1 rounded border border-[var(--border)]"
            onClick={() => void loadEvents()}
          >
            Retry
          </button>
        </div>
      ) : null}

      {viewMode === "feed" && (
        <AnimatedCard className="p-4">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <div className="md:col-span-2 flex items-center gap-2 px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
              <Search className="w-4 h-4 text-[var(--text-secondary)]" />
              <input
                value={search}
                onChange={(e) => {
                  setOffset(0);
                  setSearch(e.target.value);
                }}
                placeholder="Search tag, asset, or alarm message..."
                className="w-full bg-transparent text-xs focus:outline-none"
              />
            </div>
            <select
              value={priority}
              onChange={(e) => {
                setOffset(0);
                setPriority(e.target.value);
              }}
              className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
            >
              <option value="">All Priorities</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
            <select
              value={stateFilter}
              onChange={(e) => {
                setOffset(0);
                setStateFilter(e.target.value);
              }}
              className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs"
            >
              <option value="">All States</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
              <option value="CLEARED">CLEARED</option>
            </select>
          </div>
        </AnimatedCard>
      )}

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
                  key={ev.instance_id || ev.event_id}
                  onClick={() => setSelected(ev)}
                  className="hover:bg-[var(--surface-elevated)]/40 cursor-pointer"
                >
                  <td className="py-2.5 pr-3 tabular-nums text-[var(--text-secondary)]">
                    {new Date(ev.occurred_at).toLocaleString()}
                  </td>
                  <td className="py-2.5 pr-3 font-semibold text-[var(--primary)]">
                    {ev.tag_name}
                  </td>
                  <td className="py-2.5 pr-3">{ev.asset_id || "—"}</td>
                  <td className="py-2.5 pr-3">{ev.alarm_type || "—"}</td>
                  <td className="py-2.5 pr-3">{ev.priority || "UNKNOWN"}</td>
                  <td className="py-2.5 pr-3">
                    <span
                      className={
                        ev.state === "ACTIVE"
                          ? "text-[var(--danger)] font-semibold"
                          : "text-[var(--success)]"
                      }
                    >
                      {ev.state || "—"}
                      {ev.acknowledged_at ? " · ACK" : ""}
                    </span>
                  </td>
                  <td className="py-2.5 pr-3 max-w-[280px] truncate text-[var(--text-secondary)]">
                    {ev.message}
                  </td>
                  <td className="py-2.5 text-right">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelected(ev);
                      }}
                      className="text-[var(--primary)] hover:underline"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
              {!loadingList && !loadError && events.length === 0 ? (
                <tr>
                  <td
                    colSpan={8}
                    className="py-4 text-center text-[var(--text-secondary)]"
                  >
                    No matching alarm records for the current filters.
                  </td>
                </tr>
              ) : null}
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
              role="dialog"
              aria-modal="true"
              aria-label={`Alarm event details for ${selected.tag_name}`}
              variants={drawerSlide}
              initial="initial"
              animate="animate"
              exit="exit"
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-md bg-[var(--surface)] border-l border-[var(--border)] p-6 h-full overflow-y-auto space-y-5"
            >
              <div className="flex items-center justify-between border-b border-[var(--border)] pb-3">
                <div>
                  <div className="text-xs text-[var(--primary)] font-semibold">
                    EVENT DETAILS
                  </div>
                  <h2 className="text-lg font-bold">{selected.tag_name}</h2>
                </div>
                <button
                  onClick={() => setSelected(null)}
                  aria-label="Close drawer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
              <div className="space-y-2.5 text-xs">
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">Event ID</span>
                  <span className="font-mono">
                    {selected.event_id.slice(0, 12)}…
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">Asset</span>
                  <span>{selected.asset_id || "N/A"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">Console</span>
                  <span>{selected.console_id || "N/A"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">Category</span>
                  <span>{selected.alarm_type || "—"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">State</span>
                  <span>{selected.state || "—"}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">
                    Provenance
                  </span>
                  <span>{selected.provenance || "—"}</span>
                </div>
                <div className="pt-2">
                  <div className="text-[var(--text-secondary)] mb-1">
                    Message
                  </div>
                  <div className="p-3 rounded-lg bg-[var(--surface-elevated)]">
                    {selected.message}
                  </div>
                </div>
              </div>
              <a
                className="block text-[var(--primary)] hover:underline"
                href={"/alarms?tag=" + encodeURIComponent(selected.tag_name)}
              >
                View tag history
              </a>
              <LinkedCases
                key={`cases-${selected.event_id}`}
                eventId={selected.event_id}
              />
              <a
                className="block text-[var(--primary)] hover:underline"
                href={
                  "/predictions?tag=" +
                  encodeURIComponent(selected.tag_name) +
                  "&asset=" +
                  encodeURIComponent(selected.asset_id || "")
                }
              >
                Review recurrence
              </a>
              <button
                className="action"
                onClick={async () => {
                  await api.createIncident({
                    title: selected.tag_name + " alarm",
                    summary: selected.message || "",
                    asset_id: selected.asset_id || undefined,
                    severity: selected.priority || "MEDIUM",
                    event_ids: [selected.event_id],
                  });
                  location.href = "/incidents";
                }}
              >
                Create incident
              </button>
              <ActivationPanel
                key={`ack-${selected.event_id}`}
                eventId={selected.event_id}
                onChanged={() => {
                  loadEvents().catch(() => {});
                }}
              />
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
