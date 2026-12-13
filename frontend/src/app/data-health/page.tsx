"use client";

import { Database, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import {
  api,
  ApiError,
  role,
  type DatasetStatus,
  type ImportResult,
} from "@/services/api";

function formatNumber(value: number | null | undefined) {
  return (value ?? 0).toLocaleString();
}

export default function DataHealthPage() {
  const [status, setStatus] = useState<DatasetStatus | null>(null);
  const [imports, setImports] = useState<Array<Record<string, unknown>>>([]);
  const [error, setError] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [version, setVersion] = useState("v1");
  const [replace, setReplace] = useState(false);
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");

  const load = useCallback(() => {
    setError("");
    Promise.all([api.datasetStatus(), api.datasetImports()])
      .then(([s, h]) => {
        setStatus(s);
        setImports(h.items);
      })
      .catch((err: ApiError) => setError(err.message || "Status unavailable"));
  }, []);

  useEffect(load, [load]);

  const run = async (mode: "dry_run" | "apply") => {
    if (!file) {
      setMessage("Choose an XLSX workbook first.");
      return;
    }
    setBusy(mode);
    setMessage("");
    try {
      const result = await api.uploadDataset(file, mode, version, replace);
      if (mode === "dry_run") {
        setPreview(result);
        setMessage(
          `Validated ${formatNumber(result.imported_rows)} rows, ` +
            `${formatNumber(result.rejected_rows)} rejected, ` +
            `${formatNumber(result.duplicate_rows)} repeated-field rows.`,
        );
      } else {
        setPreview(result);
        setMessage(
          `Import finished: ${formatNumber(result.stored_rows ?? result.imported_rows)} rows stored.`,
        );
        load();
      }
    } catch (err) {
      setMessage(err instanceof ApiError ? err.message : "Upload failed");
    } finally {
      setBusy("");
    }
  };

  const sources = [
    {
      label: "Historical case data",
      value: formatNumber(status?.historical.records) + " records",
      detail: status?.historical.coverage_start
        ? `${status.historical.coverage_start} to ${status.historical.coverage_end}`
        : "Not imported",
    },
    {
      label: "Live operational data",
      value: formatNumber(status?.operational.events) + " events",
      detail: status?.operational.latest_event_at || "No events ingested",
    },
    {
      label: "Latest import",
      value: status?.latest_import?.status || "None",
      detail: status?.latest_import
        ? `${status.latest_import.dataset_version} · ${formatNumber(
            status.latest_import.imported_rows,
          )} rows`
        : "No import recorded",
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold flex items-center gap-2">
          <Database className="w-5 h-5 text-[var(--primary)]" /> Data Health
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Data sources for site {status?.site_id || "…"}. Historical and live
          records stay separate and carry their own label.
        </p>
      </div>

      {error ? (
        <div role="alert" className="panel p-4 text-sm">
          <p className="text-[#F05D70]">{error}</p>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            The API did not answer. Check the backend, then retry.
          </p>
          <button
            onClick={load}
            className="mt-3 px-3 py-1.5 rounded border border-[var(--border)] text-xs"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {sources.map((source) => (
          <AnimatedCard key={source.label}>
            <div className="text-xs text-[var(--text-secondary)]">
              {source.label}
            </div>
            <div className="text-xl font-bold mt-2">{source.value}</div>
            <div className="text-xs text-[var(--text-secondary)] mt-1 break-words">
              {source.detail}
            </div>
          </AnimatedCard>
        ))}
      </div>

      {role === "admin" ? (
        <AnimatedCard>
          <h2 className="text-sm font-semibold flex items-center gap-2">
            <Upload className="w-4 h-4" /> Import SAGD dataset
          </h2>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Upload the authorized XLSX workbook. The file is validated as a
            workbook, streamed to a private temporary file and deleted after the
            import. Records stay site-scoped and are never published.
          </p>
          <div className="flex flex-col gap-3 mt-4 md:flex-row md:items-end">
            <label className="text-xs flex-1">
              Workbook
              <input
                type="file"
                accept=".xlsx"
                className="field mt-1 w-full"
                onChange={(event) => {
                  setFile(event.target.files?.[0] || null);
                  setPreview(null);
                  setMessage("");
                }}
              />
            </label>
            <label className="text-xs">
              Version
              <input
                className="field mt-1"
                value={version}
                maxLength={64}
                onChange={(event) => setVersion(event.target.value)}
              />
            </label>
            <label className="text-xs flex items-center gap-2 pb-2">
              <input
                type="checkbox"
                checked={replace}
                onChange={(event) => setReplace(event.target.checked)}
              />
              Replace the current dataset
            </label>
            <div className="flex gap-2">
              <button
                disabled={busy !== ""}
                onClick={() => run("dry_run")}
                className="px-3 py-2 rounded-lg text-xs border border-[var(--border)] disabled:opacity-50"
              >
                {busy === "dry_run" ? "Validating…" : "Validate"}
              </button>
              <button
                disabled={busy !== "" || !preview}
                onClick={() => run("apply")}
                className="px-3 py-2 rounded-lg text-xs font-semibold bg-[rgba(24,215,203,0.16)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] disabled:opacity-50"
                title={preview ? "" : "Validate the workbook first"}
              >
                {busy === "apply" ? "Importing…" : "Import"}
              </button>
            </div>
          </div>
          {message ? (
            <p className="text-xs mt-3 text-[var(--text-secondary)]">{message}</p>
          ) : null}
          {preview?.preview ? (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="py-2 pr-3">Row</th>
                    <th className="py-2 pr-3">Timestamp</th>
                    <th className="py-2 pr-3">Tag</th>
                    <th className="py-2 pr-3">Severity</th>
                    <th className="py-2 pr-3">Group</th>
                    <th className="py-2">Type</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {preview.preview.map((row) => (
                    <tr key={row.source_order}>
                      <td className="py-2 pr-3 tabular-nums">{row.source_order}</td>
                      <td className="py-2 pr-3">{row.occurred_at}</td>
                      <td className="py-2 pr-3 font-medium">{row.tag_name}</td>
                      <td className="py-2 pr-3">{row.severity}</td>
                      <td className="py-2 pr-3">{row.alarm_group}</td>
                      <td className="py-2">{row.alarm_type}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </AnimatedCard>
      ) : null}

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3">Import history</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="py-2 pr-3">Version</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3 text-right">Rows</th>
                <th className="py-2 pr-3 text-right">Repeated</th>
                <th className="py-2 pr-3">Coverage</th>
                <th className="py-2">Imported by</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {imports.map((item) => (
                <tr key={String(item.import_id)}>
                  <td className="py-2 pr-3 font-medium">
                    {String(item.dataset_version)}
                  </td>
                  <td className="py-2 pr-3">{String(item.status)}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">
                    {formatNumber(Number(item.imported_rows))}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums">
                    {formatNumber(Number(item.duplicate_rows))}
                  </td>
                  <td className="py-2 pr-3">
                    {String(item.coverage_start || "—")} to{" "}
                    {String(item.coverage_end || "—")}
                  </td>
                  <td className="py-2">{String(item.imported_by)}</td>
                </tr>
              ))}
              {imports.length === 0 ? (
                <tr>
                  <td className="py-3 text-[var(--text-secondary)]" colSpan={6}>
                    No import yet. A CLI import or the upload above creates the
                    first record.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </AnimatedCard>

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-2">Empty and failed states</h2>
        <ul className="text-xs text-[var(--text-secondary)] space-y-1.5">
          <li>
            <strong className="text-[var(--text-primary)]">No import:</strong>{" "}
            the historical dashboard shows zero records and points here.
          </li>
          <li>
            <strong className="text-[var(--text-primary)]">No events:</strong>{" "}
            the live dashboard is empty, but the historical data still loads.
          </li>
          <li>
            <strong className="text-[var(--text-primary)]">Import failed:</strong>{" "}
            the history table shows FAILED with the reason in the audit log.
          </li>
          <li>
            <strong className="text-[var(--text-primary)]">Wrong site:</strong>{" "}
            each site reads only its own records.
          </li>
        </ul>
      </AnimatedCard>
    </div>
  );
}
