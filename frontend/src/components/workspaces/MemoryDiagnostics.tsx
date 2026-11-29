"use client";

import { useEffect, useState } from "react";

import {
  getWorkspaceCounts,
  type WorkspaceSummaryData,
} from "@/lib/workspaces";

function formatBytes(bytes: number) {
  if (!Number.isFinite(bytes) || bytes < 0) return "Unavailable";
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KiB";
  return (bytes / 1048576).toFixed(2) + " MiB";
}

export default function MemoryDiagnostics({
  publicMode,
  refreshKey,
}: {
  publicMode: boolean;
  refreshKey: number;
}) {
  const [result, setResult] = useState<WorkspaceSummaryData | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {

    let active = true;

    getWorkspaceCounts()
      .then(data => {
        if (!active) return;
        setResult(data);
        setFailed(false);
      })
      .catch(() => {
        if (!active) return;
        setResult(null);
        setFailed(true);
      });

    return () => {
      active = false;
    };
  }, [refreshKey]);

  const colors: Record<string, string> = {
    discovered_jobs: "#007aff",
    documents: "#7954cf",
    conversations: "#c74bba",
    workspaces: "#ec6590",
    workflows: "#f28b45",
    career_profile: "#d4a331",
    system_and_other: "#438dc5",
    unused_and_overhead: "#8e8e93",
  };

  const labels: Record<string, string> = {
    discovered_jobs: "Discovered jobs and sources",
    documents: "Resumes and application documents",
    conversations: "Conversations",
    workspaces: "Applications and workspace records",
    workflows: "Agent workflows",
    career_profile: "Career profile",
    system_and_other: "Settings, security and other data",
    unused_and_overhead: "Unused pages and database overhead",
  };

  return (
    <section className="panel wx-diagnostics aegis-storage">
      <h2>{publicMode
        ? "Session memory and storage"
        : "Local database storage"}</h2>

      {!result ? (
        <p className="muted">
          {failed
            ? "Diagnostics unavailable. Refresh to retry."
            : "Loading storage metrics…"}
        </p>
      ) : (
        <>
          <div className="aegis-storage-total">
            <span>Allocated SQLite database storage</span>
            <strong>
              {formatBytes(result.storage.database_page_bytes)}
            </strong>
            <small>
              {publicMode ? "Temporary session database" : "Allocated pages across all workspaces"}
            </small>
          </div>

          {result.storage.allocation_breakdown ? (
            <div className="aegis-storage-breakdown">
              <h3>Database allocation breakdown</h3>
              <div
                className="aegis-storage-spectrum"
                aria-hidden="true"
              >
                {Object.entries(result.storage.allocation_breakdown)
                  .sort((a, b) => b[1] - a[1])
                  .map(([category, bytes]) => (
                    <span
                      key={category}
                      style={{
                        width: `${Math.min(
                          100,
                          bytes / Math.max(
                            1,
                            result.storage.database_page_bytes,
                          ) * 100
                        )}%`,
                        background: colors[category] ?? "#8e8e93",
                      }}
                    />
                  ))}
              </div>

              {Object.entries(result.storage.allocation_breakdown)
                .sort((a, b) => b[1] - a[1])
                .map(([category, bytes]) => (
                  <div
                    className="aegis-storage-category"
                    key={category}
                  >
                    <div className="aegis-storage-label">
                      <span><i className="aegis-storage-key" style={{ background: colors[category] ?? "#8e8e93" }}/>{labels[category] ?? category}</span>
                      <strong>{formatBytes(bytes)}</strong>
                    </div>

                    <div
                      className="aegis-storage-track"
                      role="meter"
                      aria-label={labels[category] ?? category}
                      aria-valuemin={0}
                      aria-valuemax={
                        Math.max(
                          1,
                          result.storage.database_page_bytes,
                        )
                      }
                      aria-valuenow={bytes}
                    >
                      <div style={{
                        background: colors[category] ?? "#8e8e93",
                        width: `${
                          Math.min(
                            100,
                            bytes / Math.max(
                              1,
                              result.storage.database_page_bytes,
                            ) * 100,
                          )
                        }%`,
                      }}/>
                    </div>
                  </div>
                ))}
            </div>
          ) : (
            <p className="muted">
              Detailed allocation unavailable.
              Total database storage is still measured.
            </p>
          )}

        <div className="wx-metrics">
          <div className="wx-diagnostic">
            <span>Total saved memories</span>
            <strong>{result.counts.memory}</strong>
          </div>

          <div className="wx-diagnostic">
            <span>Saved conversations</span>
            <strong>{result.storage.conversation_count}</strong>
          </div>

          <div className="wx-diagnostic">
            <span>Saved memory payload</span>
            <strong>
              {formatBytes(result.storage.memory_payload_bytes)}
            </strong>
          </div>

          <div className="wx-diagnostic">
            <span>Runtime RAM (separate)</span>
            <strong>Not measured here</strong>
          </div>
        </div>
        </>
      )}

      <p className="muted">
        Database pages measure allocated SQLite storage, including
        unused pages. Backups, temporary files and Docker storage
        are excluded. These figures are not RAM usage or AI
        context limits.
      </p>
    </section>
  );
}
