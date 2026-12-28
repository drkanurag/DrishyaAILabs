"use client";

import { AnimatePresence, MotionConfig, motion, useReducedMotion } from "motion/react";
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
import { useEffect, useState, type ReactNode } from "react";

import { Bell, Boxes, ClipboardList, CalendarCheck } from "lucide-react";
import {
  api,
  ApiError,
  post,
  request,
  scoped,
  site,
  environment,
  hours,
  type Profile,
} from "@/services/api";
import { MOTION_EASE } from "@/animations/variants";
import { SessionGate } from "./SessionGate";
const NAV_ITEMS = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/historical", label: "Historical Data", icon: TrendingUp },
  { href: "/case-study", label: "Case Study", icon: BookOpen },
  { href: "/alarms", label: "Live Alarm Feed", icon: Radio },
  { href: "/floods", label: "Alarm Floods", icon: Activity },
  { href: "/bad-actors", label: "Bad Actors", icon: BarChart3 },
  { href: "/predictions", label: "Predictive Intelligence", icon: Cpu },
  { href: "/twin", label: "Digital Twin", icon: Boxes },
  { href: "/asset-graph", label: "Asset Graph", icon: GitBranch },
  { href: "/incidents", label: "Investigations", icon: ClipboardList },
  { href: "/replay", label: "Incident Replay", icon: History },
  { href: "/copilot", label: "AI Copilot", icon: Bot },
  { href: "/handover", label: "Shift Handover", icon: CalendarCheck },
  { href: "/reports", label: "Shift Reports", icon: FileText },
  {
    href: "/rationalization",
    label: "Alarm Rationalization",
    icon: SlidersHorizontal,
  },
  { href: "/models", label: "Model Performance", icon: ShieldCheck },
  { href: "/notifications", label: "Notifications", icon: Bell },
  { href: "/data-health", label: "Data Health", icon: Database },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  useEffect(() => {
    try {
      const saved = localStorage.getItem("drishya-theme");
      if (saved === "light") {
        setTheme("light");
        document.documentElement.dataset.theme = "light";
      }
    } catch {}
  }, []);
  const changeTheme = (next: "dark" | "light") => {
    setTheme(next);
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("drishya-theme", next);
    } catch {}
  };
  return (
    <MotionConfig reducedMotion="user">
      <SessionGate>
        {(user, change) => (
          <Shell user={user} change={change} theme={theme} changeTheme={changeTheme}>
            {children}
          </Shell>
        )}
      </SessionGate>
    </MotionConfig>
  );
}
function Shell({
  children,
  user,
  change,
  theme,
  changeTheme,
}: {
  children: ReactNode;
  user: Profile;
  change: (user: Profile | null, range?: number) => void;
  theme: "dark" | "light";
  changeTheme: (next: "dark" | "light") => void;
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
  const [cmdLoading, setCmdLoading] = useState(false);
  const [cmdError, setCmdError] = useState("");
  const [cmdRetry, setCmdRetry] = useState(0);
  const [error, setError] = useState("");
  const [stream, setStream] = useState("Connecting");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    setError("");
    const es = new EventSource(scoped("/api/v1/events/stream"), {
      withCredentials: true,
    });
    es.addEventListener("connected", () => {
      setStream("Connected");
      window.dispatchEvent(new Event("alarm-update"));
    });
    let timer: ReturnType<typeof setTimeout> | undefined;
    es.addEventListener("alarm_event", () => {
      if (!timer)
        timer = setTimeout(() => {
          timer = undefined;
          window.dispatchEvent(new Event("alarm-update"));
        }, 1500);
    });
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
    setCmdError("");
    const q = cmdQuery.trim();
    if (!cmdOpen || q.length < 2) {
      setCmdLoading(false);
      return;
    }
    const controller = new AbortController();
    let valid = true;
    setCmdLoading(true);
    const timer = setTimeout(() => {
      request<{ items: typeof results }>(
        `/api/v1/search?q=${encodeURIComponent(q)}&site_id=${encodeURIComponent(user.site_id)}`,
        { signal: controller.signal, suppressGlobalError: true },
      )
        .then((r) => {
          if (valid) {
            setResults(r.items);
            setCmdError("");
          }
        })
        .catch((err: unknown) => {
          if (valid && !controller.signal.aborted) {
            setResults([]);
            setCmdError(err instanceof Error ? err.message : "Search failed");
          }
        })
        .finally(() => {
          if (valid && !controller.signal.aborted) setCmdLoading(false);
        });
    }, 250);
    return () => {
      valid = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [cmdQuery, cmdOpen, cmdRetry, user.site_id]);
  const filteredNav = NAV_ITEMS.filter((item) =>
    item.label.toLowerCase().includes(cmdQuery.toLowerCase()),
  );

  return (
    <div className="min-h-screen min-w-0 flex bg-[var(--background)] text-[var(--text-primary)] ambient-bg">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-lg focus:bg-[var(--surface)] focus:px-4 focus:py-2 focus:text-[var(--text-primary)] focus:outline focus:outline-2 focus:outline-[var(--primary)]">Skip to main content</a>
      {/* Desktop Sidebar */}
      <motion.aside
        animate={{ width: collapsed ? 76 : 256 }}
        transition={
          reduceMotion ? { duration: 0 } : { duration: 0.22, ease: "easeOut" }
        }
        className="hidden lg:flex flex-col border-r border-[var(--border)] bg-[var(--shell)] backdrop-blur-md shrink-0 sticky top-0 h-screen z-30"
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

        <nav className="flex-1 overflow-y-auto py-3 px-2.5 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                title={item.label}
                aria-label={item.label}
                aria-current={active ? "page" : undefined}
                className={`sidebar-nav-link flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors ${
                  active
                    ? "text-[var(--primary)] font-medium"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--surface-elevated)]/60"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="sidebar-active-pill"
                    aria-hidden="true"
                    className="sidebar-active-pill"
                    transition={
                      reduceMotion
                        ? { duration: 0 }
                        : { type: "spring", stiffness: 420, damping: 36 }
                    }
                  />
                )}
                <Icon className="w-4 h-4 shrink-0" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </Link>
            );
          })}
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
            <div className="w-72 bg-[var(--shell)] h-full border-r border-[var(--border)] p-4 flex flex-col">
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
              <nav className="flex-1 overflow-y-auto py-3 space-y-1">
                {NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const active = pathname === item.href;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      title={item.label}
                      aria-label={item.label}
                      aria-current={active ? "page" : undefined}
                      onClick={() => setMobileOpen(false)}
                      className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm ${
                        active
                          ? "bg-[var(--primary-soft)] text-[var(--primary)] font-medium"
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
        <header className="min-h-16 py-2 flex-wrap border-b border-[var(--border)] bg-[var(--shell)] backdrop-blur-md px-4 lg:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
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
              onChange={async (e) =>
                change(
                  await request<Profile>(
                    "/api/v1/auth/me?site_id=" +
                      encodeURIComponent(e.target.value),
                  ),
                )
              }
            >
              {user.sites.map((s) => (
                <option key={s.site_id} value={s.site_id}>
                  {s.name}
                </option>
              ))}
            </select>
            <span className="text-xs text-[var(--warning)]">{environment}</span>
            <span className="text-xs hidden xl:block">
              Event stream &middot; {stream}
            </span>
            <select
              aria-label="Time range"
              className="field"
              value={hours}
              onChange={(e) => change(user, Number(e.target.value))}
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
            <select
              aria-label="Color theme"
              className="field"
              value={theme}
              onChange={(event) =>
                changeTheme(event.target.value as "dark" | "light")
              }
            >
              <option value="dark">Dark</option>
              <option value="light">Light</option>
            </select>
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

        <main id="main-content" tabIndex={-1} className="scroll-mt-32 min-w-0 flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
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
              initial={reduceMotion ? false : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={
                reduceMotion
                  ? { duration: 0 }
                  : { duration: 0.2, ease: MOTION_EASE }
              }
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
                {cmdQuery.trim().length >= 2 && cmdLoading ? (
                  <p className="px-3 py-2 text-xs text-[var(--text-secondary)]">
                    Searching plant records…
                  </p>
                ) : null}
                {cmdQuery.trim().length >= 2 && !cmdLoading && cmdError ? (
                  <div
                    role="alert"
                    className="px-3 py-2 text-xs text-[#F05D70] flex items-center justify-between gap-2"
                  >
                    <span>Search failed: {cmdError}</span>
                    <button
                      type="button"
                      onClick={() => setCmdRetry((n) => n + 1)}
                      className="px-2 py-1 rounded border border-[var(--border)] text-[var(--text-primary)]"
                    >
                      Retry
                    </button>
                  </div>
                ) : null}
                {cmdQuery.trim().length >= 2 &&
                !cmdLoading &&
                !cmdError &&
                results.length === 0 &&
                filteredNav.length === 0 ? (
                  <p className="px-3 py-2 text-xs text-[var(--text-secondary)]">
                    No results found for “{cmdQuery.trim()}”.
                  </p>
                ) : null}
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
