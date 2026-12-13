"use client";

import { Lock, Plug, Settings as SettingsIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api, site, role, profile, post, request } from "@/services/api";

import { Facts } from "@/components/ui/Workspace";
function Management() {
  const [health, setHealth] = useState<Record<string, unknown>>({});
  const [users, setUsers] = useState<
    { username: string; role: string; is_active: number }[]
  >([]);
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (role !== "operator")
      Promise.all([
        request<Record<string, unknown>>("/api/v1/system"),
        request("/api/v1/policies"),
      ])
        .then(([h, p]) => setHealth({ ...h, policies: p }))
        .catch(() => {});
    if (role === "admin")
      request<{ items: typeof users }>("/api/v1/auth/users")
        .then((r) => setUsers(r.items))
        .catch(() => {});
  }, []);
  const submit =
    (path: string) => async (e: React.FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      const f = e.currentTarget;
      const data: Record<string, unknown> = Object.fromEntries(new FormData(f));
      if (path === "auth/users") {
        data.active = data.active === "active";
        if (!data.password) delete data.password;
      }
      if (!confirm("Save these changes?")) return;
      if (path === "auth/review-policy")
        data.engineer_review = data.engineer_review === "yes";
      try {
        await post(path, data);
      } catch (error) {
        setMessage((error as Error).message);
        return;
      }
      f.reset();
      setMessage("Saved");
      if (path !== "documents") location.reload();
    };
  return (
    <div className="space-y-4">
      <section className="panel">
        <h2>Change password</h2>
        <form
          className="flex gap-2 flex-wrap"
          onSubmit={submit("auth/password")}
        >
          <input
            className="field"
            type="password"
            name="current_password"
            placeholder="Current password"
            required
          />
          <input
            className="field"
            type="password"
            name="password"
            minLength={12}
            placeholder="New password · 12+ characters"
            required
          />
          <button className="action">Save and sign out</button>
        </form>
      </section>
      {role !== "operator" && (
        <section className="panel">
          <h2>Application health</h2>
          <Facts items={health} />
        </section>
      )}
      {role === "admin" && (
        <section className="panel space-y-4">
          <h2>Site administration</h2>
          <details>
            <summary>Independent proposal review</summary>
            <form
              className="flex gap-3 flex-wrap"
              onSubmit={submit("auth/review-policy")}
            >
              <select
                aria-label="Eligible reviewers"
                className="field"
                name="engineer_review"
                defaultValue={profile.engineer_review ? "yes" : "no"}
              >
                <option value="no">Administrators only</option>
                <option value="yes">Engineers and administrators</option>
              </select>
              <button className="action">Save review policy</button>
            </form>
          </details>
          {profile.sites.some(
            (s) => s.role === "admin" && s.site_id !== site,
          ) && (
            <details>
              <summary>Manage access to another plant</summary>
              <p>
                Choose a member of this plant. Changing access signs the member
                out of all sessions.
              </p>
              <form
                className="flex gap-3 flex-wrap"
                onSubmit={submit("auth/membership")}
              >
                <select
                  required
                  className="field"
                  aria-label="Member"
                  name="username"
                >
                  {users
                    .filter((u) => u.username !== profile.username)
                    .map((u) => (
                      <option key={u.username}>{u.username}</option>
                    ))}
                </select>
                <select
                  required
                  className="field"
                  aria-label="Target plant"
                  name="target_site"
                >
                  {profile.sites
                    .filter((s) => s.site_id !== site && s.role === "admin")
                    .map((s) => (
                      <option value={s.site_id} key={s.site_id}>
                        {s.name}
                      </option>
                    ))}
                </select>
                <select className="field" aria-label="Target role" name="role">
                  {["operator", "engineer", "admin", "revoke"].map((r) => (
                    <option key={r}>{r}</option>
                  ))}
                </select>
                <button className="action">Update access</button>
              </form>
            </details>
          )}
          <details>
            <summary>Accounts and password resets</summary>
            {users.map((u) => (
              <p key={u.username}>
                {u.username} · {u.role} · {u.is_active ? "Active" : "Inactive"}
              </p>
            ))}
            <form
              className="flex flex-wrap gap-2"
              onSubmit={submit("auth/users")}
            >
              <input
                name="username"
                className="field"
                placeholder="New or existing username"
                required
              />
              <input
                name="password"
                type="password"
                minLength={12}
                placeholder="Set or reset password"
                className="field"
              />
              <select name="role" className="field">
                <option>operator</option>
                <option>engineer</option>
                <option>admin</option>
              </select>
              <select name="active" className="field">
                <option>active</option>
                <option>inactive</option>
              </select>
              <button className="action">Save account</button>
            </form>
          </details>
          <details>
            <summary>Add plant</summary>
            <form className="flex flex-wrap gap-2" onSubmit={submit("sites")}>
              <input
                className="field"
                placeholder="Site code"
                name="code"
                required
              />
              <input
                className="field"
                placeholder="Plant name"
                name="name"
                required
              />
              <button className="action">Create plant</button>
            </form>
          </details>
          <details>
            <summary>Flood thresholds per 10 minutes</summary>
            <form
              className="flex flex-wrap gap-2"
              onSubmit={submit("policies")}
            >
              <input
                className="field"
                name="console_id"
                placeholder="Console or * for site"
                required
              />
              <input
                className="field"
                type="number"
                min={2}
                name="entry"
                placeholder="Entry"
                required
              />
              <input
                className="field"
                type="number"
                min={1}
                name="exit_count"
                placeholder="Exit below"
                required
              />
              <button className="action">Save thresholds</button>
            </form>
          </details>
          <details>
            <summary>Index an approved procedure</summary>
            <form
              className="flex flex-wrap gap-2"
              onSubmit={submit("documents")}
            >
              <input
                className="field"
                name="title"
                placeholder="Title and version"
                required
              />
              <input
                className="field"
                name="asset_id"
                placeholder="Registered asset ID (optional)"
              />
              <textarea
                className="field grow"
                name="content"
                placeholder="Approved procedure text"
                required
              />
              <button className="action">Approve and index</button>
            </form>
          </details>
          <p role="status">{message}</p>
        </section>
      )}
    </div>
  );
}
export default function SettingsPage() {
  const [adapters, setAdapters] = useState<Array<Record<string, unknown>>>([]);
  const [audits, setAudits] = useState<Array<Record<string, unknown>>>([]);

  useEffect(() => {
    Promise.all([
      api.getAdaptersStatus(),
      role === "operator" ? Promise.resolve({ items: [] }) : api.getAuditLogs(),
    ]).then(([a, l]) => {
      setAdapters(a.adapters);
      setAudits(l.items);
    });
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <SettingsIcon className="w-5 h-5 text-[var(--primary)]" /> Platform
          Settings, Adapters &amp; Audit Trail
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Industrial ingestion adapter status, security governance, and
          immutable operator audit logs
        </p>
      </div>

      <Management />
      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3 flex items-center gap-2">
          <Plug className="w-4 h-4 text-[var(--primary)]" /> Data Ingestion
          Adapters
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          {adapters.map((a) => (
            <div
              key={String(a.adapter)}
              className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]"
            >
              <div className="flex items-center justify-between font-semibold">
                <span>{String(a.adapter)}</span>
                <span
                  className={
                    a.connected
                      ? "text-[#22C98A]"
                      : "text-[var(--text-secondary)]"
                  }
                >
                  {String(a.mode)}
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-1.5">
                {String(a.note)}
              </p>
            </div>
          ))}
        </div>
      </AnimatedCard>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3 flex items-center gap-2">
          <Lock className="w-4 h-4 text-[var(--primary)]" /> Recent Security
          &amp; Governance Audit Logs
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Timestamp</th>
                <th className="py-2 pr-3">Actor</th>
                <th className="py-2 pr-3">Role</th>
                <th className="py-2 pr-3">Action</th>
                <th className="py-2 pr-3">Resource</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {audits.map((log) => (
                <tr key={String(log.audit_id)}>
                  <td className="py-2 pr-3 tabular-nums">
                    {new Date(String(log.created_at)).toLocaleString()}
                  </td>
                  <td className="py-2 pr-3 font-medium">{String(log.actor)}</td>
                  <td className="py-2 pr-3">{String(log.role_name)}</td>
                  <td className="py-2 pr-3 text-[var(--primary)]">
                    {String(log.action)}
                  </td>
                  <td className="py-2 pr-3 text-[var(--text-secondary)]">
                    {String(log.resource_type)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </AnimatedCard>
    </div>
  );
}
