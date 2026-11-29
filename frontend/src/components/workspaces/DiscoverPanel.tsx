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
  getSavedRecommendations,
  evaluateSavedRecommendations,
  saveRecommendationFeedback,
  type SavedRecommendationResult,
  type SavedRecommendationFeedback,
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

import {
  rankLoadedJobs,
  type RecommendationEvidence,
  type RecommendationPreferences,
} from "@/lib/recommendation-ranking";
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

  url.searchParams.set("location", "United States");

  if (provider === "indeed") {
    url.searchParams.delete("location");
    url.searchParams.set("l", "United States");
  }

  return url.href;
}

export default function DiscoverPanel({
  onSaved,
  startImport = false,
  publicMode = false,
  onManageSources,
  onOpenApplications,
}: {
  onSaved: () => void;
  startImport?: boolean;
  publicMode?: boolean;
  onManageSources: () => void;
  onOpenApplications: () => void;
}) {
  const [sources, setSources] = useState<JobSource[]>([]);
  const [jobs, setJobs] = useState<JobListing[]>([]);
  const [savedFilter, setSavedFilter] =
    useState<"all" | "saved" | "unsaved">("all");

  const [recommendations, setRecommendations] =
    useState<Record<string, RecommendationEvidence>>({});

  const [savedRecommendation, setSavedRecommendation] =
    useState<SavedRecommendationResult | null>(null);

  const [recommendationOrder, setRecommendationOrder] =
    useState(false);

  const [recommendationPreferences, setRecommendationPreferences] =
    useState<RecommendationPreferences>({});

  const [feedbackJob, setFeedbackJob] = useState("");

  const [dismissedJobs, setDismissedJobs] =
    useState<string[]>([]);

  const [showDismissed, setShowDismissed] =
    useState(false);

  const [recommendationSummary, setRecommendationSummary] =
    useState("");

  const filteredJobs = jobs.filter(job =>
    savedFilter === "all" ||
    (savedFilter === "saved"
      ? !!job.application_id
      : !job.application_id)
  );

  const feedbackFilteredJobs = recommendationOrder
    ? filteredJobs.filter(job =>
        showDismissed
          ? dismissedJobs.includes(String(job.id))
          : !dismissedJobs.includes(String(job.id))
      )
    : filteredJobs;

  const visibleJobs = recommendationOrder
    ? rankLoadedJobs(
        feedbackFilteredJobs,
        recommendations,
        recommendationPreferences,
      )
    : feedbackFilteredJobs;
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
  const [role, setRole] = useState("");
  const [company, setCompany] = useState("");
  const [experience, setExperience] = useState("all");
  const [workMode, setWorkMode] = useState("all");
  const [employmentType, setEmploymentType] = useState("all");
  const [posted, setPosted] = useState("all");
  const [sponsorship, setSponsorship] = useState("all");
  const [salaryMin, setSalaryMin] = useState("");
  const [salaryMax, setSalaryMax] = useState("");
  const [industry, setIndustry] = useState("");
  const [appliedFilters, setAppliedFilters] = useState({
    role: "", company: "", experience: "all",
    work_mode: "all", employment_type: "all", posted: "all", sponsorship: "all", salary_min: "", salary_max: "", industry: "",
  });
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

  useEffect(() => {
    if (
      publicMode ||
      !recommendationOrder ||
      !savedRecommendation?.saved
    ) return;

    let active = true;

    const verify = async () => {
      if (operation.current) return;

      try {
        const result = await getSavedRecommendations();

        if (!active || operation.current) return;

        if (
          !result.saved ||
          result.stale ||
          result.saved.revision !==
            savedRecommendation.saved?.revision
        ) {
          setRecommendationOrder(false);
          setRecommendations({});
          setRecommendationSummary(
            "Saved recommendation evidence changed. Restore or rank again.",
          );
          setSavedRecommendation(result);
        }
      } catch {
        if (active && !operation.current) {
          setRecommendationOrder(false);
          setRecommendations({});
          setRecommendationSummary(
            "Recommendation verification unavailable. Restore before using scores.",
          );
        }
      }
    };

    window.addEventListener("focus", verify);

    return () => {
      active = false;
      window.removeEventListener("focus", verify);
    };
  }, [
    publicMode,
    recommendationOrder,
    savedRecommendation,
  ]);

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

  function applySavedRecommendations(
    result: SavedRecommendationResult,
  ) {
    setSavedRecommendation(result);
    setRecommendations({});
    setRecommendationOrder(false);
    setDismissedJobs([]);
    setShowDismissed(false);
    setRecommendationPreferences({});
    setFeedbackJob("");

    if (!result.saved) {
      setRecommendationSummary(
        "No saved recommendation evaluation.",
      );
      return;
    }

    if (result.stale) {
      setRecommendationSummary(
        "Saved recommendations are stale. Rank again using current evidence.",
      );
      return;
    }

    const snapshot = result.saved.snapshot;

    const evidence: Record<
      string, RecommendationEvidence
    > = {};

    const preferences: RecommendationPreferences = {};
    const dismissed: string[] = [];

    for (const item of snapshot.candidates) {
      evidence[item.id] = {
        score: item.score,
        coverage: item.coverage,
        profileRevision:
          snapshot.evidence.profile_revision,
        resumeRevision:
          snapshot.evidence.resume_revision,
        listingLastSeen: 0,
        algorithmVersion: snapshot.ranking_version,
      };
    }

    for (const [id, feedback] of Object.entries(
      snapshot.feedback,
    )) {
      if (feedback.dismissed) dismissed.push(id);

      if (feedback.preference !== 0) {
        preferences[id] = feedback.preference;
      }
    }

    setRecommendations(evidence);
    setRecommendationPreferences(preferences);
    setDismissedJobs(dismissed);
    setRecommendationOrder(true);

    const scored = snapshot.candidates.filter(
      item => item.score !== null,
    ).length;

    const overlap = jobs.filter(
      job => evidence[job.id],
    ).length;

    setRecommendationSummary(
      `${scored} scored · ` +
      `${snapshot.candidates.length - scored} insufficient evidence · ` +
      `${overlap} evaluated opportunities in the current results.`,
    );
  }

  async function recommendLoadedJobs() {
    if (publicMode) return;

    const candidates = jobs.slice(0, 30);

    if (!candidates.length) {
      setRecommendationSummary(
        "Search for opportunities before ranking them.",
      );
      return;
    }

    setProgress("Evaluating and saving local recommendations");

    const previous = await getSavedRecommendations();

    const result = await evaluateSavedRecommendations(
      candidates.map(job => job.id),
      previous.saved?.revision ?? 0,
    );

    if (!mounted.current) return;

    applySavedRecommendations(result);
  }

  async function restoreSavedRecommendations() {
    if (publicMode) return;

    const result = await getSavedRecommendations();

    if (!mounted.current) return;

    applySavedRecommendations(result);
  }

  async function persistRecommendationFeedback() {
    if (
      publicMode ||
      !savedRecommendation?.saved ||
      savedRecommendation.stale
    ) return;

    const current = await getSavedRecommendations();

    if (!mounted.current) return;

    if (
      !current.saved ||
      current.stale ||
      current.saved.revision !==
        savedRecommendation.saved.revision
    ) {
      applySavedRecommendations(current);

      throw new Error(
        "Saved recommendations changed. Review current results.",
      );
    }

    const feedback: SavedRecommendationFeedback = {};

    for (const item of current.saved.snapshot.candidates) {
      const dismissed = dismissedJobs.includes(item.id);

      const preference =
        recommendationPreferences[item.id] ?? 0;

      if (dismissed || preference !== 0) {
        feedback[item.id] = {
          dismissed,
          preference,
        };
      }
    }

    const result = await saveRecommendationFeedback(
      feedback,
      current.saved.revision,
    );

    if (!mounted.current) return;

    applySavedRecommendations(result);
    setNotice("Recommendation feedback saved.");
  }

  async function loadJobs(
    query = appliedSearch,
    filter = appliedProvider,
    offset = 0,
    locationFilter = appliedLocation,
    freshnessFilter = appliedFreshness,
    filters = appliedFilters,
  ) {
    const page = await listJobs(
      query, filter, offset, locationFilter, freshnessFilter,
      filters,
    );

    if (!mounted.current) return;

    setAppliedFilters(filters);
    setRecommendations({});
    setRecommendationOrder(false);
    setRecommendationSummary("");

    setDismissedJobs([]);
    setShowDismissed(false);

    setRecommendationPreferences({});
    setFeedbackJob("");

    setSavedRecommendation(null);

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

    if (!offset) {
      setSelected(null);
      setSavedFilter("all");
    }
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
          <h2>Discover US opportunities</h2>
          <p className="muted">
            Browse locally cached US opportunities.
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

            setRole("");
            setCompany("");
            setExperience("all");
            setWorkMode("all");
            setEmploymentType("all");
            setPosted("all");
            setSponsorship("all");
            setSalaryMin("");
            setSalaryMax("");
            setIndustry("");

            await loadJobs("", "", 0, "", "all", {
              role: "", company: "", experience: "all",
    work_mode: "all", employment_type: "all", posted: "all", sponsorship: "all", salary_min: "", salary_max: "", industry: "",
            });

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

      <details className="discovery-source-summary">
        <summary>
          {jobs.length} loaded · {enabledCount} enabled boards
        </summary>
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

      </details>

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
              {
                role, company, experience,
                work_mode: workMode,
                employment_type: employmentType,
                posted,
                sponsorship,
                salary_min: salaryMin,
                salary_max: salaryMax,
                industry: industry.trim(),
              },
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
          Role name
          <input
            value={role}
            maxLength={200}
            placeholder="Software Engineer"
            onChange={event => setRole(event.target.value)}
          />
        </label>

        <label>
          Company
          <input
            value={company}
            maxLength={200}
            placeholder="Employer name"
            onChange={event => setCompany(event.target.value)}
          />
        </label>

        <label>
          Required experience
          <select
            value={experience}
            onChange={event => setExperience(event.target.value)}
          >
            <option value="all">Any experience</option>
            <option value="0-2">0–2 years</option>
            <option value="3-5">3–5 years</option>
            <option value="6-10">6–10 years</option>
            <option value="11+">11+ years</option>
            <option value="unknown">Not specified</option>
          </select>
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
            placeholder="US city or state"
            onChange={event => setLocation(event.target.value)}
          />
        </label>

        <label>
          Work arrangement
          <select
            value={workMode}
            onChange={event => setWorkMode(event.target.value)}
          >
            <option value="all">Any arrangement</option>
            <option value="remote">Remote</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">On-site</option>
            <option value="unknown">Not specified</option>
          </select>
        </label>

        <label>
          Employment type
          <select
            value={employmentType}
            onChange={event => setEmploymentType(event.target.value)}
          >
            <option value="all">Any employment type</option>
            <option value="full_time">Full-time</option>
            <option value="part_time">Part-time</option>
            <option value="contract">Contract</option>
            <option value="internship">Internship</option>
            <option value="temporary">Temporary</option>
            <option value="unknown">Not specified</option>
          </select>
        </label>

        <label>
          Date posted
          <select
            value={posted}
            onChange={event => setPosted(event.target.value)}
          >
            <option value="all">Any posting date</option>
            <option value="1">Past 24 hours</option>
            <option value="7">Past week</option>
            <option value="14">Past two weeks</option>
            <option value="30">Past month</option>
            <option value="unknown">Not specified</option>
          </select>
        </label>

        <label>
          Visa sponsorship
          <select
            value={sponsorship}
            onChange={event => setSponsorship(event.target.value)}
          >
            <option value="all">Any sponsorship status</option>
            <option value="available">Explicitly available</option>
            <option value="unavailable">Explicitly unavailable</option>
            <option value="unknown">Not established</option>
          </select>
        </label>

        <label>
          Minimum annual salary (USD)
          <input
            type="number"
            min={0}
            max={10000000}
            step={1}
            placeholder="Any minimum"
            value={salaryMin}
            onChange={event => setSalaryMin(event.target.value)}
          />
        </label>

        <label>
          Maximum annual salary (USD)
          <input
            type="number"
            min={0}
            max={10000000}
            step={1}
            placeholder="Any maximum"
            value={salaryMax}
            onChange={event => setSalaryMax(event.target.value)}
          />
        </label>

        <label>
          Industry (explicit listing evidence)
          <input
            value={industry}
            maxLength={100}
            placeholder="Technology"
            onChange={event => setIndustry(event.target.value)}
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

            setRole("");
            setCompany("");
            setExperience("all");
            setWorkMode("all");
            setEmploymentType("all");
            setPosted("all");
            setSponsorship("all");
            setSalaryMin("");
            setSalaryMax("");
            setIndustry("");

            void perform(() => loadJobs("", "", 0, "", "all", {
              role: "", company: "", experience: "all",
    work_mode: "all", employment_type: "all", posted: "all", sponsorship: "all", salary_min: "", salary_max: "", industry: "",
            }));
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
          <span className="muted">
            {visibleJobs.length} of {jobs.length} loaded
          </span>
        </div>

      <div className="discovery-result-controls">
        <div className="discover-toolbar">
          <button
            type="button"
            className="secondary-button"
            disabled={publicMode || busy || jobs.length === 0}
            onClick={() => void perform(recommendLoadedJobs)}
          >
            <BriefcaseBusiness size={16}/>
            Rank by my profile
          </button>

          {!publicMode && (
            <button
              type="button"
              className="secondary-button"
              disabled={busy}
              onClick={() =>
                void perform(restoreSavedRecommendations)
              }
            >
              Restore saved ranking
            </button>
          )}

          {!publicMode && recommendationOrder &&
            savedRecommendation?.saved &&
            !savedRecommendation.stale && (
              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={() =>
                  void perform(persistRecommendationFeedback)
                }
              >
                Save recommendation feedback
              </button>
            )}

          {recommendationOrder && (
            <button
              type="button"
              className="secondary-button"
              disabled={busy}
              onClick={() => {
                setRecommendationOrder(false);
                setRecommendations({});
                setRecommendationSummary("");
              }}
            >
              Restore search order
            </button>
          )}
        </div>

        {recommendationOrder && (
          <div className="discover-toolbar">
            <button
              type="button"
              className="secondary-button"
              disabled={busy || dismissedJobs.length === 0}
              onClick={() => setShowDismissed(value => !value)}
            >
              {showDismissed
                ? "Show recommendations"
                : `Show dismissed (${dismissedJobs.length})`}
            </button>

            {dismissedJobs.length > 0 && (
              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={() => {
                  setDismissedJobs([]);
                  setShowDismissed(false);
                }}
              >
                Restore all
              </button>
            )}
          </div>
        )}

        {recommendationSummary && (
          <div className="notice" role="status">
            <strong>Local compatibility recommendations</strong>
            <p>{recommendationSummary}</p>
            <p className="muted">
              Compatibility is not hiring probability or
              confirmation of eligibility. Re-rank after
              changing your resume or profile.
            </p>
          </div>
        )}

        <label>
          Application status (loaded results)
          <select
            value={savedFilter}
            onChange={event => setSavedFilter(
              event.target.value as
                "all" | "saved" | "unsaved",
            )}
          >
            <option value="all">All opportunities</option>
            <option value="unsaved">Not yet saved</option>
            <option value="saved">Saved to Applications</option>
          </select>
        </label>
      </div>

      {!busy && jobs.length > 0 &&
        visibleJobs.length === 0 && (
          <p className="muted" role="status">
            No loaded opportunities match this status.
            {nextOffset !== null &&
              " Load more results to continue browsing."}
          </p>
        )}

      {recommendationOrder && !showDismissed && (
        <div className="discovery-result-controls">
          <label>
            Recommendation feedback
            <select
              value={feedbackJob}
              disabled={busy}
              onChange={event => setFeedbackJob(event.target.value)}
            >
              <option value="">Select an evaluated opportunity</option>
              {visibleJobs
                .filter(job => recommendations[job.id])
                .map(job => (
                  <option key={job.id} value={String(job.id)}>
                    {job.title}
                    {recommendationPreferences[String(job.id)] === 1
                      ? " · Preferred"
                      : recommendationPreferences[String(job.id)] === -1
                        ? " · Lower priority"
                        : ""}
                  </option>
                ))}
            </select>
          </label>

          <div className="discover-toolbar">
            <button
              type="button"
              className="secondary-button"
              disabled={
                busy ||
                !feedbackJob ||
                !visibleJobs.some(
                  job => String(job.id) === feedbackJob &&
                    !!recommendations[job.id]
                )
              }
              onClick={() => {
                setRecommendationPreferences(previous => ({
                  ...previous,
                  [feedbackJob]: 1,
                }));
              }}
            >
              More like this
            </button>

            <button
              type="button"
              className="secondary-button"
              disabled={
                busy ||
                !feedbackJob ||
                !visibleJobs.some(
                  job => String(job.id) === feedbackJob &&
                    !!recommendations[job.id]
                )
              }
              onClick={() => {
                setRecommendationPreferences(previous => ({
                  ...previous,
                  [feedbackJob]: -1,
                }));
              }}
            >
              Less like this
            </button>

            <button
              type="button"
              className="secondary-button"
              disabled={
                busy ||
                !feedbackJob ||
                !recommendationPreferences[feedbackJob]
              }
              onClick={() => {
                setRecommendationPreferences(previous => {
                  const next = { ...previous };
                  delete next[feedbackJob];
                  return next;
                });
              }}
            >
              Undo feedback
            </button>

            <button
              type="button"
              className="secondary-button"
              disabled={
                busy ||
                Object.keys(recommendationPreferences).length === 0
              }
              onClick={() => {
                setRecommendationPreferences({});
                setFeedbackJob("");
              }}
            >
              Reset feedback
            </button>
          </div>

          <p className="muted">
            Feedback adjusts the priority of selected opportunities
            and similar job titles. Your compatibility score
            and Career profile remain unchanged.
          </p>
        </div>
      )}

      {recommendationOrder && visibleJobs.length > 0 && (
        <div className="discovery-result-controls">
          <label>
            {showDismissed
              ? "Restore opportunity"
              : "Dismiss opportunity"}
            <select
              value=""
              disabled={busy}
              onChange={event => {
                const id = event.target.value;
                if (!id) return;

                if (showDismissed) {
                  setDismissedJobs(previous =>
                    previous.filter(value => value !== id)
                  );
                } else {
                  setDismissedJobs(previous =>
                    previous.includes(id)
                      ? previous
                      : [...previous, id]
                  );
                }
              }}
            >
              <option value="">Select an opportunity</option>
              {visibleJobs
                .filter(job => recommendations[job.id])
                .map(job => (
                <option
                  key={job.id}
                  value={String(job.id)}
                >
                  {job.title}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      <div className="discover-results">
        {visibleJobs.map(job => {
          const recommendation = recommendations[job.id];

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
              {recommendationOrder && recommendation && (
                <small className="muted">
                  {" · "}
                  {recommendation.score === null
                    ? "Insufficient evidence"
                    : `${recommendation.score}% compatibility`}
                </small>
              )}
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
