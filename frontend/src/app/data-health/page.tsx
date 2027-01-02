"use client";

import { Database, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatedCard } from "@/components/ui/AnimatedCard";
import { useSession } from "@/components/layout/SessionGate";
import { useScopedResource } from "@/lib/useScopedResource";
import {
  api,
  ApiError,
  type DatasetImportJob,
  type DatasetStatus,
  type HistoricalDataQuality,
  type ImportResult,
} from "@/services/api";

function StatusBadge({ status }: { status: string }) {
  const normalized = status.toUpperCase();
  const tone =
    normalized === "COMPLETED"
      ? "text-[var(--success)] border-[var(--success)]/40 bg-[var(--success)]/10"
      : normalized === "FAILED"
        ? "text-[var(--danger)] border-[var(--danger)]/40 bg-[var(--danger)]/10"
        : normalized === "RUNNING"
          ? "text-[var(--primary)] border-[var(--primary)]/40 bg-[var(--primary)]/10"
          : "text-[var(--text-secondary)] border-[var(--border)] bg-[var(--surface)]";
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full border text-[11px] font-medium ${tone}`}
    >
      <span
        aria-hidden="true"
        className="w-1.5 h-1.5 rounded-full bg-current"
      />
      {normalized}
    </span>
  );
}

function formatNumber(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString()
    : "Unavailable";
}

export default function DataHealthPage() {
  const { siteId, role } = useSession();
  const [refreshTick, setRefreshTick] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [version, setVersion] = useState("v1");
  const [replace, setReplace] = useState(false);
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [previewKey, setPreviewKey] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const pollRef = useRef<AbortController | null>(null);
  const opKeyRef = useRef<{ signature: string; key: string } | null>(null);

  const currentKey = JSON.stringify([
    siteId,
    file?.name ?? null,
    file?.size ?? null,
    file?.lastModified ?? null,
    version,
    replace,
  ]);
  const activeKeyRef = useRef(currentKey);
  activeKeyRef.current = currentKey;
  const previewMatches = Boolean(preview && previewKey === currentKey);

  const loadStatus = useCallback(
    (signal: AbortSignal): Promise<DatasetStatus> =>
      api.datasetStatus(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );
  const loadImports = useCallback(
    (signal: AbortSignal) =>
      api.datasetImports(20, siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );
  const loadQuality = useCallback(
    (signal: AbortSignal): Promise<HistoricalDataQuality> =>
      api.historicalDataQuality(siteId, { signal, suppressGlobalError: true }),
    [siteId],
  );

  const scopeKey = JSON.stringify([siteId]);
  const statusRes = useScopedResource(
    scopeKey,
    Boolean(siteId),
    loadStatus,
    refreshTick,
  );
  const importsRes = useScopedResource(
    scopeKey,
    Boolean(siteId),
    loadImports,
    refreshTick,
  );
  const qualityRes = useScopedResource(
    scopeKey,
    Boolean(siteId),
    loadQuality,
    refreshTick,
  );

  const status = statusRes.data;
  const quality = qualityRes.data;
  const imports = importsRes.data?.items ?? [];
  const jobs = importsRes.data?.jobs ?? [];
  const error = statusRes.error || importsRes.error || qualityRes.error || "";

  const load = useCallback(() => {
    setRefreshTick((n) => n + 1);
  }, []);

  useEffect(() => {
    return () => {
      pollRef.current?.abort();
      pollRef.current = null;
    };
  }, [siteId]);

  const run = async (mode: "dry_run" | "apply") => {
    if (!file) {
      setMessage("Choose an XLSX workbook first.");
      return;
    }
    const runKey = currentKey;
    pollRef.current?.abort();
    const controller = new AbortController();
    pollRef.current = controller;
    setBusy(mode);
    setMessage("");
    const opSignature = `${runKey}:${mode}`;
    if (!opKeyRef.current || opKeyRef.current.signature !== opSignature) {
      const id =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? crypto.randomUUID()
          : `imp-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
      opKeyRef.current = { signature: opSignature, key: id };
    }
    const idempotencyKey = opKeyRef.current.key;
    try {
      let job: DatasetImportJob = await api.uploadDataset(
        file,
        mode,
        version,
        replace,
        { signal: controller.signal, idempotencyKey },
      );
      if (controller.signal.aborted) return;
      setMessage(`Queued import ${job.job_id}.`);
      for (const deadline = Date.now() + 300000; Date.now() < deadline; ) {
        if (controller.signal.aborted) return;
        if (job.status === "COMPLETED" || job.status === "FAILED") break;
        const waitMs = Math.min(1500, Math.max(0, deadline - Date.now()));
        if (waitMs <= 0) break;
        await new Promise<void>((resolve) => {
          const finish = () => {
            clearTimeout(timer);
            controller.signal.removeEventListener("abort", finish);
            resolve();
          };
          const timer = setTimeout(finish, waitMs);
          controller.signal.addEventListener("abort", finish, { once: true });
        });
        const remainingMs = deadline - Date.now();
        if (controller.signal.aborted || remainingMs <= 0) break;
        const pollController = new AbortController();
        const abortPoll = () => pollController.abort();
        controller.signal.addEventListener("abort", abortPoll, { once: true });
        const deadlineTimer = setTimeout(abortPoll, remainingMs);
        try {
          job = await api.datasetImportJob(job.job_id, siteId, {
            signal: pollController.signal,
            suppressGlobalError: true,
          });
        } catch (err) {
          if (controller.signal.aborted) return;
          if (pollController.signal.aborted) break;
          if (
            err instanceof ApiError &&
            (err.status === 0 || err.status >= 500)
          ) {
            setMessage(
              `Status temporarily unavailable for import ${job.job_id}. Retrying...`,
            );
            continue;
          }
          throw new ApiError(
            `Could not check import ${job.job_id}. Check Import jobs before starting another import.`,
            err instanceof ApiError ? err.status : 0,
          );
        } finally {
          clearTimeout(deadlineTimer);
          controller.signal.removeEventListener("abort", abortPoll);
        }
        setMessage(
          `${job.status === "RUNNING" ? "Processing" : "Waiting"} · ${job.progress ?? 0}%. Progress can pause while the workbook is parsed or saved.`,
        );
      }
      if (controller.signal.aborted) return;
      if (job.status === "FAILED")
        throw new ApiError(job.last_error || "Workbook import failed", 422);
      if (job.status !== "COMPLETED" || !job.result) {
        load();
        setMessage(
          "Import " +
            job.job_id +
            " has no confirmed result yet. Check Import jobs before starting another import.",
        );
        return;
      }
      if (controller.signal.aborted || activeKeyRef.current !== runKey) return;
      const result = job.result;
      if (mode === "dry_run") {
        setPreview(result);
        setPreviewKey(runKey);
        setMessage(
          `Validated ${formatNumber(result.imported_rows)} rows, ` +
            `${formatNumber(result.rejected_rows)} rejected, ` +
            `${formatNumber(result.duplicate_rows)} repeated-field rows.`,
        );
      } else {
        setPreview(result);
        setPreviewKey(runKey);
        setMessage(
          `Import finished: ${formatNumber(result.stored_rows ?? result.imported_rows)} rows stored.`,
        );
        load();
      }
      load();
    } catch (err) {
      if (
        !controller.signal.aborted &&
        !(err instanceof DOMException && err.name === "AbortError")
      ) {
        setMessage(err instanceof ApiError ? err.message : "Upload failed");
      }
    } finally {
      if (pollRef.current === controller) {
        pollRef.current = null;
        setBusy("");
      }
    }
  };

  const statusLoading = Boolean(statusRes.pending && !status);
  const sources = [
    {
      label: "Historical case data",
      value:
        status?.historical.records !== undefined &&
        status?.historical.records !== null
          ? formatNumber(status.historical.records) + " records"
          : statusLoading
            ? "Loading…"
            : "Unavailable",
      detail: status?.historical.coverage_start
        ? `${status.historical.coverage_start} to ${status.historical.coverage_end}`
        : status
          ? "Not imported"
          : statusLoading
            ? "Checking active revision…"
            : "Status unavailable",
    },
    {
      label: "Live operational data",
      value:
        status?.operational.events !== undefined &&
        status?.operational.events !== null
          ? formatNumber(status.operational.events) + " events"
          : statusLoading
            ? "Loading…"
            : "Unavailable",
      detail:
        status?.operational.latest_event_at ||
        (status
          ? "No events ingested"
          : statusLoading
            ? "Checking operational store…"
            : "Status unavailable"),
    },
    {
      label: "Latest import",
      value:
        status?.latest_import?.status ||
        (status ? "None" : statusLoading ? "Loading…" : "Unavailable"),
      detail: status?.latest_import
        ? `${status.latest_import.dataset_version} · ${formatNumber(
            status.latest_import.imported_rows,
          )} rows`
        : status
          ? "No import recorded"
          : statusLoading
            ? "Checking import history…"
            : "Status unavailable",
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
          <p className="text-[var(--danger)]">{error}</p>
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

      <AnimatedCard>
        <h2 className="text-sm font-semibold mb-3">
          Source quality and provenance
        </h2>
        {quality?.available && quality.revision ? (
          <>
            <div className="grid grid-cols-2 gap-3 text-xs md:grid-cols-4">
              {[
                ["Revision", quality.revision.dataset_version],
                ["Status", quality.revision.status],
                ["Source rows", quality.revision.source_rows],
                ["Imported rows", quality.revision.imported_rows],
                ["Rejected rows", quality.revision.rejected_rows],
                ["Repeated rows retained", quality.revision.duplicate_rows],
                [
                  "Coverage start",
                  quality.revision.coverage_start || "Unknown",
                ],
                ["Coverage end", quality.revision.coverage_end || "Unknown"],
              ].map(([label, value]) => (
                <div
                  key={String(label)}
                  className="rounded border border-[var(--border)] p-2"
                >
                  <div className="text-[var(--text-secondary)]">{label}</div>
                  <div className="mt-1 break-words">{String(value)}</div>
                </div>
              ))}
            </div>
            <p className="text-xs text-[var(--text-secondary)] mt-3">
              Timezone:{" "}
              {String(quality.revision.source_metadata.timezone || "Unknown")} ·
              Timestamp order:{" "}
              {String(
                quality.revision.quality_report.audit?.viz_is_chronological ??
                  "Not measured",
              )}{" "}
              · Precision:{" "}
              {String(
                quality.revision.quality_report.audit
                  ?.viz_timestamp_precision || "Not measured",
              )}
            </p>
            <p className="text-xs text-[var(--text-secondary)] mt-3">
              Active revision:{" "}
              {quality.active_revision
                ? `${quality.active_revision.dataset_version} (${quality.active_revision.import_id})`
                : "None"}
              {" · "}Latest import attempt:{" "}
              {quality.latest_import
                ? `${quality.latest_import.dataset_version} (${quality.latest_import.status})`
                : "None"}
            </p>
            {quality.active_revision &&
            quality.latest_import &&
            quality.active_revision.import_id !==
              quality.latest_import.import_id ? (
              <p className="text-xs text-[var(--warning)] mt-2">
                Active revision ({quality.active_revision.dataset_version})
                differs from latest import (
                {quality.latest_import.dataset_version} ·{" "}
                {quality.latest_import.status}). Metrics above reflect the
                selected revision ({quality.revision.dataset_version}).
              </p>
            ) : null}
            <ul className="text-xs text-[var(--text-secondary)] mt-3 space-y-1">
              {(quality.limitations || []).map((limitation) => (
                <li key={limitation}>• {limitation}</li>
              ))}
            </ul>
          </>
        ) : (
          <p className="text-xs text-[var(--text-secondary)]">
            {quality?.reason || "No dataset quality report is available."}
          </p>
        )}
        {quality?.import_errors?.length ? (
          <div className="mt-4 border-t border-[var(--border)] pt-3">
            <h3 className="text-xs font-semibold">Recent safe error reports</h3>
            {quality.import_errors.map((item) => (
              <p key={item.error_id} className="text-xs text-[var(--danger)] mt-2">
                {item.created_at} · {item.error_code} · {item.safe_message}
              </p>
            ))}
          </div>
        ) : null}
      </AnimatedCard>

      {role === "admin" ? (
        <AnimatedCard>
          <h2 className="text-sm font-semibold flex items-center gap-2">
            <Upload className="w-4 h-4" /> Import SAGD dataset
          </h2>
          <p className="text-xs text-[var(--text-secondary)] mt-1">
            Upload the authorized XLSX workbook. The request is authenticated
            before its body is read; the bounded upload is stored in a
            site-scoped job and removed after processing. Records stay
            site-scoped and separate from live alarms.
          </p>
          <div className="flex flex-col gap-3 mt-4 md:flex-row md:items-end">
            <label className="text-xs flex-1">
              Workbook
              <input
                type="file"
                accept=".xlsx"
                className="field mt-1 w-full"
              onChange={(event) => {
                pollRef.current?.abort();
                pollRef.current = null;
                setBusy("");
                setFile(event.target.files?.[0] || null);
                setPreview(null);
                setPreviewKey(null);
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
                disabled={busy !== "" || !previewMatches}
                onClick={() => run("apply")}
                className="px-3 py-2 rounded-lg text-xs font-semibold bg-[rgba(24,215,203,0.16)] text-[var(--primary)] border border-[rgba(24,215,203,0.35)] disabled:opacity-50"
                title={previewMatches ? "" : "Validate the workbook first"}
              >
                {busy === "apply" ? "Importing…" : "Import"}
              </button>
            </div>
          </div>
          <p
            role="status"
            className={
              message ? "text-xs mt-3 text-[var(--text-secondary)]" : "sr-only"
            }
          >
            {message}
          </p>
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
                      <td className="py-2 pr-3 tabular-nums">
                        {row.source_order}
                      </td>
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
        <h2 className="text-sm font-semibold mb-3">Import jobs</h2>
        <div className="space-y-2">
          {jobs.map((job) => (
            <div
              key={String(job.job_id)}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] p-3 text-xs"
            >
              <span className="font-mono">{String(job.job_id)}</span>
              {["PENDING", "QUEUED", "RUNNING", "COMPLETED", "FAILED"].includes(
                String(job.status),
              ) ? (
                <StatusBadge status={String(job.status)} />
              ) : (
                <span>Import status unavailable</span>
              )}
              <span>{String(job.mode)}</span>
              <span className="tabular-nums">
                {typeof job.progress === "number" &&
                Number.isFinite(job.progress)
                  ? `${job.progress}%`
                  : "—"}
              </span>
              {job.last_error ? (
                <span className="basis-full text-[var(--danger)]">
                  {String(job.last_error)}
                </span>
              ) : null}
            </div>
          ))}
          {jobs.length === 0 ? (
            <p className="text-xs text-[var(--text-secondary)]">
              No queued or completed upload jobs.
            </p>
          ) : null}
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
            <strong className="text-[var(--text-primary)]">
              Import failed:
            </strong>{" "}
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
