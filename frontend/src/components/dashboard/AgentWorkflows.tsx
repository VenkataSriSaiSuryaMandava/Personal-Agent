"use client";

import {
  useEffect,
  useRef,
  useState,
} from "react";

import {
  Activity,
  Play,
  RefreshCw,
  Workflow,
} from "lucide-react";

import {
  authorizeScheduledWorkflow,
  revokeScheduledWorkflow,
  cancelWorkflow,
  createWorkflow,
  executeWorkflow,
  getWorkflow,
  getWorkflowEvents,
  listWorkflows,
  listWorkflowTargets,
  type WorkflowDetail,
  type WorkflowEvent,
  type WorkflowRun,
  type WorkflowTarget,
  type WorkflowType,
} from "@/lib/workflows";

import "./AgentWorkflows.css";

const LABELS: Record<WorkflowType, string> = {
  memory_context: "Local memory context",
  company_summary: "Company intelligence",
  match_listing: "Job compatibility",
  refresh_source: "Discovery Agent",
};

function errorMessage(error: unknown) {
  return error instanceof Error
    ? error.message
    : "Workflow operation failed.";
}

function formatTime(value: number) {
  return new Date(value * 1000).toLocaleString();
}

export default function AgentWorkflows({
  guest,
}: {
  guest: boolean;
}) {
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [detail, setDetail] =
    useState<WorkflowDetail | null>(null);

  const [events, setEvents] =
    useState<WorkflowEvent[]>([]);

  const [type, setType] =
    useState<WorkflowType>("company_summary");

  const [targets, setTargets] =
    useState<WorkflowTarget[]>([]);

  const [target, setTarget] = useState("");
  const [scheduleTime, setScheduleTime] = useState("");
  const [approveSchedule, setApproveSchedule] = useState(false);
  const [clockSeconds, setClockSeconds] = useState(0);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [targetLoading, setTargetLoading] =
    useState(true);

  const [error, setError] = useState("");
  const [listFailed, setListFailed] = useState(false);
  const [targetError, setTargetError] =
    useState("");

  const mounted = useRef(false);
  const operation = useRef(false);

  useEffect(() => {
    if (guest) return;

    const timer = window.setInterval(() => {
      setClockSeconds(Math.floor(Date.now() / 1000));
    }, 1000);

    return () => window.clearInterval(timer);
  }, [guest]);

  const requestKey = useRef<{
    type: WorkflowType;
    target: string;
    revision?: number;
    scheduledAt?: number;
    key: string;
  } | null>(null);

  useEffect(() => {
    let active = true;
    mounted.current = true;

    listWorkflows()
      .then(result => {
        if (active) setRuns(result.records.filter(run => run.workflow_type !== "match_listing"));
      })
      .catch(error => {
        if (active) {
          setListFailed(true);
          setError(errorMessage(error));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    let active = true;

    const timer = window.setTimeout(() => {
      void listWorkflowTargets(type)
      .then(result => {
        if (!active) return;

        setTargets(result);
        setTarget(type === "memory_context"
          ? ""
          : result[0]?.id ?? "");
      })
      .catch(error => {
        if (active) {
          setTargetError(errorMessage(error));
        }
      })
      .finally(() => {
        if (active) setTargetLoading(false);
      });

    }, 800);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [type]);

  async function refresh() {
    try {
      const result = await listWorkflows();

      if (mounted.current) {
        setRuns(result.records.filter(run => run.workflow_type !== "match_listing"));
        setListFailed(false);
      }
    } catch (failure) {
      if (mounted.current) setListFailed(true);
      throw failure;
    }
  }

  async function inspect(id: string) {
    const record = await getWorkflow(id);
    const history = await getWorkflowEvents(id);

    if (mounted.current) {
      setDetail(record);
      setEvents(history.events);
      setApproveSchedule(false);
      setClockSeconds(Math.floor(Date.now() / 1000));
    }
  }

  async function perform(action: () => Promise<void>) {
    if (operation.current) return;

    operation.current = true;
    setBusy(true);
    setError("");

    try {
      await action();
    } catch (failure) {
      if (mounted.current) {
        setError(errorMessage(failure));
      }
    } finally {
      operation.current = false;

      if (mounted.current) setBusy(false);
    }
  }

  async function create() {
    if (!target) return;

    const selected = targets.find(row => row.id === target);
    if (!selected) return;

    const revision = selected.revision;

    const scheduledAt =
      !guest && type === "memory_context" && scheduleTime
        ? Math.floor(new Date(scheduleTime).getTime() / 1000)
        : undefined;

    const now = Math.floor(Date.now() / 1000);

    if (
      scheduledAt !== undefined &&
      (
        !Number.isSafeInteger(scheduledAt) ||
        scheduledAt <= now ||
        scheduledAt > now + 30 * 86400
      )
    ) {
      throw new Error("Choose a future time within 30 days.");
    }

    if (
      !requestKey.current ||
      requestKey.current.type !== type ||
      requestKey.current.target !== target ||
      requestKey.current.revision !== revision ||
      requestKey.current.scheduledAt !== scheduledAt
    ) {
      requestKey.current = {
        type,
        target,
        revision,
        scheduledAt,
        key: crypto.randomUUID(),
      };
    }

    const created = await createWorkflow(
      type,
      target,
      requestKey.current.key,
      revision,
      scheduledAt,
    );

    requestKey.current = null;
    setScheduleTime("");

    await refresh();
    await inspect(created.id);
  }

  async function reload() {
    await refresh();

    setTargetLoading(true);
    setTargetError("");

    try {
      const result = await listWorkflowTargets(type);

      if (mounted.current) {
        setTargets(result);

        setTarget(current =>
          type === "memory_context" ? "" :
          result.some(row => row.id === current)
            ? current
            : result[0]?.id ?? ""
        );
      }
    } catch (failure) {
      if (mounted.current) {
        setTargetError(errorMessage(failure));
        setTargets([]);
        setTarget("");
      }
    } finally {
      if (mounted.current) {
        setTargetLoading(false);
      }
    }

    if (detail) {
      await inspect(detail.id);
    }
  }

  return (
    <section className="panel aegis-workflows">
      <header className="aw-header">
        <div>
          <span className="eyebrow">AGENT DIAGNOSTICS</span>
          <h2><Workflow size={20}/> Workflows</h2>
          <p className="muted">
            Manage local workflows and authorized scheduled operations.
          </p>
        </div>

        <button
          type="button"
          className="secondary-button"
          disabled={busy || loading}
          onClick={() => void perform(reload)}
        >
          <RefreshCw size={15}/> Refresh
        </button>
      </header>

      <p className="aw-notice">
        {guest
          ? "Temporary isolated workflows. AI and external actions are disabled."
          : "Only explicitly authorized local memory workflows qualify for unattended execution."}
      </p>

      {error && <p role="alert">{error}</p>}

      <form onSubmit={event => {
        event.preventDefault();
        void perform(create);
      }}>
        <fieldset
          disabled={busy || loading}
          className="aw-form"
        >
          <label>
            Operation
            <select
              value={type}
              onChange={event => {
                setScheduleTime("");
                setApproveSchedule(false);
                setTargetLoading(true);
                setTargetError("");
                setTargets([]);
                setTarget("");
                setType(
                  event.target.value as WorkflowType
                );
              }}
            >
              <option value="company_summary">
                Summarize cached company listings
              </option>
              {!guest && (
                <option value="memory_context">
                  Prepare selected local memory
                </option>
              )}
              {!guest && (
                <option value="refresh_source">
                  Discover jobs from a configured source
                </option>
              )}
            </select>
          </label>

          <label>
            Target
            <select
              value={target}
              disabled={targetLoading}
              onChange={event =>
                setTarget(event.target.value)}
            >
              {!targets.length && (
                <option value="">
                  {targetLoading
                    ? "Loading targets..."
                    : targetError
                      ? "Unable to load targets"
                      : "No targets available"}
                </option>
              )}
              {type === "memory_context" && targets.length > 0 && (
                <option value="">Select a memory</option>
              )}
              {targets.map(row => (
                <option key={row.id} value={row.id}>
                  {row.label}
                </option>
              ))}
            </select>
          </label>

          {!guest && type === "memory_context" && (
            <label>
              Schedule time (optional, local time)
              <input
                type="datetime-local"
                value={scheduleTime}
                onChange={event => setScheduleTime(event.target.value)}
              />
            </label>
          )}

          <button
            type="submit"
            className="secondary-button"
            disabled={!target || targetLoading}
          >
            {!guest && type === "memory_context" && scheduleTime
              ? "Create scheduled workflow"
              : "Create workflow"}
          </button>
        </fieldset>
      </form>

      {targetError && (
        <p role="alert">{targetError}</p>
      )}

      {!targetLoading && !targetError && !targets.length && (
        <p className="muted">
          {type === "memory_context"
            ? "Save or activate a memory in the Memory workspace first."
            : "Configure job sources and refresh listings in the Career workspace first."}
        </p>
      )}

      <div className="aw-layout">
        <div className="aw-list">
          <h3>Recent workflows</h3>

          {loading ? (
            <p role="status">Loading workflows...</p>
          ) : listFailed ? (
            <p role="alert">
              Unable to load workflows. Select Refresh to retry.
            </p>
          ) : runs.length === 0 ? (
            <p className="muted">No workflows yet.</p>
          ) : (
            runs.map(run => (
              <button
                type="button"
                key={run.id}
                className="aw-run"
                disabled={busy}
                aria-pressed={detail?.id === run.id}
                onClick={() => void perform(
                  () => inspect(run.id),
                )}
              >
                <strong>
                  {LABELS[run.workflow_type] ??
                    run.workflow_type}
                </strong>
                <span>{run.status.replaceAll("_", " ")}</span>
                <small>{formatTime(run.created_at)}</small>
              </button>
            ))
          )}
        </div>

        <div className="aw-detail">
          {!detail ? (
            <p className="muted">
              Select a workflow to inspect its state,
              results and activity.
            </p>
          ) : (
            <>
              <h3>
                {LABELS[detail.workflow_type] ??
                  detail.workflow_type}
              </h3>

              <p role="status">
                Status: {detail.status.replaceAll("_", " ")}
              </p>

              {!guest &&
                detail.workflow_type === "memory_context" &&
                (
                  detail.schedule_authorization ||
                  (
                    detail.steps[0]?.attempt_count === 0 &&
                    detail.steps[0]?.available_at > detail.created_at
                  )
                ) && (
                  <div className="aw-step">
                    <strong>Scheduled execution</strong>

                    <p>
                      Scheduled time: {formatTime(
                        detail.schedule_authorization?.scheduled_at ??
                          detail.steps[0].available_at
                      )}
                    </p>

                    <p role="status">
                      Authorization: {
                        detail.schedule_authorization?.status ??
                        "Not authorized"
                      }
                    </p>

                    {detail.schedule_authorization && (
                      <p className="muted">
                        Expires: {formatTime(
                          detail.schedule_authorization.expires_at
                        )}
                      </p>
                    )}

                    {!detail.schedule_authorization &&
                      detail.status === "queued" &&
                      clockSeconds > 0 &&
                      detail.steps[0]?.available_at > clockSeconds && (
                        <>
                          <label>
                            <input
                              type="checkbox"
                              checked={approveSchedule}
                              disabled={busy}
                              onChange={event =>
                                setApproveSchedule(event.target.checked)}
                            />
                            Authorize this memory revision to run
                            unattended, including after logout.
                          </label>

                          <p className="muted">
                            Local preparation only. No provider
                            requests or external actions.
                          </p>

                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy || !approveSchedule}
                            onClick={() => void perform(async () => {
                              await authorizeScheduledWorkflow(detail);
                              setApproveSchedule(false);
                              await refresh();
                              await inspect(detail.id);
                            })}
                          >
                            Authorize scheduled execution
                          </button>
                        </>
                      )}

                    {detail.schedule_authorization?.status === "authorized" &&
                      (detail.status === "queued" ||
                        detail.status === "running") && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy}
                          onClick={() => void perform(async () => {
                            await revokeScheduledWorkflow(detail.id);
                            await refresh();
                            await inspect(detail.id);
                          })}
                        >
                          Revoke authorization
                        </button>
                      )}
                  </div>
                )}

              <div className="aw-actions">
                {(detail.status === "queued" ||
                  detail.status === "running") &&
                  !detail.schedule_authorization &&
                  (
                    detail.status === "running" ||
                    guest ||
                    (
                      clockSeconds > 0 &&
                      detail.steps[0]?.available_at <= clockSeconds
                    )
                  ) && (
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={busy}
                    onClick={() => void perform(
                      async () => {
                        await executeWorkflow(detail.id);
                        await refresh();
                        await inspect(detail.id);
                      },
                    )}
                  >
                    <Play size={15}/>
                    {detail.status === "running"
                      ? "Check or recover"
                      : detail.workflow_type === "refresh_source"
                        ? "Run Discovery Agent"
                        : "Execute locally"}
                  </button>
                )}

                {(detail.status === "queued" ||
                  detail.status === "running") &&
                  !detail.cancellation_requested && (
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={busy}
                      onClick={() => void perform(
                        async () => {
                          await cancelWorkflow(detail);
                          await refresh();
                          await inspect(detail.id);
                        },
                      )}
                    >
                      Cancel
                    </button>
                  )}
              </div>

              {!!detail.cancellation_requested && (
                <p className="muted">
                  Cancellation requested.
                </p>
              )}

              {detail.steps.map(step => (
                <div className="aw-step" key={step.id}>
                  <strong>{step.capability}</strong>
                  <p className="muted">
                    Attempts: {step.attempt_count}
                  </p>

                  {step.error_code && (
                    <p role="alert">
                      {step.error_code.replaceAll("_", " ")}
                    </p>
                  )}

                  {step.capability === "career.refresh_source" &&
                    step.output && (
                      <p role="status">
                        {step.output.result === "success"
                          ? `Retrieved ${Number(step.output.count ?? 0)} listings.`
                          : step.output.result === "cached"
                            ? "Existing job cache is current."
                            : step.output.result === "cooldown"
                              ? "Refresh deferred by provider limits."
                              : step.output.result === "limited"
                                ? "Retrieval limited. Previous jobs preserved."
                                : "Retrieval failed. Previous jobs preserved."}
                      </p>
                    )}

                  {step.capability === "memory.context" && step.output && (
                    <div role="status">
                      <p>Local context preparation completed.</p>
                      <p>Memory revision: {String(step.output.revision ?? "Unavailable")}</p>
                      <p>Input bytes: {String(step.output.input_bytes ?? "Unavailable")}</p>
                      <p>Serialized bytes: {String(step.output.serialized_bytes ?? "Unavailable")}</p>
                      <p className="muted">No AI provider request was made by this workflow.</p>
                    </div>
                  )}

                  {step.output && step.capability !== "memory.context" && (
                    <details>
                      <summary>Inspect stored result</summary>
                      <pre>
                        {JSON.stringify(step.output, null, 2)}
                      </pre>
                    </details>
                  )}
                </div>
              ))}

              <h3><Activity size={16}/> Activity</h3>

              <ol className="aw-events">
                {events.map(event => (
                  <li key={event.id}>
                    <span>
                      {event.event_type
                        .replace("workflow.", "")
                        .replaceAll("_", " ")}
                    </span>
                    <small>
                      {formatTime(event.created_at)}
                    </small>
                  </li>
                ))}
              </ol>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
