"use client";

import { useState } from "react";

import {
  importJob,
  type JobDetail,
  type JobImportResult,
} from "@/lib/discovery";

import "./JobImportPanel.css";

type Props = {
  disabled: boolean;
  publicMode?: boolean;
  onManageSources: () => void;
  runOperation: (
    operation: () => Promise<void>,
  ) => Promise<void>;
  onImported: (
    job: JobDetail,
    created: boolean,
    analysis?: JobImportResult["analysis"],
  ) => Promise<void>;
};

const REASONS: Record<string, string> = {
  dns_failed:
    "The employer website could not be located.",
  connection_failed:
    "A secure connection to the employer website could not be established.",
  owner_retrieval_required:
    "Automatic retrieval requires Owner access.",
  provider_unavailable:
    "The job website could not be retrieved.",
  source_disabled:
    "Retrieval is disabled for this source.",
  retrieval_limited:
    "The response exceeded safe retrieval limits.",
  retrieval_failed:
    "The job page could not be retrieved.",
  provider_cooldown:
    "The website is temporarily rate limited.",
  posting_not_found:
    "The posting could not be found.",
  security_rejected:
    "This URL did not pass security validation.",
  ai_extraction_required:
    "Conventional parsing was incomplete. Review the AI extraction result below.",
  extraction_failed:
    "The page was retrieved, but its job details could not be extracted.",
  extraction_incomplete:
    "The page did not expose a complete, identifiable posting.",
  dynamic_content:
    "The website loads its job details in the browser. Paste the visible posting details below.",
  temporary_failure:
    "The website returned a temporary server error.",
  access_restricted:
    "The website restricts automated access.",
  authentication_required:
    "The website requires sign-in. Aegis retrieves public postings without credentials.",
  posting_expired:
    "This job posting is no longer available.",
};

export default function JobImportPanel({
  disabled,
  publicMode,
  runOperation,
  onImported,
}: Props) {
  const [url, setUrl] = useState("");
  const [pasted, setPasted] = useState("");
  const [clipboardError, setClipboardError] = useState("");
  const [analyze, setAnalyze] = useState(false);
  const [result, setResult] =
    useState<JobImportResult | null>(null);

  async function retrieve() {
    await runOperation(async () => {
      setResult(null);

      const response = await importJob(
        url.trim(),
        "retrieve",
        undefined,
        analyze && !publicMode,
      );

      setResult(response);

      if (response.ai_extraction?.candidate) {
        setPasted(response.ai_extraction.candidate.description);
      }

      if (response.job) {
        await onImported(
          response.job,
          response.created === true,
          response.analysis,
        );
      }
    });
  }

  async function saveManual(fields: FormData) {
    await runOperation(async () => {
      const originalUrl = url.trim();
      const response = await importJob(originalUrl, "manual", {
        original_url: originalUrl,
        title: String(fields.get("title") ?? ""),
        company: String(fields.get("company") ?? ""),
        location: String(fields.get("location") ?? ""),
        employment_type: String(fields.get("employment_type") ?? ""),
        description: String(fields.get("description") ?? ""),
      });
      setResult(response);
      if (response.job) await onImported(response.job, response.created === true);
    });
  }

  return (
    <section
      id="career-job-import"
      className="job-import-panel"
      aria-labelledby="job-import-heading"
    >
      <h3 id="job-import-heading">Import job</h3>

      <form onSubmit={event => {
        event.preventDefault();
        void retrieve();
      }}>
        <fieldset disabled={disabled}>
          <label>
            Job URL
            <input
              type="url"
              required
              maxLength={2000}
              value={url}
              placeholder="Paste a job posting URL"
              onChange={event => {
                setUrl(event.target.value);
                setResult(null);
                setPasted("");
              }}
            />
          </label>
          {!publicMode && (
            <label className="job-import-consent">
              <input type="checkbox" checked={analyze} onChange={event => setAnalyze(event.target.checked)}/>
              <span>Use Gemini to extract and organize retrieved public job details</span>
            </label>
          )}

          <div className="job-import-actions">
            <button
              type="submit"
              className="secondary-button fw-primary"
              disabled={disabled || !url.trim()}
            >
              {disabled
                ? "Retrieving job..."
                : "Import job"}
            </button>
          </div>
        </fieldset>
      </form>

      {result && !result.job && (
        <div
          className="job-import-result"
          role="status"
          aria-live="polite"
        >
          <p>
            {result.reason
              ? REASONS[result.reason] ??
                "The posting could not be imported."
              : "Job information is not available yet."}
          </p>

        </div>
      )}

      <details key={JSON.stringify([
        result?.original_url ?? "",
        result?.reason ?? "manual",
        result?.ai_extraction?.candidate ?? null,
      ])} className="job-import-manual" open={!!result && !result.job && result.reason !== "security_rejected"}>
        <summary>
          {result?.ai_extraction?.candidate
            ? "Review AI-extracted job details"
            : "Paste job details"}
        </summary>

        {result?.ai_extraction && (
          <div className="notice">
            {result.ai_extraction.candidate
              ? "AI selected these fields from public page evidence. Review the original posting before saving. Vacancy availability is not verified."
              : `AI extraction: ${result.ai_extraction.status.replaceAll("_", " ")}. Manual import remains available.`}
          </div>
        )}
        <p>Open a posting you can access, select its visible description, and copy it. Then paste it here with the title and employer.</p>
        <form onSubmit={event => {
          event.preventDefault();
          void saveManual(new FormData(event.currentTarget));
        }}>
          <fieldset disabled={disabled}>
            <label>Job title<input name="title" required maxLength={160} defaultValue={result?.ai_extraction?.candidate?.title ?? ""}/></label>
            <label>Employer<input name="company" required maxLength={160} defaultValue={result?.ai_extraction?.candidate?.company ?? ""}/></label>
            <label>Location<input name="location" maxLength={500} defaultValue={result?.ai_extraction?.candidate?.location ?? ""}/></label>
            <label>Employment type<input name="employment_type" maxLength={100} defaultValue={result?.ai_extraction?.candidate?.employment_type ?? ""}/></label>
            <label>Job description<textarea name="description" required maxLength={30000} rows={7}
              value={pasted} onChange={event => setPasted(event.target.value)}/></label>
            <div className="job-import-actions">
              <button type="button" className="secondary-button" onClick={async () => {
                setClipboardError("");
                try {
                  const text = await navigator.clipboard.readText();
                  if (text.length > 30000) {
                    setClipboardError("Select up to 30,000 characters from the posting.");
                  } else if (text.trim()) {
                    setPasted(text);
                  } else {
                    setClipboardError("Copy the posting description first.");
                  }
                } catch {
                  setClipboardError("Paste the selected text directly into the description field.");
                }
              }}>Paste from clipboard</button>
              <button type="submit" className="secondary-button fw-primary">{result?.ai_extraction?.candidate
                ? "Save reviewed posting"
                : "Save pasted posting"}</button>
            </div>
            {clipboardError && <p role="status">{clipboardError}</p>}
          </fieldset>
        </form>
      </details>
    </section>
  );
}
