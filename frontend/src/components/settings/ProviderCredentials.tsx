"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Brain, X } from "lucide-react";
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

type Connection = {
  provider: Provider;
  revision: string;
  configured: boolean;
  model: string | null;
  enabled: boolean;
  eligible: boolean;
};

type Action = "replace" | "remove" | "configure" | "reveal" | "details";

const titles: Record<Action, string> = {
  replace: "Replace credential",
  remove: "Remove credential",
  configure: "Configure connection",
  reveal: "Reveal credential",
  details: "Connection details",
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
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef<AbortController | null>(null);
  const connection = connections.find(item => item.provider === operation?.provider);
  const diagnostic = providers?.providers.find(item => item.provider === operation?.provider);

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
        if (!controller.signal.aborted) setLoadError(failure.message);
      });
    return () => {
      controller.abort();
      pending.current?.abort();
    };
  }, [publicMode, reload]);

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
    setBusy(false);
    setRevealed("");
    setError("");
    setOperation(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!connection || !operation || pending.current || operation.action === "details") return;
    const { action, provider } = operation;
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
      action, provider, revision: connection.revision,
      password: password.value,
      ...(action === "replace" ? { credential: credential?.value } : {}),
      ...(action === "configure" ? { model: model || null, enabled } : {}),
    };
    password.value = "";
    if (credential) credential.value = "";
    try {
      const result = await request(body, controller.signal);
      if (controller.signal.aborted) return;
      if (action === "reveal") {
        setRevealed(result.credential);
        return;
      }
      pending.current = null;
      setConnections([]);
      setReload(value => value + 1);
      setNotice(action === "remove" ? "Credential removed from Aegis." : "Connection saved.");
      dialog.current?.close();
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Request failed.");
    } finally {
      if (pending.current === controller) pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const action = operation?.action;
  const title = action === "replace" && !connection?.configured ? "Configure credential" : action && titles[action];

  return (
    <section className="panel as-panel as-providers">
      <h2>AI providers</h2>
      {loadError && (
        <div className="as-provider-banner">
          <p className="as-error" role="alert">{loadError}</p>
          <button type="button" className="secondary-button" onClick={() => setReload(value => value + 1)}>Retry</button>
        </div>
      )}
      {notice && <p className="as-provider-notice" role="status">{notice}</p>}
      <div className="as-provider-grid">
        {(Object.keys(names) as Provider[]).map(provider => {
          const stored = connections.find(item => item.provider === provider);
          const status = providers?.providers.find(item => item.provider === provider);
          const live = status?.live_verified === true;
          return (
            <article className="as-provider" key={provider} aria-labelledby={`provider-${provider}`}>
              <div className="as-provider-heading">
                <Brain size={19} aria-hidden="true" />
                <h3 id={`provider-${provider}`}>{names[provider]}</h3>
              </div>
              <dl className="as-provider-facts">
                <div><dt>Credential</dt><dd>{publicMode ? "Owner only" : !stored ? (loadError ? "Unavailable" : "Checking…") : stored.configured ? <>Stored <span aria-hidden="true">••••••••</span></> : "Not configured"}</dd></div>
                <div><dt>Eligibility</dt><dd>{stored?.eligible ? "Approved" : "No approved route"}</dd></div>
                <div><dt>Live inference</dt><dd>{live ? "Verified" : "Unavailable"}</dd></div>
              </dl>
              <div className="as-provider-actions">
                {!publicMode && stored && (
                  <>
                    <button type="button" className="secondary-button" onClick={() => open(provider, "replace")}>{stored.configured ? "Replace" : "Set credential"}</button>
                    {stored.configured && (["reveal", "remove"] as const).map(item => (
                      <button type="button" className="secondary-button" key={item} onClick={() => open(provider, item)}>
                        {titles[item].split(" ")[0]}
                      </button>
                    ))}
                  </>
                )}
                <button type="button" className="secondary-button" onClick={() => open(provider, "details")}>Connection details</button>
              </div>
            </article>
          );
        })}
      </div>
      <div className="as-provider-fallback">
        <strong>Automatic fallback</strong>
        <span className="as-status">{providers?.fallback_enabled ? "Enabled" : "Disabled"}</span>
      </div>

      <dialog ref={dialog} className="as-provider-dialog" aria-labelledby="as-provider-dialog-title" onClose={close}>
        {operation && (
          <div className="as-provider-dialog-body">
            <header>
              <div>
                <p>{names[operation.provider]}</p>
                <h3 id="as-provider-dialog-title">{title}</h3>
              </div>
              <button type="button" className="secondary-button as-provider-close" aria-label="Close dialog" onClick={() => dialog.current?.close()}><X size={18} aria-hidden="true" /></button>
            </header>
            {action === "details" ? (
              <>
              <dl className="as-provider-facts">
                <div><dt>Requested model</dt><dd>{connection?.model ?? "None"}</dd></div>
                <div><dt>Runtime model</dt><dd>{diagnostic?.model ?? "Unavailable"}</dd></div>
                <div><dt>Enablement requested</dt><dd>{connection?.enabled ? "Yes" : "No"}</dd></div>
                <div><dt>Runtime status</dt><dd>{diagnostic?.status.replaceAll("_", " ") ?? "Unavailable"}</dd></div>
              </dl>
              {!publicMode && connection?.configured && (
                <div className="as-provider-dialog-actions">
                  <button className="secondary-button" type="button" onClick={() => open(operation.provider, "configure")}>Edit connection settings</button>
                </div>
              )}
              </>
            ) : revealed ? (
              <>
                <p className="as-muted">This credential is visible for up to 30 seconds.</p>
                <output className="as-provider-secret" aria-label="Revealed credential">{revealed}</output>
                <button className="secondary-button" type="button" data-hide-credential onClick={() => dialog.current?.close()}>Hide credential</button>
              </>
            ) : (
              <form onSubmit={submit} autoComplete="off">
                <fieldset disabled={busy}>
                  {action === "replace" && (
                    <label className="as-provider-field">API key
                      <input type="password" name="credential" autoComplete="off" spellCheck={false} maxLength={2048} pattern="[!-~]+" required />
                    </label>
                  )}
                  {action === "configure" && (
                    <>
                      <label className="as-provider-field">Requested model
                        <input name="model" defaultValue={connection?.model ?? ""} maxLength={128} spellCheck={false} />
                      </label>
                      <label className="as-provider-check"><input type="checkbox" name="enabled" defaultChecked={connection?.enabled} /> Request enablement</label>
                      <p className="as-muted">Live inference requires a separately approved route.</p>
                    </>
                  )}
                  {action === "remove" && <p className="as-muted">This removes the key from Aegis. Revoke it in the provider console if needed.</p>}
                  <label className="as-provider-field">Owner password
                    <input name="ownerPassword" type="password" autoComplete="current-password" maxLength={128} required aria-describedby={error ? "as-provider-form-error" : undefined} />
                  </label>
                  {error && <p className="as-error" role="alert" id="as-provider-form-error">{error}</p>}
                  <div className="as-provider-dialog-actions">
                    <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>Cancel</button>
                    <button type="submit" className="as-primary">
                      {busy ? "Authenticating…" : action === "reveal" ? "Authenticate and reveal" : action === "remove" ? "Authenticate and remove" : "Authenticate and save"}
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
