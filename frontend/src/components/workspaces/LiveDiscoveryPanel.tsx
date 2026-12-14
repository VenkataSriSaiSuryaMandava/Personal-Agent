"use client";

import { useRef, useState } from "react";
import {
  getSearchPlan,
  executeGroundedSearch,
  type SearchPlan,
  type GroundedDiscoveryResult,
} from "@/lib/discovery";

export default function LiveDiscoveryPanel({
  disabled,
  runOperation,
  onIndexed,
}: {
  disabled: boolean;
  runOperation: (operation: () => Promise<void>) => Promise<void>;
  onIndexed: () => Promise<void>;
}) {
  const [plan, setPlan] = useState<SearchPlan | null>(null);
  const [query, setQuery] = useState("");
  const [approved, setApproved] = useState(false);
  const [result, setResult] =
    useState<GroundedDiscoveryResult | null>(null);
  const [message, setMessage] = useState("");
  const active = useRef(false);

  async function prepare() {
    if (disabled || active.current) return;

    active.current = true;

    try {
      await runOperation(async () => {
        setPlan(null);
        setQuery("");
        setApproved(false);
        setResult(null);
        setMessage("");

        const response = await getSearchPlan();

        setPlan(response);
        setQuery(response.queries?.[0]?.query ?? "");

        if (response.status === "resume_required") {
          setMessage("Activate a readable master resume first.");
        } else if (response.status === "roles_required") {
          setMessage("Add target roles to your Career profile.");
        } else if (response.status === "evidence_changed") {
          setMessage("Your resume changed. Prepare the search again.");
        }
      });
    } finally {
      active.current = false;
    }
  }

  async function search() {
    if (
      disabled ||
      active.current ||
      !approved ||
      !plan?.grounded_search_enabled ||
      !plan.queries.some(item => item.query === query)
    ) return;

    active.current = true;

    try {
      await runOperation(async () => {
        setApproved(false);
        setResult(null);
        setMessage("Searching and retrieving public job candidates...");

        try {
          const response = await executeGroundedSearch(query);

          setResult(response);

          await onIndexed();
        } finally {
          setMessage("");
        }
      });
    } finally {
      active.current = false;
    }
  }

  return (
    <details className="career-group">
      <summary>Search the web from my resume</summary>

      <p className="muted">
        Discover opportunities beyond configured companies.
        Only reviewed role-based queries are sent to Gemini,
        not your raw resume.
      </p>

      <div className="fw-actions">
        <button
          type="button"
          className="secondary-button"
          disabled={disabled}
          onClick={() => void prepare()}
        >
          Prepare web search
        </button>
      </div>

      {message && <p role="status">{message}</p>}

      {plan?.status === "ready" && (
        <>
          {!plan.grounded_search_enabled && (
            <p className="notice">
              Live AI search is not enabled in this deployment.
              Indexed matching and URL importing remain available.
            </p>
          )}

          <label>
            Search focus
            <select
              value={query}
              disabled={disabled}
              onChange={event => {
                setQuery(event.target.value);
                setApproved(false);
                setResult(null);
              }}
            >
              {plan.queries.map(item => (
                <option key={item.query} value={item.query}>
                  {item.role} — {item.channel.replaceAll("_", " ")}
                </option>
              ))}
            </select>
          </label>

          <p className="muted">{query}</p>

          <label className="job-import-consent">
            <input
              type="checkbox"
              checked={approved}
              disabled={
                disabled || !plan.grounded_search_enabled
              }
              onChange={event => setApproved(event.target.checked)}
            />
            <span>
              Approve one grounded search and up to five
              posting retrieval attempts.
              Search charges may apply separately from tokens.
            </span>
          </label>

          <button
            type="button"
            className="secondary-button fw-primary"
            disabled={
              disabled ||
              !approved ||
              !query ||
              !plan.grounded_search_enabled
            }
            onClick={() => void search()}
          >
            Search and import jobs
          </button>
        </>
      )}

      {result && (
        <div className="notice" role="status">
          <strong>{result.unique_job_count} unique indexed jobs</strong>

          <p>
            {result.candidate_count} candidates ·
            {" "}{result.attempted_count} attempted ·
            {" "}{result.imported_count} imported ·
            {" "}{result.cached_count} cached
          </p>

          <p>
            {result.remaining_count} candidates not processed.
            Vacancy availability is not guaranteed.
          </p>

          <p>
            {Object.entries(result.outcomes).map(
              ([key, count]) =>
                `${key.replaceAll("_", " ")}: ${count}`,
            ).join(" · ")}
          </p>

          <p className="muted">
            {result.model} ·
            {" "}{result.provider_requests} provider request ·
            {" "}{result.reported_search_queries} reported web queries ·
            {" "}{result.usage.total_tokens ?? "Unknown"} tokens
          </p>

          <p className="muted">
            Actual search billing is not verified.
          </p>
        </div>
      )}
    </details>
  );
}
