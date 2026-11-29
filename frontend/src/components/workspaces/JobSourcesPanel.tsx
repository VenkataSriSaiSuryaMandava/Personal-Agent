"use client";

import { useEffect, useRef, useState } from "react";
import {
  EMPLOYERS,
  recognizeBoard,
} from "@/lib/employer-directory";
import "./JobSourcesPanel.css";
import { createWorkflow } from "@/lib/workflows";
import {
  getSourceDirectory,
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
  const [company, setCompany] = useState("");
  const [board, setBoard] = useState("");
  const [sourceProvider, setSourceProvider] =
    useState<Provider>("greenhouse");
  const [fetchOnAdd, setFetchOnAdd] = useState(true);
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
            Manage employer boards, startup directories
            and remote job marketplaces.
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
          <details className="career-source-add">
          <summary>Add a custom employer board</summary>

          <form onSubmit={event => {
            event.preventDefault();

            void perform(async () => {
              const recognized =
                sourceProvider === "smartrecruiters" &&
                /^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$/.test(board.trim())
                  ? { provider: sourceProvider, board: board.trim() }
                  : recognizeBoard(board, sourceProvider);

              if (
                !data.available_providers.includes(recognized.provider) ||
                Object.values(MARKETPLACES).includes(recognized.provider)
              ) {
                throw new Error("Provider unavailable.");
              }

              const created = await createSource({
                provider: recognized.provider,
                board: recognized.board,
                company: company.trim(),
                enabled: true,
              });

              setCompany("");
              setBoard("");

              if (!fetchOnAdd) {
                return "Employer board added. Refresh to retrieve jobs.";
              }

              try {
                const result = await refreshSource(created, false);

                return result.result === "success"
                  ? `Employer added. Retrieved ${result.count ?? 0} listings.`
                  : `Employer added. Refresh result: ${result.result}`;
              } catch {
                return "Employer added. Initial refresh failed.";
              }
            });
          }}>
            <fieldset
              disabled={busy}
              className="career-fields discover-source-fields"
            >
              <label className="career-wide">
                Employer presets
                <select
                  value=""
                  onChange={event => {
                    const employer = EMPLOYERS.find(
                      item => item.company === event.target.value,
                    );

                    if (!employer) return;

                    setCompany(employer.company);
                    setBoard(employer.board);
                    setSourceProvider(employer.provider);
                  }}
                >
                  <option value="">Choose an employer</option>
                  {EMPLOYERS.filter(employer =>
                    data.available_providers.includes(employer.provider),
                  ).map(employer => (
                    <option
                      key={employer.company}
                      value={employer.company}
                      disabled={data.sources.some(source =>
                        source.provider === employer.provider &&
                        source.board === employer.board
                      )}
                    >
                      {employer.company} · {employer.provider}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                Provider
                <select
                  value={sourceProvider}
                  onChange={event => setSourceProvider(
                    event.target.value as Provider,
                  )}
                >
                  {data.available_providers.filter(provider =>
                    !Object.values(MARKETPLACES).includes(provider),
                  ).map(provider => (
                    <option key={provider} value={provider}>
                      {provider}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                Company name
                <input
                  required
                  maxLength={160}
                  value={company}
                  onChange={event => setCompany(event.target.value)}
                />
              </label>

              <label>
                Board identifier or supported career URL
                <input
                  required
                  maxLength={2000}
                  value={board}
                  placeholder="company-name or supported board URL"
                  onChange={event => setBoard(event.target.value)}
                />
              </label>

              <label className="career-wide discover-fetch-option">
                <input
                  type="checkbox"
                  checked={fetchOnAdd}
                  onChange={event => setFetchOnAdd(event.target.checked)}
                />
                <span>Fetch public jobs immediately after adding</span>
              </label>

              <div className="career-wide fw-actions">
                <button
                  type="submit"
                  className="secondary-button fw-primary"
                  disabled={
                    data.sources.length >= 100 ||
                    !company.trim() ||
                    !board.trim()
                  }
                >
                  {fetchOnAdd ? "Add and fetch jobs" : "Add employer board"}
                </button>
              </div>
            </fieldset>
          </form>

          </details>

          <h3>Configured sources ({data.sources.length})</h3>

          {!data.sources.length && (
            <p className="muted">No sources configured yet.</p>
          )}

          <div className="job-sources-list">
            {data.sources.map(source => (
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
