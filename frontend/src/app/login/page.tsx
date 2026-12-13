"use client";

import { motion } from "motion/react";
import { Lock, ShieldCheck, User } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useAuthSite } from "@/context/AuthSiteContext";
import { api, ApiError } from "@/services/api";

export default function LoginPage() {
  const router = useRouter();
  const { refreshSession } = useAuthSite();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await api.login(username.trim(), password);
      await refreshSession();
      router.push("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        className="w-full max-w-md glass-card rounded-2xl p-8 space-y-6 glow-teal"
      >
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-xl bg-gradient-to-br from-[#18D7CB] to-[#36A9F5] flex items-center justify-center text-[#07111B] font-extrabold">
            DA
          </div>
          <div>
            <h1 className="text-lg font-bold tracking-wide text-[var(--primary)]">DRISHYA PLANT INTELLIGENCE</h1>
            <p className="text-xs text-[var(--text-secondary)]">Powered by Drishya AI Labs</p>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-lg px-3 py-2">
          <ShieldCheck className="w-4 h-4 shrink-0" />
          <span>HttpOnly JWT Session + Double-Submit CSRF + Site-Level RBAC</span>
        </div>

        {error && (
          <div className="text-xs text-rose-300 bg-rose-500/15 border border-rose-500/30 rounded-lg px-3 py-2">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-[var(--text-secondary)]" htmlFor="username">
              Username
            </label>
            <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[#08131F] border border-[var(--border)]">
              <User className="w-4 h-4 text-[var(--text-secondary)]" />
              <input
                id="username"
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="operator / engineer / admin"
                className="w-full bg-transparent text-sm outline-none"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-[var(--text-secondary)]" htmlFor="password">
              Password
            </label>
            <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-[#08131F] border border-[var(--border)]">
              <Lock className="w-4 h-4 text-[var(--text-secondary)]" />
              <input
                id="password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                className="w-full bg-transparent text-sm outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 rounded-lg bg-[var(--primary)] text-[#07111B] font-semibold text-sm hover:opacity-90 disabled:opacity-50"
          >
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>
      </motion.div>
    </div>
  );
}
