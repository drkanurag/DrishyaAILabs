"use client";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import {
  activate,
  api,
  ApiError,
  deactivate,
  environment as legacyEnv,
  hours as legacyHours,
  request,
  role as legacyRole,
  site as legacySite,
  type Profile,
} from "@/services/api";
import dynamic from "next/dynamic";
import { Activity } from "lucide-react";

const PlantTopologyScene = dynamic(
  () => import("@/components/ui/PlantTopologyScene"),
  {
    ssr: false,
    loading: () => <div aria-hidden="true" />,
  },
);

export type SessionContextValue = {
  user: Profile | null;
  siteId: string;
  role: string;
  environment: string;
  hours: number;
  change: (next: Profile | null, range?: number) => void;
};

const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (ctx) return ctx;
  return {
    user: null,
    siteId: legacySite,
    role: legacyRole,
    environment: legacyEnv,
    hours: legacyHours,
    change: () => {},
  };
}

export function SessionGate({
  children,
}: {
  children: (
    user: Profile,
    change: (next: Profile | null, range?: number) => void,
  ) => ReactNode;
}) {
  const [user, setUser] = useState<Profile | null>(null);
  const [range, setRange] = useState<number>(legacyHours);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [key, setKey] = useState(0);
  function change(next: Profile | null, nextRange?: number) {
    const resolvedRange = nextRange ?? range;
    if (next) {
      activate(next, resolvedRange);
      sessionStorage.setItem("plant", next.site_id);
      setRange(resolvedRange);
    } else {
      deactivate();
      sessionStorage.removeItem("plant");
    }
    setUser(next);
    setKey((k) => k + 1);
    setError("");
  }
  useEffect(() => {
    request<Profile>(
      "/api/v1/auth/me" +
        (sessionStorage.plant
          ? "?site_id=" + encodeURIComponent(sessionStorage.plant)
          : ""),
    )
      .then((u) => change(u))
      .catch((e) => {
        if (e.status !== 401) setError(e.message);
      })
      .finally(() => setBusy(false));
  }, []);
  useEffect(() => {
    if (!user) return;
    const expire = () => {
      change(null);
      setError("Session ended. Sign in again.");
    };
    const timer = setTimeout(
      expire,
      Math.max(1, user.expires * 1000 - Date.now()),
    );
    const fail = (e: Event) => {
      if ((e as CustomEvent<ApiError>).detail.status === 401) expire();
    };
    window.addEventListener("api-failure", fail);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("api-failure", fail);
    };
  }, [user]);
  if (user) {
    const activeEnv =
      user.sites.find((s) => s.site_id === user.site_id)?.environment || "";
    return (
      <SessionContext.Provider
        value={{
          user,
          siteId: user.site_id,
          role: user.role,
          environment: activeEnv,
          hours: range,
          change,
        }}
      >
        <div key={key}>{children(user, change)}</div>
      </SessionContext.Provider>
    );
  }
  return (
    <main className="login">
      <div className="login-layout">
      <form
        className="panel"
        onSubmit={async (e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          setBusy(true);
          setError("");
          try {
            await request("/api/v1/auth/csrf");
            change(
              (
                await api.login(
                  String(data.get("username")),
                  String(data.get("password")),
                )
              ).user,
            );
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="flex items-center gap-3 tracking-widest text-xs font-bold" style={{ color: "var(--primary)" }}>
          <Activity size={30} /> DRISHYA AI LABS
        </div>
        <h1 className="text-3xl font-semibold tracking-tight">
          Plant Intelligence
        </h1>
        <p>Sign in to your operations workspace.</p>
        <label>
          Username
          <input
            required
            className="field"
            name="username"
            autoComplete="username"
          />
        </label>
        <label>
          Password
          <input
            required
            className="field"
            type="password"
            name="password"
            autoComplete="current-password"
          />
        </label>
        {error && (
          <div role="alert" style={{ color: "var(--warning)" }}>
            {error}
          </div>
        )}
        <button className="action w-full" disabled={busy}>
          {busy ? "Checking session…" : "Sign in"}
        </button>
        <p>For access or a password reset, contact your site administrator.</p>
      </form>
      <div className="login-scene-slot">
        <PlantTopologyScene />
      </div>
      </div>
    </main>
  );
}
