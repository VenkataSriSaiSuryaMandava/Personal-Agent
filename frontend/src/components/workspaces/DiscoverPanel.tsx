"use client";

import {
  useEffect,
  useRef,
  useState,
} from "react";

import {
  Search,
  Building2,
  ExternalLink,
  RefreshCw,
  MapPin,
  Settings2,
  BriefcaseBusiness,
} from "lucide-react";

import {
  listSources,
  refreshSource,
  listJobs,
  getJob,
  saveJob,
  safeJobLink,
  type ListingProvider,
  type RefreshReason,
  type Freshness,
  type JobSource,
  type JobListing,
  type JobDetail,
} from "@/lib/discovery";

import JobIntelligence from "./JobIntelligence";
import CareerMatchWorkflow from "./CareerMatchWorkflow";

import {
  createWorkflow,
  executeWorkflow,
  type WorkflowDetail,
} from "@/lib/workflows";
import JobImportPanel from "./JobImportPanel";
import ManualJobManager from "./ManualJobManager";

import "./DiscoverPanel.css";

const PROVIDERS: Record<ListingProvider, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  smartrecruiters: "SmartRecruiters",
  jobicy: "Jobicy",
  remoteok: "Remote OK",
  wwr: "We Work Remotely",
  manual: "Manual import",
};

const REFRESH_REASONS: Record<RefreshReason, string> = {
  provider_unavailable:
    "Provider unavailable or download rejected. Try again later.",
  response_rejected:
    "Unsupported provider response. Previous jobs preserved.",
  board_limit:
    "Board exceeds 1,000 listings. Previous jobs preserved.",
  cache_limit:
    "Local job storage limit reached. Previous jobs preserved.",
};

function dateLabel(value: number | null) {
  return value === null
    ? "Never"
    : new Date(value * 1000).toLocaleString();
}

function externalSearch(
  provider: "linkedin" | "indeed",
  search: string,
) {
  const url = new URL(
    provider === "linkedin"
      ? "https://www.linkedin.com/jobs/search/"
      : "https://www.indeed.com/jobs",
  );

  url.searchParams.set(
    provider === "linkedin" ? "keywords" : "q",
    search,
  );

  return url.href;
}

