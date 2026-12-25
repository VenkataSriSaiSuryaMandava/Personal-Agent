"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  Brain,
  X,
  Sparkles,
  ShieldCheck,
  RefreshCw,
  ChevronDown,
  Zap,
  Network,
  Route,
  LockKeyhole,
} from "lucide-react";
import type { ProvidersResponse } from "@/lib/settings";
import { workspaceFetch } from "@/lib/session-client";

type Provider = "gemini" | "groq" | "openrouter" | "omniroute" | "freellmapi";

const names: Record<Provider, string> = {
  gemini: "Gemini",
  groq: "Groq Cloud",
  openrouter: "OpenRouter",
  omniroute: "OmniRoute",
  freellmapi: "FreeLLMAPI",
};

type UsageWindow = {
  used: number;
  limit: number;
  remaining: number;
  next_release_at: number | null;
};

type UsageStatus = {
  observed_at: number;
  minute: UsageWindow;
  day: UsageWindow;
  reported_input_tokens: number | null;
  token_report_count: number;
  provider_cooldown_until: number | null;
};

type Connection = {
  provider: Provider;
  revision: string;
  configured: boolean;
  model: string | null;
  enabled: boolean;
  eligible: boolean;
  reviewed?: boolean;
  validated?: boolean;
  needs_validation?: boolean;
  cloud_ready?: boolean;
  gateway_ready?: boolean;
  recommended_model?: string;
  usage?: UsageStatus | null;

};

type Action = "validate" | "disconnect" | "replace" | "remove" | "configure" | "reveal";

const titles: Record<Action, string> = {
  validate: "Validate & Connect",
  disconnect: "Disconnect",
  replace: "Replace credential",
  remove: "Remove credential",
  configure: "Configure connection",
  reveal: "Reveal credential",
};

