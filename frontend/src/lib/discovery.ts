import { workspaceFetch } from "@/lib/session-client";
import type { JobIntelligenceResult } from "./matching";

export type Freshness = "all" | "fresh" | "stale";

export type Provider =
  "greenhouse" | "lever" | "ashby" | "smartrecruiters" |
  "jobicy" | "remoteok" | "wwr";

export type JobSourceInput = {
  provider: Provider;
  board: string;
  company: string;
  enabled: boolean;
};

export type JobSource = Omit<
  JobSourceInput, "enabled"
> & {
  id: string;
  enabled: number;
  revision: number;
  created_at: number;
  updated_at: number;
  last_attempt_at: number | null;
  last_success_at: number | null;
  last_result: "never" | "success" | "failed" | "limited";
};

export type ListingProvider = Provider | "manual";

export type JobListing = {
  id: string;
  source_id: string;
  external_id: string;
  title: string;
  company: string;
  source_company?: string;
  provider: ListingProvider;
  board: string;
  location: string;
  department: string;
  employment_type: string;
  work_mode: "unknown" | "remote" | "hybrid" | "onsite";
  posting_url: string;
  apply_url: string;
  published_at: number | null;
  first_seen_at: number;
  last_seen_at: number;
  last_success_at: number | null;
  last_result: JobSource["last_result"];
  application_id: string | null;
  stale: boolean;
  matching_source_count?: number;
  association_conflict?: boolean;
};

export type JobProvenance = {
  listing_id?: string;
  provider: ListingProvider;
  board: string;
  external_id: string;
  posting_url: string;
  saved: boolean;
  saved_posting_url?: string;
  last_seen_at: number | null;
};

export type JobDetail = JobListing & {
  intelligence?: PublicJobIntelligence;
  assessment_description?: string;
  edit_token?: string;
  imported_references_truncated?: boolean;
  imported_references?: {
    original_url: string;
    created_at: number;
  }[];
  description: string;
  is_open: number;
  related_sources?: JobProvenance[];
  related_sources_truncated?: boolean;
};

export type PublicJobIntelligence = {
  format_version?: string;
  status: string;
  source_url: string;
  retrieved_at: number;
  content_sha256: string;
  source: Record<string, string | number>;
  sections: { category: string; start_line: number; end_line: number; text: string }[];
  authorization_evidence: string[];
  model: string;
  usage: Record<string, number>;
};

export type PublicAnalysisAttempt = {
  status: string;
  reason?: string;
  requests: number;
  cached?: boolean;
  usage?: Record<string, number>;
};

export type JobPage = {
  jobs: JobListing[];
  next_offset: number | null;
};

export type RefreshReason =
  "provider_unavailable" |
  "response_rejected" |
  "board_limit" |
  "cache_limit";

export type RefreshResult = {
  reason?: RefreshReason;
  result:
    "success" | "cached" | "cooldown" |
    "failed" | "limited";
  count?: number;
  refreshed_at: number | null;
};

const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function validId(id: string) {
  if (!UUID.test(id)) {
    throw new Error("Invalid record ID.");
  }

  return id;
}

function revision(source: JobSource) {
  if (
    !Number.isSafeInteger(source.revision) ||
    source.revision < 1
  ) {
    throw new Error("Invalid source revision.");
  }

  return source.revision;
}

type Endpoint =
  "sources" | "source" | "jobs" | "job" | "match" | "recommendations" | "import" | "import/manage" | "resume-discovery" | "discovery/plan" | "discovery/execute";

function endpointPath(endpoint: Endpoint) {
  switch (endpoint) {
    case "sources":
      return "/api/agent/career/sources";
    case "source":
      return "/api/agent/career/source";
    case "jobs":
      return "/api/agent/career/jobs";
    case "job":
      return "/api/agent/career/job";
    case "discovery/plan":
      return "/api/agent/career/discovery/plan";
    case "discovery/execute":
      return "/api/agent/career/discovery/execute";
    case "resume-discovery":
      return "/api/agent/career/resume-discovery";
    case "recommendations":
      return "/api/agent/career/recommendations";
    case "match":
      return "/api/agent/career/match";
    case "import":
      return "/api/agent/career/import";
    case "import/manage":
      return "/api/agent/career/import/manage";
  }
}

