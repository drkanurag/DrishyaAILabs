"use client";

import { Lock, Plug, Settings as SettingsIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { api } from "@/services/api";

export default function SettingsPage() {
  const [adapters, setAdapters] = useState<Array<Record<string, unknown>>>([]);
  const [audits, setAudits] = useState<Array<Record<string, unknown>>>([]);

  useEffect(() => {
    Promise.all([api.getAdaptersStatus(), api.getAuditLogs()]).then(([a, l]) => {
      setAdapters(a.adapters);
      setAudits(l.items);
    });
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <SettingsIcon className="w-5 h-5 text-[var(--primary)]" /> Platform Settings, Adapters &amp; Audit Trail
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Industrial ingestion adapter status, security governance, and immutable operator audit logs
        </p>
      </div>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3 flex items-center gap-2">
          <Plug className="w-4 h-4 text-[var(--primary)]" /> Data Ingestion Adapters
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          {adapters.map((a) => (
            <div key={String(a.adapter)} className="p-3 rounded-lg bg-[var(--surface)] border border-[var(--border)]">
              <div className="flex items-center justify-between font-semibold">
                <span>{String(a.adapter)}</span>
                <span className={a.connected ? "text-[#22C98A]" : "text-[var(--text-secondary)]"}>
                  {String(a.mode)}
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-1.5">{String(a.note)}</p>
            </div>
          ))}
        </div>
      </AnimatedCard>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3 flex items-center gap-2">
          <Lock className="w-4 h-4 text-[var(--primary)]" /> Recent Security &amp; Governance Audit Logs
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
                  <td className="py-2 pr-3 tabular-nums">{new Date(String(log.created_at)).toLocaleString()}</td>
                  <td className="py-2 pr-3 font-medium">{String(log.actor)}</td>
                  <td className="py-2 pr-3">{String(log.role_name)}</td>
                  <td className="py-2 pr-3 text-[var(--primary)]">{String(log.action)}</td>
                  <td className="py-2 pr-3 text-[var(--text-secondary)]">{String(log.resource_type)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </AnimatedCard>
    </div>
  );
}
