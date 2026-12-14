"use client";
import { useState } from "react";
import { api, request } from "@/services/api";
import { LoadError, Empty, useData } from "@/components/ui/Workspace";
import type { IncidentRecord, InvestigationRecord } from "@/types/plant";
export default function Investigations() {
  const incidentId = new URLSearchParams(location.search).get("id");
  const { data, error, refresh } = useData<{ items: IncidentRecord[] }>(
    incidentId
      ? "incidents?incident_id=" + encodeURIComponent(incidentId)
      : "incidents",
  );
  const [result, set] = useState<InvestigationRecord>();
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Incident investigations</h1>
      {incidentId && (
        <a className="text-teal-300" href="/incidents">
          All investigations
        </a>
      )}
      <form
        className="panel flex flex-wrap gap-3"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const f = new FormData(form);
          await api.createIncident({
            title: String(f.get("title")),
            summary: String(f.get("summary")),
            severity: String(f.get("severity")),
          });
          form.reset();
          refresh();
        }}
      >
        <input
          required
          minLength={3}
          className="field"
          name="title"
          placeholder="Incident title"
        />
        <input
          name="summary"
          className="field grow"
          placeholder="Observations"
        />
        <select className="field" name="severity">
          {["MEDIUM", "LOW", "HIGH", "CRITICAL"].map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
        <button className="action">Create incident</button>
      </form>
      {result && (
        <div className="panel">
          <h2>Evidence review · {result.confidence} confidence</h2>
          <p className="whitespace-pre-wrap">{result.answer}</p>
          {result.citations.map((c) => (
            <details key={c.source_type + c.reference_id}>
              <summary>
                {c.source_type} / {c.reference_id}
              </summary>
              <p>{c.excerpt}</p>
            </details>
          ))}
        </div>
      )}
      {error ? (
        <LoadError error={error} retry={refresh} />
      ) : !data?.items.length && (
        <Empty loaded={!!data} />
      )}
      {data?.items.map((i) => (
        <article className="panel" key={i.incident_id}>
          <small>
            {i.severity} · {i.asset_id} ·{" "}
            {new Date(i.created_at).toLocaleString()}
          </small>
          <h2>{i.title}</h2>
          <p>{i.summary}</p>
          <div className="flex gap-3">
            <select
              aria-label="Incident status"
              className="field"
              value={i.status}
              onChange={async (e) => {
                await request("/api/v1/incidents/" + i.incident_id, {
                  method: "PATCH",
                  body: JSON.stringify({ status: e.target.value }),
                });
                refresh();
              }}
            >
              {["OPEN", "INVESTIGATING", "MITIGATED", "CLOSED"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            <button
              className="action"
              onClick={async () =>
                set(
                  await api.askCopilot(
                    "Investigate " +
                      (i.asset_id || i.incident_id) +
                      " " +
                      i.title,
                  ),
                )
              }
            >
              Investigate
            </button>
          </div>
        </article>
      ))}
    </div>
  );
}