async function request<T>(
  endpoint: Endpoint,
  method: "GET" | "POST" = "GET",
  payload?: object,
  query?: URLSearchParams,
): Promise<T> {
  const path = endpointPath(endpoint);

  const url = new URL(
    path, window.location.origin,
  );

  if (query) url.search = query.toString();

  if (
    url.origin !== window.location.origin ||
    url.pathname !== path
  ) {
    throw new Error("Invalid discovery endpoint.");
  }

  const response = await workspaceFetch(url, {
    method,
    body: payload
      ? JSON.stringify(payload)
      : undefined,
    headers: payload
      ? { "Content-Type": "application/json" }
      : undefined,
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(
      endpoint === "discovery/execute" ? 155000 :
      endpoint === "import" ? 95000 :
      endpoint === "resume-discovery" ? 65000 :
      endpoint === "source" ||
        endpoint === "import/manage" ||
        endpoint === "recommendations"
        ? 40000 : 15000,
    ),
  });

  if (response.status === 401) {
    window.dispatchEvent(
      new Event("aegis-session-expired"),
    );
  }

  if (!response.ok) {
    const messages: Record<number, string> = {
      401: "Session expired.",
      403: "Discovery access denied.",
      404: "Record no longer available.",
      409: "Source changed or limit reached. Refresh and retry.",
      413: "Request too large.",
      415: "Unsupported request type.",
      422: "Invalid discovery request.",
      429: "Operation busy. Try again shortly.",
      503: "Discovery temporarily unavailable.",
    };

    throw new Error(
      messages[response.status] ??
      "Discovery request failed.",
    );
  }

  return response.json() as Promise<T>;
}

export function getJobIntelligence(id: string) {
  return request<JobIntelligenceResult>(
    "match", "GET", undefined,
    new URLSearchParams({ id: validId(id) }),
  );
}

export type SourceCatalogEntry = {
  name: string;
  category: string;
  website: string;
  access: string;
  provider: string;
  board: string;
  limitation: string;
};

export type SourceDirectory = {
  sources: JobSource[];
  catalog: SourceCatalogEntry[];
  available_providers: Provider[];
  marketplace_access: boolean;
};

export function getSourceDirectory() {
  return request<SourceDirectory>("sources");
}

export async function listSources() {
  const data = await getSourceDirectory();
  return data.sources;
}

export function createSource(input: JobSourceInput) {
  return request<JobSource>(
    "sources", "POST", input,
  );
}

export function updateSource(
  source: JobSource,
  input: JobSourceInput,
) {
  return request<JobSource>("source", "POST", {
    id: validId(source.id),
    action: "update",
    expected_revision: revision(source),
    source: input,
  });
}

export function deleteSource(source: JobSource) {
  return request<{ deleted: boolean }>(
    "source", "POST", {
      id: validId(source.id),
      action: "delete",
      expected_revision: revision(source),
    },
  );
}

export function refreshSource(
  source: JobSource,
  force = false,
) {
  return request<RefreshResult>(
    "source", "POST", {
      id: validId(source.id),
      action: "refresh",
      expected_revision: revision(source),
      force,
    },
  );
}

export function listJobs(
  search = "",
  provider: ListingProvider | "" = "",
  offset = 0,
  location = "",
  freshness: Freshness = "all",
  filters: {
    role?: string;
    company?: string;
    experience?: string;
    work_mode?: string;
    employment_type?: string;
    posted?: string;
    sponsorship?: string;
    salary_min?: string;
    salary_max?: string;
    industry?: string;
  } = {},
) {
  if (
    !Number.isSafeInteger(offset) ||
    offset < 0 ||
    offset > 1000000
  ) {
    throw new Error("Invalid pagination.");
  }

  const query = new URLSearchParams({
    limit: "50",
    offset: String(offset),
  });

  query.set("us_only", "1");
  if (filters.role?.trim()) query.set("role", filters.role.trim());
  if (filters.company?.trim()) query.set("company", filters.company.trim());
  if (filters.experience && filters.experience !== "all") {
    query.set("experience", filters.experience);
  }

  for (const key of [
    "work_mode", "employment_type", "posted",
    "sponsorship", "salary_min", "salary_max", "industry",
  ] as const) {
    const value = filters[key];
    if (value && value !== "all") {
      query.set(key, value);
    }
  }

  if (search.trim()) query.set("q", search.trim());

  if (provider) query.set("provider", provider);
  if (location.trim()) query.set("location", location.trim());
  if (freshness !== "all") query.set("freshness", freshness);

  return request<JobPage>(
    "jobs", "GET", undefined, query,
  );
}

export function getJob(id: string) {
  return request<JobDetail>(
    "job",
    "GET",
    undefined,
    new URLSearchParams({
      id: validId(id),
    }),
  );
}

export function saveJob(id: string) {
  return request<{
    application_id: string;
    created: boolean;
  }>("job", "POST", {
    id: validId(id),
  });
}

