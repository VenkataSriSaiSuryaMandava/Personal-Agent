"use client";

import { useState } from "react";

import {
  importJob,
  type JobDetail,
  type JobImportResult,
  type ManualJobInput,
} from "@/lib/discovery";

import "./JobImportPanel.css";

type Props = {
  disabled: boolean;
  onManageSources: () => void;
  runOperation: (
    operation: () => Promise<void>,
  ) => Promise<void>;
  onImported: (
    job: JobDetail,
    created: boolean,
  ) => Promise<void>;
};

const REASONS: Record<string, string> = {
  source_not_configured:
    "Configure this employer board to enable automatic retrieval.",
  owner_retrieval_required:
    "Automatic URL retrieval is available in Owner mode. You can enter the job details manually.",
  provider_unavailable:
    "Automatic retrieval is unavailable for this provider.",
  source_disabled:
    "The configured source is disabled.",
  retrieval_limited:
    "The provider response exceeded retrieval limits.",
  retrieval_failed:
    "The provider could not be retrieved.",
  provider_cooldown:
    "The provider is temporarily subject to refresh limits.",
  posting_not_found:
    "The posting was not found in the available provider results.",
};

export default function JobImportPanel({
  disabled,
  onManageSources,
  runOperation,
  onImported,
}: Props) {
  const [url, setUrl] = useState("");
  const [result, setResult] =
    useState<JobImportResult | null>(null);

  const [manual, setManual] = useState(false);
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [description, setDescription] = useState("");
  const [location, setLocation] = useState("");
  const [employment, setEmployment] = useState("");

  const [mode, setMode] =
    useState<NonNullable<ManualJobInput["work_mode"]>>(
      "unknown",
    );

  async function resolve(action: "resolve" | "retrieve") {
    await runOperation(async () => {
      let response = await importJob(
        url.trim(), action,
      );

      if (
        action === "resolve" &&
        response.result === "retrieval_required"
      ) {
        response = await importJob(
          url.trim(), "retrieve",
        );
      }

      setResult(response);

      if (response.job) {
        await onImported(response.job, false);
        return;
      }

      setManual(false);
    });
  }

  async function saveManual() {
    await runOperation(async () => {
      const originalUrl = url.trim();

      const response = await importJob(
        originalUrl,
        "manual",
        {
          original_url: originalUrl,
          title: title.trim(),
          company: company.trim(),
          description: description.trim(),
          location: location.trim(),
          employment_type: employment.trim(),
          work_mode: mode,
        },
      );

      if (!response.job) {
        throw new Error("Unable to open imported job.");
      }

      await onImported(
        response.job,
        response.created === true,
      );
    });
  }

  return (
    <section
      id="career-job-import"
      className="job-import-panel"
      aria-labelledby="job-import-heading"
    >
      <h3 id="job-import-heading">Import a job posting</h3>

      <p className="muted">
        Paste the direct link to a job. Aegis will
        check existing records and retrieve available
        information from supported sources.
      </p>

      <form onSubmit={event => {
        event.preventDefault();
        void resolve("resolve");
      }}>
        <fieldset disabled={disabled}>
          <label>
            Original job URL
            <input
              type="url"
              required
              maxLength={2000}
              value={url}
              placeholder="https://..."
              onChange={event => {
                setUrl(event.target.value);
                setResult(null);
                setManual(false);
                setTitle("");
                setCompany("");
                setDescription("");
                setLocation("");
                setEmployment("");
                setMode("unknown");
              }}
            />
          </label>

          <div className="job-import-actions">
            <button
              type="submit"
              className="secondary-button fw-primary"
              disabled={disabled || !url.trim()}
            >
              {disabled ? "Checking opportunity…" : "Import opportunity"}
            </button>


          </div>
        </fieldset>
      </form>

      {result && (
        <div className="job-import-result" role="status">
          {result.result === "retrieval_required" && (
            <>
              <p>
                Supported job-board URL detected.
                No matching cached opportunity found.
              </p>

              <button
                type="button"
                className="secondary-button"
                disabled={disabled}
                onClick={() => void resolve("retrieve")}
              >
                Retrieve job details
              </button>
            </>
          )}

          {result.reason && (
            <p>
              {REASONS[result.reason] ??
                "Automatic retrieval unavailable."}
            </p>
          )}

          {result.result === "configuration_required" && (
            <>
              <p className="muted">
                Provider: {result.provider}
                {" · Board: "}{result.board}
              </p>

              <button
                type="button"
                className="secondary-button"
                disabled={disabled}
                onClick={onManageSources}
              >
                Configure job source
              </button>
            </>
          )}

          {result.result === "manual_required" &&
            !result.reason && (
              <p>
                This employer is not supported for automatic
                retrieval yet. No job has been imported or saved.
                You can return to Discover or use the optional
                manual fallback below.
              </p>
            )}
        </div>
      )}

      {result && !result.job && (
        <button
          type="button"
          className="secondary-button"
          disabled={disabled}
          onClick={() => setManual(value => !value)}
        >
          {manual ? "Close fallback" : "Paste job information instead"}
        </button>
      )}

      {manual && (
        <form onSubmit={event => {
          event.preventDefault();
          void saveManual();
        }}>
          <fieldset disabled={disabled}>
            <h4>Job details</h4>

            <p className="muted">
              Paste the actual job information.
              User-provided details and posting availability
              are not independently verified.
            </p>

            <div className="job-import-grid">
              <label>
                Job title
                <input
                  required
                  maxLength={160}
                  value={title}
                  onChange={event =>
                    setTitle(event.target.value)}
                />
              </label>

              <label>
                Company
                <input
                  required
                  maxLength={160}
                  value={company}
                  onChange={event =>
                    setCompany(event.target.value)}
                />
              </label>

            </div>

            <details className="career-import-optional">
              <summary>Optional job details</summary>
              <div className="job-import-grid">
              <label>
                Location
                <input
                  maxLength={500}
                  value={location}
                  onChange={event =>
                    setLocation(event.target.value)}
                />
              </label>

              <label>
                Employment type
                <input
                  maxLength={100}
                  value={employment}
                  placeholder="e.g. Full time"
                  onChange={event =>
                    setEmployment(event.target.value)}
                />
              </label>

              <label>
                Work mode
                <select
                  value={mode}
                  onChange={event => setMode(
                    event.target.value as
                      NonNullable<ManualJobInput["work_mode"]>,
                  )}
                >
                  <option value="unknown">Not specified</option>
                  <option value="remote">Remote</option>
                  <option value="hybrid">Hybrid</option>
                  <option value="onsite">On-site</option>
                </select>
              </label>
              </div>
            </details>

            <label>
              Full job description
              <textarea
                required
                maxLength={30000}
                rows={9}
                value={description}
                placeholder="Paste responsibilities, qualifications and requirements."
                onChange={event =>
                  setDescription(event.target.value)}
              />
              <small className="muted">
                {description.length.toLocaleString()} / 30,000 characters
              </small>
            </label>

            <div className="job-import-actions">
              <button
                type="submit"
                className="secondary-button"
                disabled={
                  !url.trim() ||
                  !title.trim() ||
                  !company.trim() ||
                  !description.trim()
                }
              >
                Import job
              </button>
            </div>

            <p className="muted">
              Importing does not submit an application,
              send messages or contact the employer.
            </p>
          </fieldset>
        </form>
      )}
    </section>
  );
}
