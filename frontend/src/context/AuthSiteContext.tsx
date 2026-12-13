"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "@/services/api";
import type { SiteRecord, UserProfile } from "@/types/plant";

interface AuthSiteContextValue {
  user: UserProfile | null;
  authLoading: boolean;
  sites: SiteRecord[];
  activeSiteId: string;
  setActiveSiteId: (siteId: string) => void;
  unreadNotifications: number;
  refreshSession: () => Promise<void>;
  refreshNotifications: () => Promise<void>;
  logout: () => Promise<void>;
}

const AuthSiteContext = createContext<AuthSiteContextValue>({
  user: null,
  authLoading: true,
  sites: [],
  activeSiteId: "sagd-demo-01",
  setActiveSiteId: () => {},
  unreadNotifications: 0,
  refreshSession: async () => {},
  refreshNotifications: async () => {},
  logout: async () => {},
});

export function AuthSiteProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [sites, setSites] = useState<SiteRecord[]>([]);
  const [activeSiteId, setActiveSiteId] = useState("sagd-demo-01");
  const [unreadNotifications, setUnreadNotifications] = useState(0);

  const refreshNotifications = useCallback(async (siteIdOverride?: string) => {
    try {
      const targetSite = siteIdOverride || activeSiteId;
      const res = await api.getNotifications(targetSite);
      setUnreadNotifications(res.unread_count);
    } catch {
      setUnreadNotifications(0);
    }
  }, [activeSiteId]);

  const refreshSession = useCallback(async () => {
    setAuthLoading(true);
    try {
      const me = await api.me();
      setUser(me);
      const siteResp = await api.getSites();
      setSites(siteResp.items);
      const chosen =
        siteResp.items.find((s) => s.site_id === activeSiteId)?.site_id ||
        siteResp.items[0]?.site_id ||
        "sagd-demo-01";
      setActiveSiteId(chosen);
      await refreshNotifications(chosen);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setUser(null);
        setSites([]);
        setUnreadNotifications(0);
      }
    } finally {
      setAuthLoading(false);
    }
  }, [activeSiteId, refreshNotifications]);

  useEffect(() => {
    void refreshSession();
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
      setSites([]);
      setUnreadNotifications(0);
    }
  }, []);

  return (
    <AuthSiteContext.Provider
      value={{
        user,
        authLoading,
        sites,
        activeSiteId,
        setActiveSiteId: (sid: string) => {
          setActiveSiteId(sid);
          void refreshNotifications(sid);
        },
        unreadNotifications,
        refreshSession,
        refreshNotifications: () => refreshNotifications(),
        logout,
      }}
    >
      {children}
    </AuthSiteContext.Provider>
  );
}

export function useAuthSite() {
  return useContext(AuthSiteContext);
}
