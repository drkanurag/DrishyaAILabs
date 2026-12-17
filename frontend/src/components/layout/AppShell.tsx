"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  Bot,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Database,
  FileText,
  FlaskConical,
  GitBranch,
  History,
  LayoutDashboard,
  LifeBuoy,
  Menu,
  Radio,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  TrendingUp,
  User,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { Bell, Boxes, ClipboardList, CalendarCheck } from "lucide-react";
import {
  api,
  ApiError,
  post,
  request,
  scoped,
  site,
  environment,
  role,
  hours,
  type Profile,
} from "@/services/api";
import { SessionGate } from "./SessionGate";
type NavItem = {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
  roles?: string[];
};
const NAV_GROUPS: { title: string; roles?: string[]; items: NavItem[] }[] = [
  {
    title: "My Workspace",
    items: [{ href: "/", label: "My Workspace", icon: LayoutDashboard }],
  },
  {
    title: "Operate",
    items: [
      { href: "/alarms", label: "Alarm Centre", icon: Radio },
      { href: "/floods", label: "Alarm Floods", icon: Activity },
      { href: "/handover", label: "Shift Handover", icon: CalendarCheck },
      { href: "/notifications", label: "Notifications", icon: Bell },
    ],
  },
  {
    title: "Investigate",
    items: [
      { href: "/incidents", label: "Incidents", icon: ClipboardList },
      { href: "/equipment", label: "Equipment", icon: Boxes },
      { href: "/replay", label: "Incident Replay", icon: History },
      { href: "/copilot", label: "Plant Assistant", icon: Bot },
    ],
  },
  {
    title: "Engineering",
    roles: ["engineer", "supervisor", "admin"],
    items: [
      { href: "/historical", label: "Historical Analytics", icon: TrendingUp },
      { href: "/case-study", label: "Case Study", icon: BookOpen },
      { href: "/bad-actors", label: "Repeated Alarms", icon: BarChart3 },
      { href: "/predictions", label: "Predictive Intelligence", icon: Cpu },
      { href: "/twin", label: "Digital Twin", icon: Boxes },
      { href: "/asset-graph", label: "Asset Graph", icon: GitBranch },
      {
        href: "/rationalization",
        label: "Alarm Rationalization",
        icon: SlidersHorizontal,
      },
      { href: "/models", label: "Model Performance", icon: ShieldCheck },
      { href: "/reports", label: "Shift Reports", icon: FileText },
    ],
  },
  {
    title: "Administration",
    roles: ["engineer", "supervisor", "admin"],
    items: [
      { href: "/data-health", label: "Data Health", icon: Database },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
  {
    title: "Support",
    items: [{ href: "/help", label: "Help and Guide", icon: LifeBuoy }],
  },
];

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <SessionGate>
      {(user, change) => (
        <Shell user={user} change={change}>
          {children}
        </Shell>
      )}
    </SessionGate>
  );
}
function Shell({
  children,
  user,
  change,
}: {
  children: ReactNode;
  user: Profile;
  change: (user: Profile | null, range?: number) => void;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const reduceMotion = useReducedMotion();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [results, setResults] = useState<
    { kind: string; label: string; key_value: string }[]
  >([]);
  const [cmdQuery, setCmdQuery] = useState("");
  const [error, setError] = useState("");
  const [stream, setStream] = useState("Connecting");
  const [lastSync, setLastSync] = useState("");
  const [retry, setRetry] = useState(0);
  const plantRequest = useRef<AbortController | null>(null);
  const [pendingPlant, setPendingPlant] = useState<string | null>(null);
  useEffect(() => () => plantRequest.current?.abort(), []);

  async function selectPlant(siteId: string) {
    plantRequest.current?.abort();
    if (siteId === user.site_id) {
      plantRequest.current = null;
      setPendingPlant(null);
      setError("");
      return;
    }
    const controller = new AbortController();
    plantRequest.current = controller;
    setPendingPlant(siteId);
    setError("");
    try {
      const next = await request<Profile>(
        "/api/v1/auth/me?site_id=" + encodeURIComponent(siteId),
        { signal: controller.signal },
      );
      if (plantRequest.current === controller && !controller.signal.aborted)
        change(next);
    } catch {
      // Current errors are surfaced by the request's api-failure event.
      // Cancelled and superseded requests never update the active profile.
    } finally {
      if (plantRequest.current === controller && !controller.signal.aborted) {
        plantRequest.current = null;
        setPendingPlant(null);
      }
    }
  }

  useEffect(() => {
    setError("");
    const es = new EventSource(scoped("/api/v1/events/stream"), {
      withCredentials: true,
    });
    let timer: ReturnType<typeof setTimeout> | undefined;
    const batchRefresh = () => {
      if (timer !== undefined) return;
      timer = setTimeout(() => {
        timer = undefined;
        setLastSync(new Date().toISOString());
        window.dispatchEvent(new Event("alarm-update"));
      }, 1500);
    };
    es.addEventListener("connected", () => {
      setStream("Connected");
      batchRefresh();
    });
    es.addEventListener("alarm_event", batchRefresh);
    es.onerror = () => setStream("Reconnecting");
    const fail = (e: Event) => {
      const err = (e as CustomEvent<ApiError>).detail;
      if (err.status !== 401) setError(err.message);
    };
    window.addEventListener("api-failure", fail);
    return () => {
      clearTimeout(timer);
      es.close();
      window.removeEventListener("api-failure", fail);
    };
  }, [user.site_id]);
  useEffect(() => setError(""), [pathname]);
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
      } else if (e.key === "Escape") {
        setCmdOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    setResults([]);
    if (!cmdOpen || cmdQuery.trim().length < 2) return;
    let valid = true;
    const timer = setTimeout(() => {
      request<{ items: typeof results }>(
        "/api/v1/search?q=" + encodeURIComponent(cmdQuery.trim()),
      )
        .then((r) => {
          if (valid) setResults(r.items);
        })
        .catch(() => {});
    }, 250);
    return () => {
      valid = false;
      clearTimeout(timer);
    };
  }, [cmdQuery, cmdOpen]);
  const visibleGroups = NAV_GROUPS.filter(
    (group) => !group.roles || group.roles.includes(role),
  ).map((group) => ({
    ...group,
    items: group.items.filter(
      (item) => !item.roles || item.roles.includes(role),
    ),
  }));
  const orderedNav = visibleGroups.flatMap((group) => group.items);
  const filteredNav = orderedNav.filter((item) =>
    item.label.toLowerCase().includes(cmdQuery.toLowerCase()),
  );

  return (
    <div className="min-h-screen min-w-0 flex bg-[var(--background)] text-[var(--text-primary)] ambient-bg">
      {/* Desktop Sidebar */}
      <motion.aside
        animate={{ width: collapsed ? 76 : 256 }}
        transition={
          reduceMotion ? { duration: 0 } : { duration: 0.22, ease: "easeOut" }
        }
        className="hidden lg:flex flex-col border-r border-[var(--border)] bg-[#08131F]/95 backdrop-blur-md shrink-0 sticky top-0 h-screen z-30"
      >
        <div className="h-16 px-4 flex items-center justify-between border-b border-[var(--border)]">
          <Link href="/" className="flex items-center gap-2.5 overflow-hidden">
            <div className="h-9 w-9 rounded-lg bg-gradient-to-br from-[#18D7CB] to-[#36A9F5] flex items-center justify-center text-[#07111B] font-extrabold text-sm shrink-0">
              DA
            </div>
            {!collapsed && (
              <div className="leading-tight truncate">
                <div className="text-xs font-bold tracking-wider text-[var(--primary)]">
                  DRISHYA AI LABS
                </div>
                <div className="text-[11px] text-[var(--text-secondary)]">
                  Plant Intelligence
                </div>
              </div>
            )}
          </Link>
          <button
            onClick={() => setCollapsed((c) => !c)}
            aria-label="Toggle sidebar"
            className="p-1.5 rounded-lg hover:bg-[var(--surface-elevated)] text-[var(--text-secondary)]"
          >
            {collapsed ? (
              <ChevronRight className="w-4 h-4" />
            ) : (
              <ChevronLeft className="w-4 h-4" />
            )}
          </button>
        </div>

        <nav
          aria-label="Main navigation"
          className="flex-1 overflow-y-auto py-3 px-2.5 space-y-3"
        >
          {visibleGroups.map((group) => (
            <div key={group.title}>
              {!collapsed && (
                <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                  {group.title}
                </div>
              )}
              <div className="space-y-1">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const active = pathname === item.href;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      title={item.label}
                      aria-label={item.label}
                      className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors ${
                        active
                          ? "bg-[rgba(24,215,203,0.12)] text-[var(--primary)] border border-[rgba(24,215,203,0.3)] font-medium"
                          : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--surface-elevated)]/60"
                      }`}
                    >
                      <Icon className="w-4 h-4 shrink-0" />
                      {!collapsed && (
                        <span className="truncate">{item.label}</span>
                      )}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {!collapsed && (
          <div className="p-3 m-3 rounded-xl border border-[rgba(255,181,71,0.3)] bg-[rgba(255,181,71,0.08)]">
            <div className="flex items-center gap-2 text-xs font-semibold text-[var(--warning)]">
              <FlaskConical className="w-3.5 h-3.5" />
              {environment}
            </div>
            <p className="text-[11px] text-[var(--text-secondary)] mt-1 leading-relaxed">
              {environment === "SIMULATION"
                ? "Synthetic replay · No plant connection"
                : "Read-only analysis · Check adapters in Settings"}
            </p>
          </div>
        )}
      </motion.aside>

      {/* Mobile Drawer */}
      <AnimatePresence>
        {mobileOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 bg-black/70 lg:hidden flex"
          >
            <div className="w-72 bg-[#08131F] h-full border-r border-[var(--border)] p-4 flex flex-col">
              <div className="flex items-center justify-between pb-4 border-b border-[var(--border)]">
                <span className="text-sm font-bold text-[var(--primary)]">
                  DRISHYA PLANT INTELLIGENCE
                </span>
                <button
                  onClick={() => setMobileOpen(false)}
                  aria-label="Close navigation"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
              <nav
                aria-label="Main navigation"
                className="flex-1 overflow-y-auto py-3 space-y-1"
              >
                {orderedNav.map((item) => {
                  const Icon = item.icon;
                  const active = pathname === item.href;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      title={item.label}
                      aria-label={item.label}
                      onClick={() => setMobileOpen(false)}
                      className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm ${
                        active
                          ? "bg-[rgba(24,215,203,0.12)] text-[var(--primary)] font-medium"
                          : "text-[var(--text-secondary)]"
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                      <span>{item.label}</span>
                    </Link>
                  );
                })}
              </nav>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Topbar */}
        <header className="min-h-16 py-2 flex-wrap border-b border-[var(--border)] bg-[#08131F]/80 backdrop-blur-md px-4 lg:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-lg hover:bg-[var(--surface-elevated)]"
              aria-label="Open menu"
            >
              <Menu className="w-5 h-5" />
            </button>
            <select
              aria-label="Plant"
              className="field max-w-40"
              value={site}
              onChange={(e) => void selectPlant(e.target.value)}
            >
              {user.sites.map((s) => (
                <option key={s.site_id} value={s.site_id}>
                  {s.name}
                </option>
              ))}
            </select>
            {pendingPlant && <span role="status">Switching plant…</span>}
            <span className="text-xs text-amber-300">{environment}</span>
            <span
              data-testid="connection-status"
              className="text-xs hidden xl:block"
              title={
                lastSync
                  ? "Last data received at " +
                    new Date(lastSync).toLocaleTimeString()
                  : "Waiting for the first update"
              }
            >
              {stream === "Connected" ? "Live" : stream}
              {lastSync
                ? " \u00b7 " + new Date(lastSync).toLocaleTimeString()
                : ""}
            </span>
            <select
              aria-label="Time range"
              className="field"
              value={hours}
              disabled={pendingPlant !== null}
              onChange={(e) => {
                if (!plantRequest.current) change(user, Number(e.target.value));
              }}
            >
              {[8, 24, 48, 72].map((h) => (
                <option key={h} value={h}>
                  {h}h
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              onClick={() => setCmdOpen(true)}
              className="hidden md:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <Search className="w-3.5 h-3.5" />
              <span>Search or jump to module...</span>
              <kbd className="px-1.5 py-0.5 text-[10px] rounded bg-[var(--surface-elevated)] border border-[var(--border)]">
                Ctrl K
              </kbd>
            </button>

            <div className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs">
              <User className="w-3.5 h-3.5 text-[var(--primary)]" />
              <Link href="/settings">
                {user.username} · {user.role}
              </Link>
              <Link href="/notifications" aria-label="Notifications">
                <Bell size={15} />
              </Link>
              <button
                onClick={async () => {
                  await post("auth/logout");
                  change(null);
                }}
              >
                Sign out
              </button>
            </div>
          </div>
        </header>

        <main className="min-w-0 flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
          {stream !== "Connected" ? (
            <section
              role="status"
              className="mb-4 rounded-lg border border-[rgba(255,181,71,0.4)] bg-[rgba(255,181,71,0.10)] px-3 py-2 text-xs text-[#FFB547]"
            >
              Connection to the event stream is {stream.toLowerCase()}. Showing
              the last data received at{" "}
              {lastSync
                ? new Date(lastSync).toLocaleTimeString()
                : "an earlier session"}
              . New alarms may not be visible. Data stays read-only until the
              connection returns.
            </section>
          ) : null}
          {error ? (
            <section role="alert" className="panel">
              <h2>Data unavailable</h2>
              <p>{error}</p>
              <button
                className="action"
                onClick={() => {
                  setError("");
                  setRetry(retry + 1);
                }}
              >
                Retry
              </button>
            </section>
          ) : (
            <motion.div
              key={pathname + retry}
              initial={reduceMotion ? false : { opacity: 0, y: 5 }}
              animate={{ opacity: 1, y: 0 }}
            >
              {children}
            </motion.div>
          )}
        </main>
      </div>

      {/* Command Palette */}
      <AnimatePresence>
        {cmdOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setCmdOpen(false)}
            className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-start justify-center pt-24 px-4"
          >
            <motion.div
              initial={
                reduceMotion ? false : { opacity: 0, scale: 0.97, y: -8 }
              }
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.97 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-lg glass-card rounded-2xl overflow-hidden"
            >
              <div className="flex items-center gap-3 px-4 py-3 border-b border-[var(--border)]">
                <Search className="w-4 h-4 text-[var(--primary)]" />
                <input
                  autoFocus
                  value={cmdQuery}
                  onChange={(e) => setCmdQuery(e.target.value)}
                  placeholder="Search modules, equipment, tags and incidents"
                  className="w-full bg-transparent text-sm text-[var(--text-primary)] focus:outline-none"
                />
                <button
                  onClick={() => setCmdOpen(false)}
                  className="text-xs text-[var(--text-secondary)]"
                >
                  ESC
                </button>
              </div>
              <div className="max-h-72 overflow-y-auto p-2 space-y-1">
                {results.map((r) => (
                  <button
                    key={r.kind + r.key_value}
                    className="block w-full text-left rounded-lg px-3 py-2 hover:bg-[var(--surface-elevated)] text-sm"
                    onClick={() => {
                      const path =
                        r.kind === "equipment"
                          ? "/alarms?asset="
                          : r.kind === "tag"
                            ? "/alarms?tag="
                            : "/incidents?id=";
                      location.assign(path + encodeURIComponent(r.key_value));
                    }}
                  >
                    <span className="text-teal-300 mr-3">{r.kind}</span>
                    {r.label}
                  </button>
                ))}
                {filteredNav.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.href}
                      onClick={() => {
                        router.push(item.href);
                        setCmdOpen(false);
                        setCmdQuery("");
                      }}
                      className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-left hover:bg-[var(--surface-elevated)] text-[var(--text-primary)]"
                    >
                      <Icon className="w-4 h-4 text-[var(--primary)]" />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
