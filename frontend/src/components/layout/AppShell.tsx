"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  Activity,
  BarChart3,
  Bell,
  Bot,
  Boxes,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Cpu,
  FileText,
  GitBranch,
  History,
  LayoutDashboard,
  LogIn,
  LogOut,
  Menu,
  Radio,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  User,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { EnvironmentBadge } from "@/components/ui/StateComponents";
import { useAuthSite } from "@/context/AuthSiteContext";

const NAV_ITEMS = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/alarms", label: "Live Alarms", icon: Radio },
  { href: "/floods", label: "Alarm Floods", icon: Activity },
  { href: "/bad-actors", label: "Bad Actors", icon: BarChart3 },
  { href: "/predictions", label: "Predictive Intelligence", icon: Cpu },
  { href: "/digital-twin", label: "Digital Twin", icon: Boxes },
  { href: "/asset-graph", label: "Asset Graph", icon: GitBranch },
  { href: "/replay", label: "Incident Replay", icon: History },
  { href: "/copilot", label: "AI Copilot", icon: Bot },
  { href: "/handover", label: "Shift Handover", icon: ClipboardCheck },
  { href: "/reports", label: "Reports", icon: FileText },
  { href: "/rationalization", label: "Alarm Rationalization", icon: SlidersHorizontal },
  { href: "/models", label: "Model Performance", icon: ShieldCheck },
  { href: "/notifications", label: "Notifications", icon: Bell },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const reduceMotion = useReducedMotion();
  const { user, sites, activeSiteId, setActiveSiteId, unreadNotifications, logout } = useAuthSite();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [cmdQuery, setCmdQuery] = useState("");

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

  if (pathname === "/login") {
    return <div className="min-h-screen bg-[var(--background)] text-[var(--text-primary)] ambient-bg">{children}</div>;
  }

  const activeSite = sites.find((s) => s.site_id === activeSiteId);
  const filteredNav = NAV_ITEMS.filter((item) => item.label.toLowerCase().includes(cmdQuery.toLowerCase()));

  const handleLogout = async () => {
    await logout();
    router.push("/login");
  };

  return (
    <div className="min-h-screen flex bg-[var(--background)] text-[var(--text-primary)] ambient-bg">
      {/* Desktop Sidebar */}
      <motion.aside
        animate={{ width: collapsed ? 76 : 256 }}
        transition={reduceMotion ? { duration: 0 } : { duration: 0.22, ease: "easeOut" }}
        className="hidden lg:flex flex-col border-r border-[var(--border)] bg-[#08131F]/95 backdrop-blur-md shrink-0 sticky top-0 h-screen z-30"
      >
        <div className="h-16 px-4 flex items-center justify-between border-b border-[var(--border)]">
          <Link href="/" className="flex items-center gap-2.5 overflow-hidden">
            <div className="h-9 w-9 rounded-lg bg-gradient-to-br from-[#18D7CB] to-[#36A9F5] flex items-center justify-center text-[#07111B] font-extrabold text-sm shrink-0">
              DA
            </div>
            {!collapsed && (
              <div className="leading-tight truncate">
                <div className="text-xs font-bold tracking-wider text-[var(--primary)]">DRISHYA AI LABS</div>
                <div className="text-[11px] text-[var(--text-secondary)]">Plant Intelligence</div>
              </div>
            )}
          </Link>
          <button
            onClick={() => setCollapsed((c) => !c)}
            aria-label="Toggle sidebar"
            className="p-1.5 rounded-lg hover:bg-[var(--surface-elevated)] text-[var(--text-secondary)]"
          >
            {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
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
                className={`flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-sm transition-colors ${
                  active
                    ? "bg-[var(--primary)]/15 text-[var(--primary)] border border-[var(--primary)]/30 font-medium"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--surface-elevated)]"
                }`}
              >
                <span className="flex items-center gap-3 min-w-0">
                  <Icon className="w-4 h-4 shrink-0" />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </span>
                {!collapsed && item.href === "/notifications" && unreadNotifications > 0 ? (
                  <span className="px-1.5 py-0.5 text-[10px] rounded-full bg-rose-500/20 text-rose-300 font-semibold">
                    {unreadNotifications}
                  </span>
                ) : null}
              </Link>
            );
          })}
        </nav>

        {!collapsed && (
          <div className="p-3 border-t border-[var(--border)] text-[11px] text-[var(--text-secondary)] space-y-1">
            <div className="font-semibold text-[var(--text-primary)]">Drishya Platform v3.0</div>
            <div>SQLAlchemy + RBAC + Grounded RAG</div>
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
            className="fixed inset-0 z-50 lg:hidden bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          >
            <motion.aside
              initial={{ x: -260 }}
              animate={{ x: 0 }}
              exit={{ x: -260 }}
              onClick={(e) => e.stopPropagation()}
              className="w-64 h-full bg-[#08131F] border-r border-[var(--border)] p-4 flex flex-col"
            >
              <div className="flex items-center justify-between mb-4">
                <span className="text-sm font-bold text-[var(--primary)]">DRISHYA AI LABS</span>
                <button onClick={() => setMobileOpen(false)} aria-label="Close drawer">
                  <X className="w-5 h-5" />
                </button>
              </div>
              <nav className="flex-1 overflow-y-auto space-y-1">
                {NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const active = pathname === item.href;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className={`flex items-center gap-3 px-3 py-2 rounded-lg text-sm ${
                        active ? "bg-[var(--primary)]/15 text-[var(--primary)]" : "text-[var(--text-secondary)]"
                      }`}
                    >
                      <Icon className="w-4 h-4" />
                      <span>{item.label}</span>
                    </Link>
                  );
                })}
              </nav>
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 border-b border-[var(--border)] bg-[#08131F]/80 backdrop-blur-md px-4 lg:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-lg hover:bg-[var(--surface-elevated)]"
              aria-label="Open menu"
            >
              <Menu className="w-5 h-5" />
            </button>

            <select
              aria-label="Select plant site"
              value={activeSiteId}
              onChange={(e) => setActiveSiteId(e.target.value)}
              className="bg-[var(--surface-elevated)] border border-[var(--border)] rounded-lg px-3 py-1.5 text-xs font-medium max-w-[240px]"
            >
              {sites.length ? (
                sites.map((s) => (
                  <option key={s.site_id} value={s.site_id}>
                    {s.name} ({s.site_id})
                  </option>
                ))
              ) : (
                <option value="sagd-demo-01">SAGD Demo Plant (sagd-demo-01)</option>
              )}
            </select>

            <EnvironmentBadge environment={activeSite?.environment || "SIMULATION"} />
          </div>

          <div className="flex items-center gap-2.5">
            <button
              onClick={() => setCmdOpen(true)}
              className="hidden sm:inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--surface-elevated)] border border-[var(--border)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <Search className="w-3.5 h-3.5" />
              <span>Command</span>
              <kbd className="text-[10px] px-1.5 py-0.5 rounded bg-black/30">Ctrl+K</kbd>
            </button>

            <Link
              href="/notifications"
              className="relative p-2 rounded-lg hover:bg-[var(--surface-elevated)] text-[var(--text-secondary)]"
              aria-label="Notifications"
            >
              <Bell className="w-4 h-4" />
              {unreadNotifications > 0 ? (
                <span className="absolute -top-0.5 -right-0.5 h-4 min-w-[16px] px-1 rounded-full bg-rose-500 text-white text-[10px] flex items-center justify-center font-bold">
                  {unreadNotifications}
                </span>
              ) : null}
            </Link>

            {user ? (
              <div className="flex items-center gap-2 pl-2 border-l border-[var(--border)]">
                <div className="hidden md:flex items-center gap-1.5 text-xs">
                  <User className="w-3.5 h-3.5 text-[var(--primary)]" />
                  <span className="font-medium">{user.username}</span>
                  <span className="px-1.5 py-0.5 rounded bg-[var(--primary)]/15 text-[var(--primary)] text-[10px] uppercase font-semibold">
                    {user.role}
                  </span>
                </div>
                <button
                  onClick={handleLogout}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-xs hover:bg-[var(--surface-elevated)]"
                  title="Sign out"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Logout</span>
                </button>
              </div>
            ) : (
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[var(--primary)] text-[#07111B] text-xs font-semibold hover:opacity-90"
              >
                <LogIn className="w-3.5 h-3.5" />
                Sign In
              </Link>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">{children}</main>
      </div>

      {/* Command Palette */}
      <AnimatePresence>
        {cmdOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-start justify-center pt-24 px-4"
            onClick={() => setCmdOpen(false)}
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-lg glass-card rounded-xl overflow-hidden"
            >
              <div className="flex items-center gap-2 px-4 py-3 border-b border-[var(--border)]">
                <Search className="w-4 h-4 text-[var(--text-secondary)]" />
                <input
                  autoFocus
                  value={cmdQuery}
                  onChange={(e) => setCmdQuery(e.target.value)}
                  placeholder="Jump to module..."
                  className="w-full bg-transparent text-sm outline-none"
                />
              </div>
              <div className="max-h-72 overflow-y-auto p-2 space-y-1">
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
                      className="w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm text-left hover:bg-[var(--surface-elevated)]"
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
