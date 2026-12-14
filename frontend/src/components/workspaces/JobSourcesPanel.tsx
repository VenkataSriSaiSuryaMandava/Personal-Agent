"use client";

import { useEffect, useRef, useState } from "react";
import "./JobSourcesPanel.css";
import { createWorkflow } from "@/lib/workflows";
import {
  getSourceDirectory,
  ingestDiscoveredEmployers,
  createSource,
  updateSource,
  deleteSource,
  refreshSource,
  type SourceDirectory,
  type SourceCatalogEntry,
  type JobSource,
  type Provider,
} from "@/lib/discovery";

const MARKETPLACES: Record<string, string> = {
  Jobicy: "jobicy",
  "Remote OK": "remoteok",
  "We Work Remotely": "wwr",
};

function externalLink(value: string) {
  try {
    const url = new URL(value);

    if (
      url.protocol === "https:" &&
      !url.username &&
      !url.password &&
      !url.port
    ) {
      return url.href;
    }
  } catch {
    return null;
  }

  return null;
}

function displayCategory(value: string) {
  return value.replaceAll("_", " ");
}

export default function JobSourcesPanel({
  onChanged,
}: {
  onChanged: () => void;
}) {
  const [data, setData] = useState<SourceDirectory | null>(null);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [category, setCategory] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [configuredQuery, setConfiguredQuery] = useState("");
  const [configuredPage, setConfiguredPage] = useState(0);
  const operation = useRef(false);
  const discoveryRequests = useRef(new Map<string, string>());

  useEffect(() => {
    let active = true;

    getSourceDirectory()
      .then(result => {
        if (active) setData(result);
      })
      .catch(() => {
        if (active) setMessage("Unable to load job sources.");
      });

    return () => {
      active = false;
    };
  }, []);

  async function perform(action: () => Promise<string>) {
    if (busy || operation.current) return;

    operation.current = true;
    setBusy(true);
    setMessage("");

    try {
      const result = await action();

      onChanged();
      setData(await getSourceDirectory());
      setMessage(result);
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : "Source action failed.",
      );
    } finally {
      operation.current = false;
      setBusy(false);
    }
  }

  function configuration(entry: SourceCatalogEntry) {
    const provider = MARKETPLACES[entry.name] || entry.provider;
    const board = MARKETPLACES[entry.name] ? "remote" : entry.board;

    const available = data?.available_providers.some(
      value => value === provider,
    );

    if (!available || !board) return null;

    if (
      !MARKETPLACES[entry.name] &&
      entry.access !== "supported"
    ) {
      return null;
    }

    return {
      provider: provider as Provider,
      board,
      company: entry.name,
      enabled: true,
    };
  }

  function toggle(source: JobSource) {
    void perform(async () => {
      await updateSource(source, {
        provider: source.provider,
        board: source.board,
        company: source.company,
        enabled: !source.enabled,
      });

      return source.enabled ? "Source disabled." : "Source enabled.";
    });
  }

  const entries = data?.catalog ?? [];

  const categories = Array.from(
    new Set(entries.map(entry => entry.category)),
  ).sort();

  const PAGE_SIZE = 12;

  const configured = (data?.sources ?? []).filter(source =>
    `${source.company} ${source.provider} ${source.board}`
      .toLowerCase()
      .includes(configuredQuery.trim().toLowerCase()),
  );

  const currentConfiguredPage = Math.min(
    configuredPage,
    Math.max(0, Math.ceil(configured.length / PAGE_SIZE) - 1),
  );

  const filtered = entries.filter(entry => {
    const search = (
      entry.name + " " + displayCategory(entry.category)
    ).toLowerCase();

    return (
      (!category || category === entry.category) &&
      search.includes(query.trim().toLowerCase())
    );
  });

  return (
    <section className="job-sources-panel">
      <div className="job-sources-heading">
        <div>
          <h2>Job Sources</h2>
          <p className="muted">
            Manage discovered employers and browse the employment directory.
          </p>
        </div>
        <button
          type="button"
          className="secondary-button"
          disabled={busy}
          onClick={() => void perform(async () => "Directory updated.")}
        >
          Reload directory
        </button>
      </div>

      <p role="status" aria-live="polite">
        {message}
      </p>

      {!data && !message && <p>Loading sources...</p>}

      {data && (
        <>
          <h3>Configured sources ({data.sources.length})</h3>

          {data.marketplace_access && (
            <div className="fw-actions">
              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={() => {
                  if (!window.confirm(
                    "Register initial employer candidates and retrieve jobs from up to five enabled boards?",
                  )) return;

                  void perform(async () => {
                    const result = await ingestDiscoveredEmployers();

                    return `${result.new_sources} new sources · ${result.sources_attempted} retrieval attempts · ${result.retrieved_listing_count} listings retrieved`;
                  });
                }}
              >
                Sync initial employer candidates
              </button>
            </div>
          )}

          <div className="job-source-filters">
            <input
              aria-label="Search configured employers"
              placeholder="Find a configured company"
              value={configuredQuery}
              onChange={event => {
                setConfiguredQuery(event.target.value);
                setConfiguredPage(0);
              }}
            />
          </div>

          {!data.sources.length && (
            <p className="muted">No sources configured yet.</p>
          )}

          <div className="job-sources-list">
            {configured.slice(
              currentConfiguredPage * PAGE_SIZE,
              (currentConfiguredPage + 1) * PAGE_SIZE,
            ).map(source => (
              <article
                key={source.id}
                className="job-source-row"
              >
                <div>
                  <strong>{source.company}</strong>
                  <p className="muted">
                    {source.provider} · {source.board}
                  </p>
                  <p className="muted">
                    {source.enabled ? "Enabled" : "Disabled"}
                    {" · "}
                    {source.last_result === "never"
                      ? "Not refreshed"
                      : source.last_result}
                  </p>
                  {source.last_success_at !== null && (
                    <p className="muted">
                      Last successful refresh:{" "}
                      {new Date(
                        source.last_success_at * 1000,
                      ).toLocaleString()}
                    </p>
                  )}
                </div>

                <div className="job-source-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={
                      busy ||
                      !data.available_providers.includes(source.provider)
                    }
                    onClick={() => toggle(source)}
                  >
                    {source.enabled ? "Disable" : "Enable"}
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={
                      busy ||
                      !source.enabled ||
                      !data.available_providers.includes(source.provider)
                    }
                    onClick={() => void perform(async () => {
                      const result = await refreshSource(source, true);

                      if (result.result === "success") {
                        return `Retrieved ${result.count ?? 0} listings.`;
                      }

                      return `Refresh result: ${result.result}`;
                    })}
                  >
                    Refresh
                  </button>

                  {data.marketplace_access && (
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={
                        busy ||
                        !source.enabled ||
                        !data.available_providers.includes(source.provider)
                      }
                      onClick={() => void perform(async () => {
                        const target = `${source.id}:${source.revision}`;
                        const requestKey =
                          discoveryRequests.current.get(target) ??
                          crypto.randomUUID();

                        discoveryRequests.current.set(
                          target, requestKey,
                        );

                        await createWorkflow(
                          "refresh_source",
                          source.id,
                          requestKey,
                        );

                        discoveryRequests.current.delete(target);

                        return "Discovery queued. Open Settings → Agent Execution to run it.";
                      })}
                    >
                      Queue Discovery Agent
                    </button>
                  )}

                  <button
                    type="button"
                    className="secondary-button fw-delete"
                    disabled={busy}
                    onClick={() => {
                      if (!window.confirm(
                        "Remove this source and cached listings? Saved applications will remain.",
                      )) return;

                      void perform(async () => {
                        await deleteSource(source);
                        return "Source removed. Saved applications retained.";
                      });
                    }}
                  >
                    Remove
                  </button>
                </div>
              </article>
            ))}
          </div>

          <div className="career-pagination">
            <button
              type="button"
              className="secondary-button"
              disabled={busy || currentConfiguredPage === 0}
              onClick={() => setConfiguredPage(currentConfiguredPage - 1)}
            >
              Previous
            </button>
            <span className="muted">
              {configured.length} matching companies · Page {currentConfiguredPage + 1} of {Math.max(1, Math.ceil(configured.length / PAGE_SIZE))}
            </span>
            <button
              type="button"
              className="secondary-button"
              disabled={busy || (currentConfiguredPage + 1) * PAGE_SIZE >= configured.length}
              onClick={() => setConfiguredPage(currentConfiguredPage + 1)}
            >
              Next
            </button>
          </div>

          <h3>Employment directory</h3>

          {!data.marketplace_access && (
            <p className="muted">
              Automated marketplace retrieval is restricted
              to the private Owner workspace.
            </p>
          )}

          <div className="job-source-filters">
            <input
              aria-label="Search source directory"
              placeholder="Search employers or platforms"
              value={query}
              onChange={event => {
                setQuery(event.target.value);
                setPage(0);
              }}
            />
            <select
              aria-label="Employment category"
              value={category}
              onChange={event => {
                setCategory(event.target.value);
                setPage(0);
              }}
            >
              <option value="">All categories</option>
              {categories.map(value => (
                <option key={value} value={value}>
                  {displayCategory(value)}
                </option>
              ))}
            </select>
          </div>

          <p className="muted">
            {filtered.length} of {entries.length} sources
          </p>

          <div className="job-sources-list">
            {filtered.slice(
              page * PAGE_SIZE,
              (page + 1) * PAGE_SIZE,
            ).map(entry => {
              const input = configuration(entry);
              const existing = input && data.sources.some(
                source =>
                  source.provider === input.provider &&
                  source.board === input.board,
              );
              const website = externalLink(entry.website);

              return (
                <article
                  key={entry.name}
                  className="job-source-row"
                >
                  <div>
                    <strong>{entry.name}</strong>
                    <p className="muted">
                      {displayCategory(entry.category)}
                      {" · "}
                      {existing
                        ? "Configured"
                        : input
                          ? "Available for automated retrieval"
                          : entry.access === "limited"
                            ? "Retrieval limited"
                            : entry.access === "feed_candidate"
                              ? "Feed integration pending or restricted"
                              : "Manual access"}
                    </p>

                    {entry.limitation && (
                      <details className="career-source-note">
                        <summary>Access details</summary>
                        <p className="muted">{entry.limitation}</p>
                      </details>
                    )}
                  </div>

                  <div className="job-source-actions">
                    {input && !existing && (
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busy}
                        onClick={() => void perform(async () => {
                          await createSource(input);
                          return "Source added. Refresh to retrieve jobs.";
                        })}
                      >
                        Add source
                      </button>
                    )}

                    {website && (
                      <a
                        className="secondary-button"
                        href={website}
                        target="_blank"
                        rel="noopener noreferrer"
                        referrerPolicy="no-referrer"
                      >
                        Open website
                      </a>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          <div className="career-pagination">
            <button
              type="button"
              className="secondary-button"
              disabled={page === 0 || busy}
              onClick={() => setPage(value => value - 1)}
            >
              Previous
            </button>

            <span className="muted">
              Page {page + 1} of {
                Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
              }
            </span>

            <button
              type="button"
              className="secondary-button"
              disabled={
                busy ||
                (page + 1) * PAGE_SIZE >= filtered.length
              }
              onClick={() => setPage(value => value + 1)}
            >
              Next
            </button>
          </div>
        </>
      )}
    </section>
  );
}
