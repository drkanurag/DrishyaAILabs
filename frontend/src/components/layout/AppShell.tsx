"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  ChevronLeft,
  ChevronRight,
  Cpu,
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
  User,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

const NAV_ITEMS = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/alarms", label: "Live Alarm Feed", icon: Radio },
  { href: "/floods", label: "Alarm Floods", icon: Activity },
  { href: "/bad-actors", label: "Bad Actors", icon: BarChart3 },
  { href: "/predictions", label: "Predictive Intelligence", icon: Cpu },
  { href: "/asset-graph", label: "Asset Graph", icon: GitBranch },
  { href: "/replay", label: "Incident Replay", icon: History },
  { href: "/copilot", label: "AI Copilot", icon: Bot },
  { href: "/reports", label: "Shift Reports", icon: FileText },
  { href: "/rationalization", label: "Alarm Rationalization", icon: SlidersHorizontal },
  { href: "/models", label: "Model Performance", icon: ShieldCheck },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const reduceMotion = useReducedMotion();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [cmdQuery, setCmdQuery] = useState("");
  const [role, setRole] = useState("engineer");

  useEffect(() => {
    const saved = localStorage.getItem("drishya_role");
    if (saved) setRole(saved);
  }, []);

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

  const handleRoleChange = (nextRole: string) => {
    setRole(nextRole);
    localStorage.setItem("drishya_role", nextRole);
  };

  const filteredNav = NAV_ITEMS.filter((item) =>
    item.label.toLowerCase().includes(cmdQuery.toLowerCase())
  );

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
                className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors ${
                  active
                    ? "bg-[rgba(24,215,203,0.12)] text-[var(--primary)] border border-[rgba(24,215,203,0.3)] font-medium"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--surface-elevated)]/60"
                }`}
              >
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
              SIMULATION ENVIRONMENT
            </div>
            <p className="text-[11px] text-[var(--text-secondary)] mt-1 leading-relaxed">
              Demonstrating synthetic &amp; replay plant data. Not connected to live DCS/PLC.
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
                <span className="text-sm font-bold text-[var(--primary)]">DRISHYA PLANT INTELLIGENCE</span>
                <button onClick={() => setMobileOpen(false)} aria-label="Close navigation">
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
        <header className="h-16 border-b border-[var(--border)] bg-[#08131F]/80 backdrop-blur-md px-4 lg:px-6 flex items-center justify-between gap-3 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-lg hover:bg-[var(--surface-elevated)]"
              aria-label="Open menu"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-xs font-medium">
              <span className="w-2 h-2 rounded-full bg-[var(--primary)]" />
              <span>SAGD Demo Plant</span>
            </div>
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[rgba(240,93,112,0.12)] border border-[rgba(240,93,112,0.35)] text-[11px] font-semibold text-[#F05D70]">
              <AlertTriangle className="w-3.5 h-3.5" />
              <span>SIMULATION DATA</span>
            </div>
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
              <select
                aria-label="Active role"
                value={role}
                onChange={(e) => handleRoleChange(e.target.value)}
                className="bg-transparent text-xs text-[var(--text-primary)] focus:outline-none cursor-pointer"
              >
                <option value="operator" className="bg-[#0D1B28]">Operator</option>
                <option value="engineer" className="bg-[#0D1B28]">Engineer</option>
                <option value="admin" className="bg-[#0D1B28]">Admin</option>
              </select>
            </div>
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
            onClick={() => setCmdOpen(false)}
            className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-start justify-center pt-24 px-4"
          >
            <motion.div
              initial={reduceMotion ? false : { opacity: 0, scale: 0.97, y: -8 }}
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
                  placeholder="Jump to module (e.g., Copilot, Floods, Graph, Replay)..."
                  className="w-full bg-transparent text-sm text-[var(--text-primary)] focus:outline-none"
                />
                <button onClick={() => setCmdOpen(false)} className="text-xs text-[var(--text-secondary)]">
                  ESC
                </button>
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