const LINK_HOSTS: Record<Provider, string[]> = {
  greenhouse: [
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "boards.eu.greenhouse.io",
    "job-boards.eu.greenhouse.io",
  ],
  lever: [
    "jobs.lever.co",
    "jobs.eu.lever.co",
  ],
  ashby: ["jobs.ashbyhq.com"],
  smartrecruiters: ["jobs.smartrecruiters.com"],
  jobicy: ["jobicy.com"],
  remoteok: ["remoteok.com"],
  wwr: ["weworkremotely.com"],
};

export function safeJobLink(
  value: string,
  provider: ListingProvider,
  board?: string,
  externalId?: string,
): string | null {
  // Manual references are not trusted provider links.
  if (provider === "manual") return null;

  if (
    typeof value !== "string" ||
    !value ||
    value.length > 2000 ||
    /[\s\\\p{Cc}\p{Cf}]/u.test(value)
  ) {
    return null;
  }

  try {
    const url = new URL(value);

    if (
      url.protocol !== "https:" ||
      url.username ||
      url.password ||
      url.port ||
      url.pathname.startsWith("//")
    ) {
      return null;
    }

    if (
      provider === "greenhouse" &&
      board === "stripe" &&
      externalId &&
      /^[0-9]{1,20}$/.test(externalId) &&
      value ===
        "https://stripe.com/jobs/search?gh_jid=" + externalId
    ) {
      return value;
    }

    if (
      provider === "jobicy" ||
      provider === "remoteok" ||
      provider === "wwr"
    ) {
      if (
        !LINK_HOSTS[provider].includes(url.hostname) ||
        url.hash ||
        !value.toLowerCase().startsWith(
          "https://" + url.hostname + "/",
        )
      ) {
        return null;
      }

      if (provider === "jobicy") {
        if (!/^\/jobs\/[A-Za-z0-9-]{1,300}\/?$/.test(url.pathname)) {
          return null;
        }

        return "https://jobicy.com" + url.pathname;
      }

      if (
        url.search ||
        !/^\/remote-jobs\/[A-Za-z0-9-]{1,500}\/?$/.test(url.pathname)
      ) {
        return null;
      }

      return url.href;
    }

    if (
      provider === "greenhouse" &&
      board === "databricks" &&
      url.hostname === "databricks.com" &&
      typeof externalId === "string" &&
      /^[0-9]{1,20}$/.test(externalId) &&
      url.pathname === "/company/careers/open-positions/job" &&
      url.search === "?gh_jid=" + externalId &&
      !url.hash &&
      value === (
        "https://databricks.com/company/careers/open-positions/job" +
        "?gh_jid=" + externalId
      )
    ) {
      return value;
    }

    if (LINK_HOSTS[provider]?.includes(url.hostname)) {
      return url.href;
    }

    if (
      provider === "greenhouse" &&
      board === "stripe" &&
      externalId &&
      /^[0-9]{1,20}$/.test(externalId) &&
      url.hostname === "stripe.com" &&
      !url.hash &&
      /^https:\/\/stripe\.com\//i.test(value) &&
      new RegExp(
        "^/careers/listing/[A-Za-z0-9-]+/" + externalId + "/?$",
      ).test(url.pathname)
    ) {
      return "https://stripe.com" + url.pathname;
    }

    return null;
  } catch {
    return null;
  }
}


export type ManualJobInput = {
  original_url: string;
  title: string;
  company: string;
  description: string;
  location?: string;
  employment_type?: string;
  work_mode?: JobListing["work_mode"];
};

export type JobImportResult = {
  result:
    "existing" |
    "retrieval_required" |
    "configuration_required" |
    "manual_required" |
    "imported";
  original_url: string;
  provider?: Provider | null;
  board?: string | null;
  external_id?: string | null;
  reason?: string;
  refresh_result?: RefreshResult["result"] | null;
  created?: boolean;
  analysis?: PublicAnalysisAttempt;
  ai_extraction?: {
    status: string;
    candidate: {
      title: string;
      company: string;
      location: string;
      description: string;
      employment_type: string;
      final_url: string;
      posting_verified: false;
    } | null;
    usage?: Record<string, number>;
  };
  job: JobDetail | null;
};

export function importJob(
  originalUrl: string,
  action: "resolve" | "retrieve" | "manual",
  manual?: ManualJobInput,
  analyzePublic = false,
) {
  return request<JobImportResult>(
    "import",
    "POST",
    {
      action,
      original_url: originalUrl,
      ...(manual ? { manual } : {}),
      ...(analyzePublic ? { analyze_public: true } : {}),
    },
  );
}

