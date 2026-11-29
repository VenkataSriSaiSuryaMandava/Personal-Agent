"use client";

import { useRef, useState } from "react";

import {
  createWorkflow,
  executeWorkflow,
  getWorkflow,
  listWorkflows,
  type WorkflowRun,
  type WorkflowDetail,
} from "@/lib/workflows";

type Props = {
  listingId: string;
  initialAssessment?: WorkflowDetail | null;
  disabled: boolean;
  runOperation: (
    operation: () => Promise<void>,
  ) => Promise<void>;
};

export default function CareerMatchWorkflow({
  listingId,
  initialAssessment = null,
  disabled,
  runOperation,
}: Props) {
  const requestKey = useRef<string | null>(null);

  const validInitialAssessment =
    initialAssessment?.target_id === listingId &&
    initialAssessment.workflow_type === "match_listing"
      ? initialAssessment
      : null;

  const [run, setRun] =
    useState<WorkflowRun | null>(validInitialAssessment);

  const [detail, setDetail] =
    useState<WorkflowDetail | null>(validInitialAssessment);



  async function recover() {
    await runOperation(async () => {
      const history = await listWorkflows();

      const matching = history.records
        .filter(item =>
          item.workflow_type === "match_listing" &&
          item.target_id === listingId
        )
        .sort((a, b) => b.created_at - a.created_at);

      const latest = matching[0];

      if (!latest) {
        throw new Error(
          "No recent recorded assessment found. Older assessments are available in Agent Execution."
        );
      }

      const recovered = await getWorkflow(latest.id);

      if (
        recovered.target_id !== listingId ||
        recovered.workflow_type !== "match_listing"
      ) {
        throw new Error("Unexpected workflow target.");
      }

      setRun(recovered);
      setDetail(recovered);
    });
  }

  async function queue() {
    await runOperation(async () => {
      const key = requestKey.current ?? crypto.randomUUID();

      requestKey.current = key;

      const created = await createWorkflow(
        "match_listing",
        listingId,
        key,
      );

      if (
        created.target_id !== listingId ||
        created.workflow_type !== "match_listing"
      ) {
        throw new Error("Unexpected workflow target.");
      }

      setRun(created);
      setDetail(null);

      if (created.status === "queued") {
        const completed = await executeWorkflow(created.id);

        if (
          completed.target_id !== listingId ||
          completed.workflow_type !== "match_listing"
        ) {
          throw new Error("Unexpected workflow target.");
        }

        setRun(completed);
        setDetail(completed);
      }
    });
  }

  async function execute() {
    if (!run) return;

    await runOperation(async () => {
      const updated = await executeWorkflow(run.id);

      if (
        updated.target_id !== listingId ||
        updated.workflow_type !== "match_listing"
      ) {
        throw new Error("Unexpected workflow target.");
      }

      setRun(updated);
      setDetail(updated);
    });
  }

  async function refresh() {
    if (!run) return;

    await runOperation(async () => {
      const updated = await getWorkflow(run.id);

      if (
        updated.target_id !== listingId ||
        updated.workflow_type !== "match_listing"
      ) {
        throw new Error("Unexpected workflow target.");
      }

      setRun(updated);
      setDetail(updated);
    });
  }

  const terminal = run && [
    "completed", "failed", "cancelled", "uncertain",
  ].includes(run.status);

  const output = detail?.steps.find(
    step => step.capability === "career.match_listing",
  )?.output;

  const score = output?.score;
  const coverage = output?.evidence_coverage;

  return (
    <details
      className="career-group"
      open={initialAssessment ? true : undefined}
    >
      <summary>Recorded compatibility assessments</summary>

      <p className="muted">
        Run a recorded local compatibility assessment
        using your saved profile and active resume.
        No cloud AI or application submission is involved.
      </p>

      {!run && (
        <div className="fw-actions">
          <button
            type="button"
            className="secondary-button"
            disabled={disabled}
            onClick={() => void queue()}
          >
            Run and save assessment
          </button>

          <button
            type="button"
            className="secondary-button"
            disabled={disabled}
            onClick={() => void recover()}
          >
            Load previous assessment
          </button>
        </div>
      )}

      {run && (
        <>
          <p role="status">
            Workflow status: {run.status}
          </p>

          {run.status === "completed" && (
            <div>
              <p>
                Compatibility: {
                  typeof score === "number"
                    ? `${score}%`
                    : "Not established"
                }
              </p>

              {typeof coverage === "number" && (
                <p>Evidence coverage: {coverage}%</p>
              )}

              <p className="muted">
                This is a recorded assessment, not a hiring
                probability or employer ATS result.
                Reassess after changing your profile, resume
                or job information.
              </p>
            </div>
          )}

          {run.status === "failed" && (
            <p role="alert">
              Assessment failed. Review Agent Execution
              in Settings for the recorded outcome.
            </p>
          )}

          <div className="fw-actions">
            {run.status === "queued" && (
              <button
                type="button"
                className="secondary-button"
                disabled={disabled}
                onClick={() => void execute()}
              >
                Run matching agent
              </button>
            )}

            <button
              type="button"
              className="secondary-button"
              disabled={disabled}
              onClick={() => void refresh()}
            >
              Check workflow status
            </button>

            {terminal && (
              <button
                type="button"
                className="secondary-button"
                disabled={disabled}
                onClick={() => {
                  requestKey.current = null;
                  setRun(null);
                  setDetail(null);
                }}
              >
                New assessment
              </button>
            )}
          </div>

          <p className="muted">
            Recorded workflows remain available in
            Settings → Agent Execution.
          </p>
        </>
      )}
    </details>
  );
}