export default function DiscoverPanel({
  onSaved,
  startImport = false,
  onManageSources,
  onOpenApplications,
}: {
  onSaved: () => void;
  startImport?: boolean;
  onManageSources: () => void;
  onOpenApplications: () => void;
}) {
  const [sources, setSources] = useState<JobSource[]>([]);
  const [jobs, setJobs] = useState<JobListing[]>([]);
  const [selected, setSelected] = useState<JobDetail | null>(null);

  const [importAssessment, setImportAssessment] =
    useState<WorkflowDetail | null>(null);

  const [showImport, setShowImport] = useState(startImport);

  const importDialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = importDialog.current;
    if (!dialog) return;

    if (showImport && !dialog.open) {
      dialog.showModal();
    } else if (!showImport && dialog.open) {
      dialog.close();
    }
  }, [showImport]);

  const [search, setSearch] = useState("");
  const [location, setLocation] = useState("");
  const [freshness, setFreshness] = useState<Freshness>("all");
  const [appliedLocation, setAppliedLocation] = useState("");
  const [appliedFreshness, setAppliedFreshness] =
    useState<Freshness>("all");
  const [provider, setProvider] = useState<ListingProvider | "">("");

  const [appliedSearch, setAppliedSearch] = useState("");
  const [appliedProvider, setAppliedProvider] =
    useState<ListingProvider | "">("");

  const [nextOffset, setNextOffset] =
    useState<number | null>(null);

  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [progress, setProgress] = useState("");

  const detailPane = useRef<HTMLDivElement>(null);

  useEffect(() => {
    detailPane.current?.scrollTo({ top: 0 });
  }, [selected?.id]);

  const mounted = useRef(false);
  const operation = useRef(false);

  useEffect(() => {
    let active = true;

    mounted.current = true;

    Promise.all([
      listSources(),
      listJobs(),
    ]).then(([sourceData, page]) => {
      if (!active) return;

      setSources(sourceData);
      setJobs(page.jobs);
      setNextOffset(page.next_offset);
    }).catch(failure => {
      if (active) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Discovery unavailable.",
        );
      }
    }).finally(() => {
      if (active) setBusy(false);
    });

    return () => {
      active = false;
      mounted.current = false;
    };
  }, []);

  async function perform(action: () => Promise<void>) {
    if (busy || operation.current) return;

    operation.current = true;
    setBusy(true);
    setError("");
    setNotice("");

    try {
      await action();
    } catch (failure) {
      if (mounted.current) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Discovery operation failed.",
        );
      }
    } finally {
      operation.current = false;

      if (mounted.current) {
        setBusy(false);
        setProgress("");
      }
    }
  }

  async function loadJobs(
    query = appliedSearch,
    filter = appliedProvider,
    offset = 0,
    locationFilter = appliedLocation,
    freshnessFilter = appliedFreshness,
  ) {
    const page = await listJobs(
      query, filter, offset, locationFilter, freshnessFilter,
    );

    if (!mounted.current) return;

    setAppliedSearch(query);
    setAppliedProvider(filter);
    setAppliedLocation(locationFilter);
    setAppliedFreshness(freshnessFilter);

    setJobs(previous => {
      if (!offset) return page.jobs;

      const existing = new Set(
        previous.map(job => job.id),
      );

      return [
        ...previous,
        ...page.jobs.filter(job => !existing.has(job.id)),
      ];
    });

    setNextOffset(page.next_offset);

    if (!offset) setSelected(null);
  }

  async function reload() {
    const result = await listSources();

    if (!mounted.current) return;

    setSources(result);
    await loadJobs();
  }

  async function refreshBoards(
    records: JobSource[],
    force: boolean,
  ) {
    const issues: string[] = [];
    const outcomes = {
      success: 0,
      cached: 0,
      cooldown: 0,
      failed: 0,
      limited: 0,
    };

    const enabled = records.filter(source => source.enabled);

    for (let index = 0; index < enabled.length; index += 3) {
      if (!mounted.current) return;

      setProgress(
        `Refreshing ${index + 1}–${Math.min(
          index + 3, enabled.length,
        )} of ${enabled.length} boards`,
      );

      const results = await Promise.allSettled(
        enabled.slice(index, index + 3)
          .map(source => refreshSource(source, force)),
      );

      for (const [position, result] of results.entries()) {
        const source = enabled[index + position];

        if (result.status === "fulfilled") {
          outcomes[result.value.result] += 1;

          const reason = result.value.reason;

          if (reason && Object.hasOwn(REFRESH_REASONS, reason)) {
            issues.push(
              `${source.company}: ${REFRESH_REASONS[reason]}`,
            );
          }
        } else {
          outcomes.failed += 1;

          issues.push(
            `${source.company}: Refresh denied, busy or unavailable.`,
          );
        }
      }
    }

    if (!mounted.current) return;

    await reload();

    if (mounted.current) {
      setNotice(
        `Updated: ${outcomes.success}. ` +
        `Already current: ${outcomes.cached}. ` +
        `Recently checked: ${outcomes.cooldown}. ` +
        `Failed: ${outcomes.failed}. ` +
        `Limited: ${outcomes.limited}.` +
        (issues.length ? "\n" + issues.join("\n") : ""),
      );
    }
  }

  async function saveOpportunity(job: JobListing) {
    const result = await saveJob(job.id);

    if (!mounted.current) return;

    onSaved();

    setJobs(previous => previous.map(item =>
      item.id === job.id
        ? {
            ...item,
            application_id: result.application_id,
          }
        : item,
    ));

    setSelected(previous =>
      previous?.id === job.id
        ? {
            ...previous,
            application_id: result.application_id,
          }
        : previous,
    );

    const message = result.created
      ? "Job saved to Applications."
      : "Job already exists in Applications.";

    setNotice(message);

    try {
      const detail = await getJob(job.id);

      if (!mounted.current) return;

      const associated = new Set(
        (detail.related_sources ?? [])
          .filter(source => source.saved && source.listing_id)
          .map(source => source.listing_id),
      );

      associated.add(job.id);

      setJobs(previous => previous.map(item =>
        associated.has(item.id)
          ? {
              ...item,
              application_id: result.application_id,
            }
          : item,
      ));

      setSelected(previous =>
        previous?.id === job.id
          ? detail
          : previous,
      );
    } catch {
      if (mounted.current) {
        setNotice(message + " Refresh to update source details.");
      }
    }
  }

  const enabledCount = sources.filter(
    source => source.enabled,
  ).length;

  const latestRefresh = Math.max(
    0,
    ...sources.map(source => source.last_success_at ?? 0),
  );

  return (
    <section className="panel career-panel discover-panel">
      <div className="discover-heading">
        <div className="career-panel-heading">
          <h2>Discover opportunities</h2>
          <p className="muted">
            Search configured job sources. Results are cached
            locally and do not cover the entire job market.
          </p>
        </div>

        <div className="job-import-actions">
          <button
            type="button"
            className="secondary-button fw-primary"
            disabled={busy}
            aria-expanded={showImport}
            aria-controls="career-job-import"
            onClick={() => setShowImport(value => !value)}
          >
            {showImport ? "Close import" : "+ Add job URL"}
          </button>

          <button
            type="button"
            className="secondary-button"
            disabled={busy}
            onClick={onManageSources}
          >
            <Settings2 size={16}/>
            Manage sources
          </button>
        </div>
      </div>

      <dialog
        ref={importDialog}
        className="career-import-dialog"
        aria-labelledby="job-import-heading"
        onCancel={event => {
          event.preventDefault();
          if (!busy) setShowImport(false);
        }}
      >
        <div className="career-import-dialog-top">
          <span>NEW OPPORTUNITY</span>
          <button
            type="button"
            className="secondary-button"
            disabled={busy}
            onClick={() => setShowImport(false)}
          >
            Close
          </button>
        </div>

      {showImport && (
        <JobImportPanel
          disabled={busy}
          onManageSources={onManageSources}
          runOperation={perform}
          onImported={async (job, created) => {
            if (!mounted.current) return;

            setSearch("");
            setProvider("");
            setLocation("");
            setFreshness("all");

            await loadJobs("", "", 0, "", "all");

            if (!mounted.current) return;

            setSelected(job);
            setShowImport(false);

            setImportAssessment(null);

            const message = created
              ? "Job imported."
              : "Existing opportunity opened. No duplicate created.";

            setNotice(message + " Analyzing compatibility…");

            try {
              const assessment = await createWorkflow(
                "match_listing",
                job.id,
                crypto.randomUUID(),
              );

              if (
                assessment.target_id !== job.id ||
                assessment.workflow_type !== "match_listing"
              ) {
                throw new Error("Unexpected assessment target.");
              }

              const result = await executeWorkflow(
                assessment.id,
              );

              if (
                result.target_id !== job.id ||
                result.workflow_type !== "match_listing"
              ) {
                throw new Error("Unexpected assessment target.");
              }

              if (!mounted.current) return;

              setImportAssessment(result);

              setNotice(
                message + (
                  result.status === "completed"
                    ? " Compatibility assessment completed."
                    : " Review the recorded assessment status."
                )
              );
            } catch {
              if (!mounted.current) return;

              setNotice(
                message +
                " Automatic assessment unavailable. " +
                "Run or recover it from Compatibility."
              );
            }
          }}
        />
      )}

      </dialog>

      <div className="career-metrics discover-metrics career-compact-metrics">
        <div className="career-metric">
          <span>Loaded opportunities</span>
          <strong>{jobs.length}</strong>
        </div>

        <div className="career-metric">
          <span>Enabled boards</span>
          <strong>{enabledCount} / {sources.length}</strong>
        </div>

        <div className="career-metric">
          <span>Latest successful refresh</span>
          <strong>
            {dateLabel(latestRefresh || null)}
          </strong>
        </div>
      </div>

      {error && (
        <p className="notice error-notice" role="alert">
          {error}
        </p>
      )}

      {notice && (
        <p className="notice discover-notice" role="status">{notice}</p>
      )}

      {progress && (
        <p role="status" className="muted">{progress}</p>
      )}

      <details className="career-filter-box" open>
        <summary>Search and filters</summary>
      <form
        className="discover-search"
        onSubmit={event => {
          event.preventDefault();

          void perform(() =>
            loadJobs(
              search.trim(), provider, 0, location, freshness,
            ),
          );
        }}
      >
        <label>
          Search opportunities
          <input
            value={search}
            maxLength={200}
            placeholder="e.g. Python software engineer"
            onChange={event => setSearch(event.target.value)}
          />
        </label>

        <label>
          Provider
          <select
            value={provider}
            onChange={event => setProvider(
              event.target.value as ListingProvider | "",
            )}
          >
            <option value="">All sources</option>

            {Object.entries(PROVIDERS).filter(
              ([key]) =>
                !["jobicy", "remoteok", "wwr"].includes(key) ||
                sources.some(source => source.provider === key),
            )
              .map(([key, value]) => (
                <option key={key} value={key}>
                  {value}
                </option>
              ))}
          </select>
        </label>

        <label>
          Location
          <input
            value={location}
            maxLength={200}
            placeholder="City, region or country"
            onChange={event => setLocation(event.target.value)}
          />
        </label>

        <label>
          Last checked
          <select
            value={freshness}
            onChange={event => setFreshness(
              event.target.value as Freshness,
            )}
          >
            <option value="all">Any time</option>
            <option value="fresh">Within 6 hours</option>
            <option value="stale">Needs refresh</option>
          </select>
        </label>

        <button
          type="submit"
          className="secondary-button fw-primary"
          disabled={busy}
        >
          <Search size={16}/>
          Search
        </button>

        <button
          type="button"
          className="secondary-button"
          disabled={busy}
          onClick={() => {
            setSearch("");
            setProvider("");
            setLocation("");
            setFreshness("all");

            void perform(() => loadJobs("", "", 0, "", "all"));
          }}
        >
          Clear filters
        </button>
      </form>
      </details>

      <div className="discover-toolbar">
        <button
          className="secondary-button"
          disabled={busy || !enabledCount}
          onClick={() => void perform(
            () => refreshBoards(sources, false),
          )}
        >
          <RefreshCw size={16}/>
          Update older results
        </button>

        <button
          className="secondary-button"
          disabled={busy || !enabledCount}
          onClick={() => void perform(
            () => refreshBoards(sources, true),
          )}
        >
          Refresh all
        </button>

        <button
          className="secondary-button"
          disabled={busy}
          onClick={() => void perform(reload)}
        >
          Reload results
        </button>
      </div>

      {!busy && jobs.length === 0 && (
        <div className="career-empty">
          <BriefcaseBusiness size={30}/>
          <h3>
            {enabledCount
              ? "No matching opportunities"
              : "Configure a job source"}
          </h3>
          <p className="muted">
            {enabledCount
              ? "Refresh your sources or adjust the search."
              : "Open Job Sources to add and refresh a supported source."}
          </p>
        </div>
      )}

      <div className="career-discovery-split">

      <div className="career-detail-pane" ref={detailPane}>
      {!selected && (
        <div className="career-selection-empty">
          <BriefcaseBusiness size={32}/>
          <h3>Select an opportunity</h3>
          <p className="muted">
            Choose a job to review its description,
            compatibility and application actions.
          </p>
        </div>
      )}

      {selected && (
        <section className="career-group discover-detail">
          <div className="discover-heading">
            <div>
              <h3>{selected.title}</h3>
              <p className="muted">{selected.company}</p>
              <p className="muted">
                Source: {PROVIDERS[selected.provider]}
              </p>

              {selected.provider === "manual" && (
                <>
                  <p className="muted">
                    User-provided information.
                    Posting availability is not verified.
                  </p>
                  <p style={{ overflowWrap: "anywhere" }}>
                    Original reference: {selected.posting_url}
                  </p>
                </>
              )}
              {safeJobLink(
                selected.posting_url,
                selected.provider,
                selected.board,
                selected.external_id,
              ) && (
                <a
                  className="secondary-button"
                  href={safeJobLink(
                    selected.posting_url,
                    selected.provider,
                    selected.board,
                    selected.external_id,
                  ) ?? undefined}
                  target="_blank"
                  rel="noopener noreferrer"
                  referrerPolicy="no-referrer"
                >
                  View on {PROVIDERS[selected.provider]}
                  <ExternalLink size={15}/>
                </a>
              )}
            </div>

            <button
              className="secondary-button"
              onClick={() => setSelected(null)}
            >
              Close details
            </button>
          </div>

          <div className="career-primary-actions">
          <button
            className="secondary-button fw-primary"
            disabled={busy || !!selected.application_id}
            onClick={() => void perform(
              () => saveOpportunity(selected),
            )}
          >
            {selected.application_id
              ? "Saved to Applications"
              : "Save to Applications"}
          </button>

          {selected.application_id && (
            <button
              type="button"
              className="secondary-button"
              disabled={busy}
              onClick={onOpenApplications}
            >
              Open Applications
            </button>
          )}
          </div>

          {selected.association_conflict && (
            <p role="alert">
              Conflicting saved applications were found for
              related listings. Existing applications have
              been preserved. Review them before saving again.
            </p>
          )}

          <section className="career-analysis-section">
            <h3>Compatibility and job analysis</h3>
            <p className="muted">
              Compare this opportunity with your profile
              and active master resume.
            </p>

          <JobIntelligence
            key={`${selected.id}:${selected.last_seen_at}`}
            job={selected}
            disabled={busy}
          />

          <CareerMatchWorkflow
            key={
              selected.id + ":" +
              selected.last_seen_at + ":" +
              (importAssessment?.target_id === selected.id
                ? importAssessment.id
                : "manual")
            }
            initialAssessment={
              importAssessment?.target_id === selected.id
                ? importAssessment
                : null
            }
            listingId={selected.id}
            disabled={busy}
            runOperation={perform}
          />
          </section>

          {(selected.imported_references ?? []).length > 0 && (
            <details className="career-group">
              <summary>
                Submitted URLs ({selected.imported_references?.length})
              </summary>

              <p className="muted">
                Original references submitted by you.
                These do not establish employer verification
                or current posting availability.
              </p>

              {selected.imported_references?.map(reference => (
                <p
                  key={reference.original_url}
                  style={{ overflowWrap: "anywhere" }}
                >
                  {reference.original_url}
                </p>
              ))}

              {selected.imported_references_truncated && (
                <p className="muted">
                  Additional submitted references are not shown.
                </p>
              )}
            </details>
          )}

          {(selected.related_sources ?? []).length > 0 && (
            <details className="career-group">
              <summary>
                Source provenance (
                {selected.related_sources?.length})
              </summary>

              <p className="muted">
                Original posting references and saved source
                associations. A saved link does not confirm
                that the posting is still open.
              </p>

              {(selected.related_sources ?? []).map(source => {
                const link = safeJobLink(
                  source.posting_url,
                  source.provider,
                  source.board,
                  source.external_id,
                );

                const savedLink = safeJobLink(
                  source.saved_posting_url ?? "",
                  source.provider,
                  source.board,
                  source.external_id,
                );

                return (
                  <div
                    className="discover-heading"
                    key={`${source.provider}:${source.board}:${source.external_id}`}
                  >
                    <div>
                      <strong>{PROVIDERS[source.provider] ?? source.provider}</strong>
                      <p className="muted">
                        {source.board}
                        {source.saved ? " · Saved association" : ""}
                        {source.last_seen_at === null
                          ? " · Historical source"
                          : ""}
                      </p>
                      {!link && (
                        <p
                          className="muted"
                          style={{ overflowWrap: "anywhere" }}
                        >
                          {source.provider === "manual"
                            ? source.posting_url ||
                              source.saved_posting_url ||
                              "Original URL unavailable"
                            : "Original URL unavailable"}
                        </p>
                      )}
                    </div>

                    <div>
                      {source.listing_id &&
                        source.listing_id !== selected.id && (
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy}
                            onClick={() => {
                              const id = source.listing_id;
                              if (!id) return;

                              void perform(async () => {
                                const detail = await getJob(id);

                                if (mounted.current) {
                                  setSelected(detail);
                                }
                              });
                            }}
                          >
                            Open related listing
                          </button>
                        )}

                      {link && (
                        <a
                          className="secondary-button"
                          href={link}
                          target="_blank"
                          rel="noopener noreferrer"
                          referrerPolicy="no-referrer"
                        >
                          Original posting
                          <ExternalLink size={14}/>
                        </a>
                      )}

                      {savedLink && savedLink !== link && (
                        <a
                          className="secondary-button"
                          href={savedLink}
                          target="_blank"
                          rel="noopener noreferrer"
                          referrerPolicy="no-referrer"
                        >
                          Previously saved posting
                          <ExternalLink size={14}/>
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}

              {selected.related_sources_truncated && (
                <p className="muted">
                  Additional source references are not shown.
                </p>
              )}
            </details>
          )}

          {selected.provider === "manual" && (
            <ManualJobManager
              key={`${selected.id}:${selected.edit_token}`}
              job={selected}
              disabled={busy}
              runOperation={perform}
              onUpdated={async job => {
                if (!mounted.current) return;

                setSelected(job);

                try {
                  await loadJobs();

                  if (!mounted.current) return;

                  setSelected(job);
                  setNotice("Manual job details updated.");
                } catch {
                  if (!mounted.current) return;

                  setSelected(job);
                  setNotice(
                    "Job updated. Refresh the results list.",
                  );
                }
              }}
              onDeleted={async () => {
                if (!mounted.current) return;

                setSelected(null);

                try {
                  await loadJobs();

                  if (!mounted.current) return;

                  setNotice(
                    "Imported listing removed. Saved applications retained.",
                  );
                } catch {
                  if (!mounted.current) return;

                  setNotice(
                    "Listing removed. Refresh the results list.",
                  );
                }
              }}
            />
          )}



          <section className="career-description-section">
            <h3>Job description</h3>
          <p className="discover-description">
            {selected.description || "No description supplied."}
          </p>
          </section>





        </section>
      )}

      </div>

      <div className="career-result-pane">
        <div className="career-result-heading">
          <strong>Opportunities</strong>
          <span className="muted">{jobs.length} loaded</span>
        </div>

      <div className="discover-results">
        {jobs.map(job => {

          return (
            <article
              className={`discover-job ${
                selected?.id === job.id ? "career-job-selected" : ""
              }`}
              key={job.id}
            >
              <div className="discover-job-heading">
                <div className="discover-job-icon">
                  <Building2 size={24}/>
                </div>

                <div className="discover-job-title">
                  <h3>
                    <button
                      type="button"
                      className="career-job-select"
                      aria-pressed={selected?.id === job.id}
                      disabled={busy}
                      onClick={() => void perform(async () => {
                        const detail = await getJob(job.id);
                        if (mounted.current) setSelected(detail);
                      })}
                    >
                      {job.title}
                    </button>
                  </h3>
                  <p>{job.company}</p>

                  <p className="muted discover-location">
                    <MapPin size={14}/>
                    {job.location || "Location not specified"}
                  </p>
                </div>
              </div>

              <div className="discover-tags">
                <span className="discover-tag">
                  {["jobicy", "remoteok", "wwr"].includes(job.provider)
                    ? `Source: ${PROVIDERS[job.provider]}`
                    : PROVIDERS[job.provider]}
                </span>

                <span className="discover-tag">
                  {job.work_mode === "unknown"
                    ? "Work arrangement unknown"
                    : job.work_mode}
                </span>

                {(job.matching_source_count ?? 0) > 1 && (
                  <span className="discover-tag">
                    {job.matching_source_count} matching source records
                  </span>
                )}

                {job.employment_type && (
                  <span className="discover-tag">
                    {job.employment_type}
                  </span>
                )}

                {job.stale && (
                  <span className="discover-tag discover-stale">
                    Needs refresh
                  </span>
                )}

                {["failed", "limited"].includes(job.last_result) && (
                  <span className="discover-tag discover-stale">
                    Refresh incomplete
                  </span>
                )}

                {job.application_id && (
                  <span className="discover-tag">
                    Saved to Applications
                  </span>
                )}
              </div>

              <p className="muted">
                Last seen: {dateLabel(job.last_seen_at)}
              </p>

            </article>
          );
        })}
      </div>

      {nextOffset !== null && (
        <button
          className="secondary-button"
          disabled={busy}
          onClick={() => void perform(
            () => loadJobs(
              appliedSearch,
              appliedProvider,
              nextOffset,
            ),
          )}
        >
          Load more opportunities
        </button>
      )}

      </div>
      </div>

      <details className="career-external-platforms">
        <summary>Search additional job platforms</summary>

        <p className="muted">
          Opens external searches. Aegis does not scrape these
          platforms or submit applications.
        </p>

        <div className="fw-actions">
          <a
            className="secondary-button"
            href={externalSearch("linkedin", search)}
            target="_blank"
            rel="noopener noreferrer"
            referrerPolicy="no-referrer"
          >
            LinkedIn Jobs <ExternalLink size={15}/>
          </a>

          <a
            className="secondary-button"
            href={externalSearch("indeed", search)}
            target="_blank"
            rel="noopener noreferrer"
            referrerPolicy="no-referrer"
          >
            Indeed <ExternalLink size={15}/>
          </a>
        </div>
      </details>
    </section>
  );
}