async function request(body: object, signal?: AbortSignal) {
  const response = await workspaceFetch("/api/agent/settings/provider-credentials", {
    method: "POST",
    cache: "no-store",
    redirect: "error",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    const messages: Record<number, string> = {
      401: "Your session has expired.",
      403: "Owner authentication or credential revision was rejected.",
      422: "Check the credential and model fields.",
      429: "Owner authentication is temporarily rate limited.",
    };
    throw new Error(messages[response.status] ?? "Credential management is unavailable.");
  }
  return response.json();
}

function UsageMeter({
  label,
  usage,
}: {
  label: string;
  usage: UsageWindow;
}) {
  const percent = usage.limit > 0
    ? Math.min(100, Math.max(0, usage.used / usage.limit * 100))
    : 0;

  const tone = percent >= 90
    ? "danger"
    : percent >= 75
      ? "warning"
      : "healthy";

  return (
    <div className="sage-meter" data-tone={tone}>
      <div className="sage-meter-heading">
        <span>{label}</span>
        <div className="sage-meter-value">
          <strong>{usage.used.toLocaleString()}</strong>
          <span>/ {usage.limit.toLocaleString()}</span>
        </div>
      </div>

      <div
        className="sage-meter-track"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={usage.limit}
        aria-valuenow={Math.min(usage.used, usage.limit)}
        aria-valuetext={`${usage.used} used, ${usage.remaining} remaining`}
      >
        <div
          className="sage-meter-fill"
          style={{ width: `${percent}%` }}
        />
      </div>

      <div className="sage-meter-caption">
        <span>
          {usage.remaining.toLocaleString()} available
        </span>
        <span>{percent.toFixed(1)}% used</span>
      </div>

      {usage.remaining === 0 &&
        usage.next_release_at !== null && (
          <p className="sage-quota-warning">
            Next request slot:{" "}
            {new Date(
              usage.next_release_at * 1000
            ).toLocaleString()}
          </p>
      )}
    </div>
  );
}

export default function ProviderSettings({
  providers,
  publicMode,
}: {
  providers: ProvidersResponse | null;
  publicMode: boolean;
}) {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [operation, setOperation] = useState<{ provider: Provider; action: Action } | null>(null);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revealed, setRevealed] = useState("");
  const [failed,setFailed] = useState<Provider | null>(null);
  const [checking,setChecking] = useState<Provider | null>(null);
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const [expanded, setExpanded] =
    useState<Provider | null>("gemini");
  const [providerTab, setProviderTab] =
    useState<"overview" | "manage">("overview");
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef<AbortController | null>(null);
  const connection = connections.find(item => item.provider === operation?.provider);

  useEffect(() => {
    if (publicMode) return;
    const controller = new AbortController();
    void request({ action: "list" }, controller.signal)
      .then(result => {
        if (controller.signal.aborted) return;
        setConnections(result.connections);
        setLoadError("");
      })
      .catch((failure: Error) => {
        if (!controller.signal.aborted) {
          setConnections([]);
          setLoadError(failure.message);
        }
      });
    return () => {
      controller.abort();
      pending.current?.abort();
    };
  }, [publicMode, reload]);

  useEffect(() => {
    if (publicMode) return;
    const refresh = () => {
      if (!document.hidden && !pending.current && !dialog.current?.open) setReload(value=>value+1);
    };
    window.addEventListener("focus",refresh);
    const timer = window.setInterval(refresh, 60000);
    return () => {
      window.removeEventListener("focus",refresh);
      window.clearInterval(timer);
    };
  }, [publicMode]);

  useEffect(() => {
    const closeSensitive = () => {
      if (dialog.current?.open) dialog.current.close();
    };
    const hideWhenBackgrounded = () => {
      if (document.hidden) closeSensitive();
    };
    window.addEventListener("pagehide", closeSensitive);
    window.addEventListener("aegis-session-expired", closeSensitive);
    document.addEventListener("visibilitychange", hideWhenBackgrounded);
    return () => {
      window.removeEventListener("pagehide", closeSensitive);
      window.removeEventListener("aegis-session-expired", closeSensitive);
      document.removeEventListener("visibilitychange", hideWhenBackgrounded);
    };
  }, []);

  useEffect(() => {
    if (!operation || !dialog.current) return;
    if (!dialog.current.open) dialog.current.showModal();
    if (operation.action === "configure") dialog.current.querySelector<HTMLInputElement>('[name="model"]')?.focus();
  }, [operation]);

  useEffect(() => {
    if (!revealed) return;
    dialog.current?.querySelector<HTMLButtonElement>("[data-hide-credential]")?.focus();
    const timer = window.setTimeout(() => dialog.current?.close(), 30_000);
    return () => window.clearTimeout(timer);
  }, [revealed]);

  function open(provider: Provider, action: Action) {
    if (publicMode) return;
    setError("");
    setNotice("");
    setOperation({ provider, action });
  }

  function close() {
    const inflight = pending.current;
    pending.current = null;
    if (inflight) {
      inflight.abort();
      setReload(value => value + 1);
    }
    setChecking(null);
    setBusy(false);
    setRevealed("");
    setError("");
    setOperation(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!connection || !operation || pending.current) return;
    const { action, provider } = operation;
    const checkingGemini = action === "validate";
    if (checkingGemini) setChecking(provider);
    const form = event.currentTarget;
    const data = new FormData(form);
    const model = String(data.get("model") ?? "").trim();
    const enabled = data.get("enabled") === "on";
    if (action === "configure" && enabled && !model) {
      setError("Enter a model before requesting enablement.");
      form.querySelector<HTMLInputElement>('[name="model"]')?.focus();
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    const password = form.elements.namedItem("ownerPassword") as HTMLInputElement;
    const credential = form.elements.namedItem("credential") as HTMLInputElement | null;
    const body = {
      action: action === "disconnect" ? "configure" : action, provider, revision: connection.revision,
      password: password.value,
      ...(action === "replace" ? { credential: credential?.value } : {}),
      ...(action === "disconnect" ? { model: connection.model, enabled:false } : {}),
      ...(action === "configure" ? { model: model || null, enabled } : {}),
    };
    password.value = "";
    if (credential) credential.value = "";
    try {
      const result = await request(body, controller.signal);
      if (controller.signal.aborted) return;
      if (action!=="reveal") setFailed(result.failure ? provider : null);
      if (result.failure) {
        const reasons: Record<string,string> = {
          review: "The private free-tier review is missing, expired or belongs to a different credential. Verify billing and renew the review.",
          controls: "Cloud inference is disabled. Check Owner settings, service switches and emergency stop.",
          denied: "The route was denied. Check the model, current key revision and gateway permissions.",
          quota: "Project quota reached. Check the current quota window before retrying.",
          provider: "Gemini could not validate the key. Check API restrictions and gateway connectivity.",
          response: "Gemini returned an unexpected validation response."
        };
        setNotice(reasons[result.failure] ?? "Validation failed. Check the connection.");
      }
      if (action === "reveal") {
        setRevealed(result.credential);
        return;
      }
      pending.current = null;
      setConnections([]);
      setReload(value => value + 1);
      if (!result.failure) setNotice(checkingGemini ? "Gemini connection validated." :
        action === "disconnect" ? "Gemini disconnected." :
        action === "remove" ? "Credential removed." :
        action === "replace" ? "Credential stored. Review the new revision before connecting." : "Configuration saved.");
      dialog.current?.close();
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure instanceof Error ? failure.message : "Request failed.");
        if (checkingGemini) {setFailed(provider);setReload(value=>value+1);}
      }
    } finally {
      if (pending.current === controller) pending.current = null;
      if (!controller.signal.aborted) setChecking(null);
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const action = operation?.action;
  const title = action === "replace" && !connection?.configured ? "Configure credential" : action && titles[action];

  return (
    <section className="panel as-panel as-providers">
      <header className="sage-page-heading">
        <h2>AI &amp; Models</h2>
        <p>Manage your AI connections and usage.</p>
      </header>
      {loadError && (
        <div className="as-provider-banner">
          <p className="as-error" role="alert">{loadError}</p>
          <button type="button" className="secondary-button" onClick={() => setReload(value => value + 1)}>Retry</button>
        </div>
      )}
      {notice && <p className="as-provider-notice" role="status">{notice}</p>}
      <div className="ups-summary">
        <div>
          <span>Connected</span>
          <strong className="ups-green">
            {publicMode || loadError || !connections.length
              ? "—"
              : connections.filter(item =>
                  item.provider === "gemini"
                    ? item.enabled &&
                      item.validated &&
                      item.reviewed &&
                      item.cloud_ready
                    : item.enabled &&
                      item.eligible &&
                      providers?.providers.some(status =>
                        status.provider === item.provider &&
                        status.live_verified
                      )
                ).length}
          </strong>
        </div>

        <div>
          <span>Providers</span>
          <strong>{Object.keys(names).length}</strong>
        </div>

        <div>
          <span>Gemini spending limit</span>
          <strong>{publicMode ? "—" : "$0"}</strong>
        </div>
      </div>

      <div className="ups-section-heading">
        <h3>AI providers</h3>

        <button
          type="button"
          className="ups-quiet-button"
          disabled={publicMode || busy}
          onClick={() => setReload(value => value + 1)}
        >
          <RefreshCw size={15} aria-hidden="true" />
          Refresh
        </button>
      </div>

      <div className="ups-provider-list">
        {(Object.keys(names) as Provider[]).map(provider => {
          const stored = connections.find(
            item => item.provider === provider
          );

          const status = providers?.providers.find(
            item => item.provider === provider
          );

          const gemini = provider === "gemini";

          const live = !publicMode && Boolean(
            stored?.enabled &&
            (gemini
              ? stored.validated &&
                stored.reviewed &&
                stored.cloud_ready
              : stored.eligible &&
                status?.live_verified)
          );

          const state = publicMode
            ? "Owner only"
            : checking === provider
              ? "Validating"
              : !stored
                ? loadError
                  ? "Unavailable"
                  : "Checking"
                : live
                  ? "Connected"
                  : failed === provider
                    ? "Validation failed"
                    : gemini &&
                      stored.configured &&
                      !stored.reviewed
                      ? "Review required"
                      : stored.enabled &&
                        stored.validated
                        ? "Blocked"
                        : stored.configured &&
                          stored.needs_validation
                          ? "Validation required"
                          : stored.enabled
                            ? "Pending"
                            : "Disconnected";

          const tone = live
            ? "healthy"
            : [
                "Validating",
                "Review required",
                "Validation required",
                "Pending",
              ].includes(state)
              ? "warning"
              : [
                  "Disconnected",
                  "Blocked",
                  "Validation failed",
                ].includes(state)
                ? "danger"
                : "neutral";

          const Icon = {
            gemini: Sparkles,
            groq: Zap,
            openrouter: Network,
            omniroute: Route,
            freellmapi: Brain,
          }[provider];

          const isExpanded = expanded === provider;

          const usage = !publicMode
            ? stored?.usage
            : null;

          const credential = publicMode
            ? "Owner access required"
            : !stored
              ? "Credential status unavailable"
              : stored.configured
                ? "Credential stored"
                : "Not configured";

          return (
            <article
              className="ups-provider"
              data-tone={tone}
              key={provider}
            >
              <button
                type="button"
                className="ups-provider-header"
                aria-expanded={isExpanded}
                aria-controls={`ups-panel-${provider}`}
                onClick={() => {
                  setExpanded(
                    isExpanded ? null : provider
                  );
                  setProviderTab("overview");
                }}
              >
                <span className="ups-provider-icon">
                  <Icon size={20} aria-hidden="true" />
                </span>

                <span className="ups-provider-name">
                  <strong>{names[provider]}</strong>
                  <small>
                    {publicMode
                      ? credential
                      : stored?.model ??
                        credential}
                  </small>
                </span>

                <span className="ups-state">
                  <span
                    className="ups-status-dot"
                    aria-hidden="true"
                  />
                  {state}
                </span>

                <ChevronDown
                  size={17}
                  className="ups-chevron"
                  aria-hidden="true"
                />
              </button>

              {isExpanded && (
                <div
                  id={`ups-panel-${provider}`}
                  className="ups-provider-body"
                >
                  <div
                    className="ups-tabs"
                    role="group"
                    aria-label={`${names[provider]} sections`}
                  >
                    <button
                      type="button"
                      aria-pressed={providerTab === "overview"}
                      onClick={() =>
                        setProviderTab("overview")
                      }
                    >
                      Overview &amp; usage
                    </button>

                    <button
                      type="button"
                      aria-pressed={providerTab === "manage"}
                      onClick={() =>
                        setProviderTab("manage")
                      }
                    >
                      Manage connection
                    </button>
                  </div>

                  {publicMode ? (
                    <p className="ups-information">
                      Provider management and private
                      usage are available only to the Owner.
                    </p>
                  ) : providerTab === "overview" ? (
                    <div className="ups-overview">
                      {usage ? (
                        <>
                          <UsageMeter
                            label="Requests per minute"
                            usage={usage.minute}
                          />

                          <UsageMeter
                            label="Requests in 24 hours"
                            usage={usage.day}
                          />
                        </>
                      ) : (
                        <div className="ups-usage-unavailable">
                          {[
                            "Requests per minute",
                            "Requests in 24 hours",
                          ].map(label => (
                            <div
                              className="ups-empty-meter"
                              key={label}
                            >
                              <div>
                                <span>{label}</span>
                                <strong>—</strong>
                              </div>
                              <div
                                className="sage-meter-track"
                                aria-hidden="true"
                              />
                              <small>Usage unavailable</small>
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="ups-metrics">
                        <div>
                          <span>Reported input tokens</span>
                          <strong>
                            {usage?.reported_input_tokens
                              ?.toLocaleString() ?? "—"}
                          </strong>
                        </div>

                        <div>
                          <span>Billing review</span>
                          <strong>
                            {gemini && stored?.reviewed
                              ? "Free tier"
                              : "—"}
                          </strong>
                        </div>
                      </div>

                      {usage &&
                        usage.provider_cooldown_until !== null &&
                        usage.provider_cooldown_until >
                          usage.observed_at && (
                          <p className="sage-quota-warning">
                            Provider cooldown until{" "}
                            {new Date(
                              usage.provider_cooldown_until * 1000
                            ).toLocaleTimeString()}
                          </p>
                        )}

                      <div className="ups-overview-footer">
                        <span>
                          <LockKeyhole
                            size={14}
                            aria-hidden="true"
                          />
                          {credential}
                        </span>

                        {usage && (
                          <small>
                            Aegis usage ·{" "}
                            {new Date(
                              usage.observed_at * 1000
                            ).toLocaleTimeString()}
                          </small>
                        )}
                      </div>
                    </div>
                  ) : (
                    <div className="ups-management">
                      <div className="ups-management-row">
                        <div>
                          <strong>API credential</strong>
                          <small>
                            {stored?.configured
                              ? "Stored securely ••••••••"
                              : credential}
                          </small>
                        </div>

                        <button
                          type="button"
                          className="ups-quiet-button"
                          disabled={!stored || busy}
                          onClick={() =>
                            open(provider, "replace")
                          }
                        >
                          {stored?.configured
                            ? "Replace key"
                            : "Add key"}
                        </button>
                      </div>

                      <div className="ups-management-row">
                        <div>
                          <strong>Model</strong>
                          <small>
                            {stored?.model ??
                              stored?.recommended_model ??
                              "Not selected"}
                          </small>
                        </div>

                        <button
                          type="button"
                          className="ups-quiet-button"
                          disabled={!stored?.configured || busy}
                          onClick={() =>
                            open(provider, "configure")
                          }
                        >
                          Edit
                        </button>
                      </div>

                      <dl className="ups-connection-facts">
                        <div>
                          <dt>Route eligibility</dt>
                          <dd>
                            {stored?.eligible
                              ? "Approved"
                              : "Not approved"}
                          </dd>
                        </div>

                        {gemini && (
                          <>
                            <div>
                              <dt>Credential validation</dt>
                              <dd
                                className={
                                  stored?.validated
                                    ? "ups-green"
                                    : "ups-amber"
                                }
                              >
                                {stored?.validated
                                  ? "Passed"
                                  : "Required"}
                              </dd>
                            </div>

                            <div>
                              <dt>Runtime authorization</dt>
                              <dd
                                className={
                                  stored?.cloud_ready
                                    ? "ups-green"
                                    : "ups-amber"
                                }
                              >
                                {stored?.cloud_ready
                                  ? "Ready"
                                  : "Not ready"}
                              </dd>
                            </div>

                            <div>
                              <dt>Billing review</dt>
                              <dd
                                className={
                                  stored?.reviewed
                                    ? "ups-green"
                                    : "ups-amber"
                                }
                              >
                                {stored?.reviewed
                                  ? "Current"
                                  : "Required"}
                              </dd>
                            </div>
                          </>
                        )}
                      </dl>

                      {gemini &&
                        stored?.model &&
                        stored.recommended_model &&
                        stored.model !== stored.recommended_model && (
                          <p className="ups-information">
                            Validation selects{" "}
                            {stored.recommended_model}.
                            Your encrypted key is retained.
                          </p>
                        )}

                      <div className="ups-management-actions">
                        {stored?.configured && (
                          <>
                            <button
                              type="button"
                              className="ups-quiet-button"
                              disabled={busy}
                              onClick={() =>
                                open(provider, "reveal")
                              }
                            >
                              Reveal key
                            </button>

                            <button
                              type="button"
                              className="ups-quiet-button ups-danger"
                              disabled={busy}
                              onClick={() =>
                                open(provider, "remove")
                              }
                            >
                              Remove
                            </button>
                          </>
                        )}

                        {gemini && stored?.configured && (
                          <>
                            {stored.enabled && (
                              <button
                                type="button"
                                className="ups-quiet-button ups-danger"
                                disabled={busy}
                                onClick={() =>
                                  open(provider, "disconnect")
                                }
                              >
                                Disconnect
                              </button>
                            )}

                            <button
                              type="button"
                              className="ups-primary-button"
                              disabled={busy}
                              onClick={() =>
                                open(provider, "validate")
                              }
                            >
                              {live
                                ? "Revalidate"
                                : "Validate & Connect"}
                            </button>
                          </>
                        )}
                      </div>

                      {!gemini && !stored?.eligible && (
                        <p className="ups-information">
                          Saving a credential does not
                          authorize live inference.
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </article>
          );
        })}
      </div>

      <div className="ups-fallback">
        <ShieldCheck size={18} aria-hidden="true" />

        <span>
          <strong>Automatic fallback</strong>
          <small>Approved providers only</small>
        </span>

        <strong className="ups-fallback-state">
          {providers
            ? providers.fallback_enabled
              ? "Enabled"
              : "Disabled"
            : "Unavailable"}
        </strong>
      </div>

      <dialog ref={dialog} className="as-provider-dialog ups-secure-dialog" aria-labelledby="as-provider-dialog-title" onClose={close}>
        {operation && (
          <div className="as-provider-dialog-body">
            <header>
              <div className="ups-dialog-heading">
                <span className="ups-dialog-icon">
                  <ShieldCheck
                    size={23}
                    aria-hidden="true"
                  />
                </span>

                <div>
                  <p>
                    {names[operation.provider]} · Secure action
                  </p>

                  <h3 id="as-provider-dialog-title">
                    {title}
                  </h3>
                </div>
              </div>
              <button type="button" className="secondary-button as-provider-close" aria-label="Close dialog" onClick={() => dialog.current?.close()}><X size={18} aria-hidden="true" /></button>
            </header>
            {revealed ? (
              <>
                <p className="as-muted">This credential is visible for up to 30 seconds.</p>
                <output className="as-provider-secret" aria-label="Revealed credential">{revealed}</output>
                <button className="secondary-button" type="button" data-hide-credential onClick={() => dialog.current?.close()}>Hide credential</button>
              </>
            ) : (
              <form key={action} onSubmit={submit} autoComplete="off">
                <fieldset disabled={busy}>
                  <p className="ups-secure-notice">
                    <LockKeyhole
                      size={15}
                      aria-hidden="true"
                    />
                    Owner authentication required
                  </p>
                  {action === "replace" && (
                    <label className="as-provider-field">API key
                      <input type="password" name="credential" autoComplete="off" spellCheck={false} maxLength={2048} pattern="[!-~]+" required />
                    </label>
                  )}
                  {action === "configure" && (
                    <>
                      <label className="as-provider-field">Requested model
                        <input name="model" defaultValue={connection?.model ?? connection?.recommended_model ?? ""} maxLength={128} spellCheck={false} />
                      </label>
                      {operation.provider !== "gemini" && <label className="as-provider-check"><input type="checkbox" name="enabled" defaultChecked={connection?.enabled} /> Request enablement</label>}
                      <p className="as-muted">Live inference requires a separately approved route.</p>
                    </>
                  )}
                  {action === "validate" && <p>Use {connection?.recommended_model} for one synthetic check. Successful validation enables inference within the approved review scope. Spending limit $0.</p>}
                  {action === "disconnect" && <p>Disable inference and retain the encrypted credential.</p>}
                  {action === "remove" && <p className="as-muted">This removes the key from Aegis. Revoke it in the provider console if needed.</p>}
                  <label className="as-provider-field">Owner password
                    <input name="ownerPassword" type="password" autoComplete="current-password" maxLength={128} required aria-describedby={error ? "as-provider-form-error" : undefined} />
                  </label>
                  {error && <p className="as-error" role="alert" id="as-provider-form-error">{error}</p>}
                  <div className="as-provider-dialog-actions">
                    <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>Cancel</button>
                    <button
                      type="submit"
                      className={
                        action === "remove" ||
                        action === "disconnect"
                          ? "ups-destructive-button"
                          : "ups-primary-button"
                      }
                    >
                      {busy ? (action==="validate" ? "Validating…" : "Authenticating…") : action==="validate" ? "Validate & Connect" : action==="disconnect" ? "Disconnect" : action === "reveal" ? "Authenticate and reveal" : action === "remove" ? "Authenticate and remove" : "Authenticate and save"}
                    </button>
                  </div>
                </fieldset>
              </form>
            )}
          </div>
        )}
      </dialog>
    </section>
  );
}