export function manageManualJob(
  job: JobDetail,
  action: "update" | "delete",
  manual?: ManualJobInput,
) {
  if (
    job.provider !== "manual" ||
    !job.edit_token ||
    !/^[0-9a-f]{64}$/.test(job.edit_token)
  ) {
    throw new Error("Reload the manual job before editing.");
  }

  return request<{
    updated?: boolean;
    deleted?: boolean;
    job?: JobDetail;
    id?: string;
  }>("import/manage", "POST", {
    id: validId(job.id),
    action,
    expected_token: job.edit_token,
    ...(manual ? { manual } : {}),
  });
}


export type SavedRecommendationFeedback = Record<
  string,
  {
    dismissed: boolean;
    preference: -1 | 0 | 1;
  }
>;

export type RecommendationSnapshot = {
  ranking_version: string;
  scope: "loaded_candidates";
  evidence: {
    profile_revision: number;
    resume_id: string | null;
    resume_revision: number | null;
  };
  candidates: {
    id: string;
    score: number | null;
    coverage: number;
    listing_sha256: string;
  }[];
  feedback: SavedRecommendationFeedback;
};

export type SavedRecommendationResult = {
  stale: boolean;
  saved: {
    snapshot: RecommendationSnapshot;
    revision: number;
    updated_at: number;
    profile_resume_stale: boolean;
  } | null;
};

export function getSavedRecommendations() {
  return request<SavedRecommendationResult>(
    "recommendations",
  );
}

export function evaluateSavedRecommendations(
  identifiers: string[],
  expectedRevision: number,
) {
  return request<SavedRecommendationResult>(
    "recommendations",
    "POST",
    {
      action: "evaluate",
      identifiers,
      expected_revision: expectedRevision,
    },
  );
}

export function saveRecommendationFeedback(
  feedback: SavedRecommendationFeedback,
  expectedRevision: number,
) {
  return request<SavedRecommendationResult>(
    "recommendations",
    "POST",
    {
      action: "feedback",
      feedback,
      expected_revision: expectedRevision,
    },
  );
}


export type ResumeDiscoveryJob = JobListing & {
  resume_match: {
    score: number | null;
    evidence_coverage: number;
    minimum_years: number | null;
  };
};

type ResumeDiscoveryResult =
  | { status: "resume_required" | "roles_required" | "evidence_changed" }
  | {
      status: "complete";
      jobs: ResumeDiscoveryJob[];
      roles: string[];
      skills: string[];
      stated_years: number | null;
      evaluated: number;
      index_offset?: number;
      next_offset?: number | null;
      ranking_scope?: string;
      external_refresh_requested?: boolean;
      candidate_limit_reached: boolean;
      configured_boards: number;
      automatically_added_boards?: number;
      refresh_outcomes: Partial<Record<string, number>>;
    };

export function discoverFromResume() {
  return request<ResumeDiscoveryResult>("resume-discovery", "POST", {});
}


export type SearchPlan = {
  status: "ready" | "resume_required" | "roles_required" | "evidence_changed";
  queries: {
    role: string;
    channel: string;
    query: string;
  }[];
  grounded_search_enabled: boolean;
  approval_required: boolean;
  billing_verified: boolean;
  max_imports_per_search: number;
};

export type GroundedDiscoveryResult = {
  status: string;
  candidate_count: number;
  attempted_count: number;
  remaining_count: number;
  unique_job_count: number;
  imported_count: number;
  cached_count: number;
  outcomes: Record<string, number>;
  reported_search_queries: number;
  provider_requests: number;
  model: string;
  usage: Record<string, number>;
};

export function getSearchPlan() {
  return request<SearchPlan>("discovery/plan");
}

export function executeGroundedSearch(query: string) {
  return request<GroundedDiscoveryResult>(
    "discovery/execute", "POST", {
      action: "grounded_search",
      approved: true,
      query,
      import_limit: 5,
    },
  );
}

export function matchIndexedJobs(offset = 0) {
  return request<ResumeDiscoveryResult>(
    "discovery/execute", "POST", {
      action: "indexed_match",
      offset,
    },
  );
}

export function ingestDiscoveredEmployers() {
  return request<{
    status: string;
    new_sources: number;
    existing_sources: number;
    disabled_sources: number;
    sources_attempted: number;
    retrieved_listing_count: number;
    refresh_outcomes: Record<string, number>;
  }>("discovery/execute", "POST", {
    action: "source_ingestion",
    approved: true,
    include_seed: true,
  });
}
