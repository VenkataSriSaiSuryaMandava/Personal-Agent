"use client";

import { useState } from "react";

import {
  manageManualJob,
  type JobDetail,
  type ManualJobInput,
} from "@/lib/discovery";

import "./JobImportPanel.css";

type Props = {
  job: JobDetail;
  disabled: boolean;
  runOperation: (
    operation: () => Promise<void>,
  ) => Promise<void>;
  onUpdated: (job: JobDetail) => Promise<void>;
  onDeleted: () => Promise<void>;
};

export default function ManualJobManager({
  job,
  disabled,
  runOperation,
  onUpdated,
  onDeleted,
}: Props) {
  const [editing, setEditing] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);

  const [draft, setDraft] = useState<ManualJobInput>({
    original_url: job.posting_url,
    title: job.title,
    company: job.company,
    description: job.description,
    location: job.location,
    employment_type: job.employment_type,
    work_mode: job.work_mode,
  });

  function change<K extends keyof ManualJobInput>(
    key: K,
    value: ManualJobInput[K],
  ) {
    setDraft(previous => ({
      ...previous,
      [key]: value,
    }));
  }

  async function save() {
    await runOperation(async () => {
      const response = await manageManualJob(
        job, "update", draft,
      );

      if (!response.updated || !response.job) {
        throw new Error("Unable to update imported job.");
      }

      await onUpdated(response.job);
    });
  }

  async function remove() {
    await runOperation(async () => {
      const response = await manageManualJob(
        job, "delete",
      );

      if (!response.deleted) {
        throw new Error("Unable to remove imported job.");
      }

      await onDeleted();
    });
  }

  if (!job.edit_token) {
    return (
      <p className="muted">
        Reopen this job to access management controls.
      </p>
    );
  }

  return (
    <section className="job-import-panel">
      <div className="job-import-actions">
        <button
          type="button"
          className="secondary-button"
          disabled={disabled}
          aria-expanded={editing}
          onClick={() => {
            setEditing(value => !value);
            setConfirmRemove(false);
          }}
        >
          {editing ? "Close editor" : "Edit imported job"}
        </button>

        <button
          type="button"
          className="secondary-button"
          disabled={disabled}
          aria-expanded={confirmRemove}
          onClick={() => {
            setConfirmRemove(value => !value);
            setEditing(false);
          }}
        >
          Remove imported job
        </button>
      </div>

      {confirmRemove && (
        <div className="job-import-result">
          <strong>Remove this imported listing?</strong>

          <p>
            Its imported description will be removed.
            Any saved application and its source associations
            will remain unchanged.
          </p>

          <div className="job-import-actions">
            <button
              type="button"
              className="secondary-button"
              disabled={disabled}
              onClick={() => void remove()}
            >
              Confirm removal
            </button>

            <button
              type="button"
              className="secondary-button"
              disabled={disabled}
              onClick={() => setConfirmRemove(false)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {editing && (
        <form onSubmit={event => {
          event.preventDefault();
          void save();
        }}>
          <fieldset disabled={disabled}>
            <h4>Edit job information</h4>

            <p className="muted">
              Changes affect this imported listing only.
              Existing application records remain unchanged.
            </p>

            <label>
              Original posting reference
              <input
                readOnly
                value={draft.original_url}
              />
            </label>

            <div className="job-import-grid">
              <label>
                Job title
                <input
                  required
                  maxLength={160}
                  value={draft.title}
                  onChange={event =>
                    change("title", event.target.value)}
                />
              </label>

              <label>
                Company
                <input
                  required
                  maxLength={160}
                  value={draft.company}
                  onChange={event =>
                    change("company", event.target.value)}
                />
              </label>

              <label>
                Location
                <input
                  maxLength={500}
                  value={draft.location ?? ""}
                  onChange={event =>
                    change("location", event.target.value)}
                />
              </label>

              <label>
                Employment type
                <input
                  maxLength={100}
                  value={draft.employment_type ?? ""}
                  onChange={event => change(
                    "employment_type", event.target.value,
                  )}
                />
              </label>

              <label>
                Work mode
                <select
                  value={draft.work_mode ?? "unknown"}
                  onChange={event => change(
                    "work_mode",
                    event.target.value as JobDetail["work_mode"],
                  )}
                >
                  <option value="unknown">Not specified</option>
                  <option value="remote">Remote</option>
                  <option value="hybrid">Hybrid</option>
                  <option value="onsite">On-site</option>
                </select>
              </label>
            </div>

            <label>
              Job description
              <textarea
                required
                maxLength={30000}
                rows={9}
                value={draft.description}
                onChange={event => change(
                  "description", event.target.value,
                )}
              />
            </label>

            <div className="job-import-actions">
              <button
                type="submit"
                className="secondary-button"
                disabled={
                  !draft.title.trim() ||
                  !draft.company.trim() ||
                  !draft.description.trim()
                }
              >
                Save changes
              </button>

              <button
                type="button"
                className="secondary-button"
                onClick={() => setEditing(false)}
              >
                Cancel
              </button>
            </div>
          </fieldset>
        </form>
      )}
    </section>
  );
}
