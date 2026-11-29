"use client";

import {
  useState,
  useEffect,
  useRef,
  type ReactNode,
  type FormEvent,
} from "react";

import {
  Shield,
  UserRound,
  Eye,
  EyeOff,
  LockKeyhole,
  LogOut,
} from "lucide-react";


import AegisIntelligence, {
  AegisLaunchStory,
} from "./AegisIntelligence";
import "./auth-screen.css";
import { SessionActionContext } from "./SessionAction";
import { useVisualMotion } from "@/lib/appearance-motion";
import {
  acceptSession,
  hasSessionBinding,
  clearWorkspaceSession,
  notifySessionChange,
  workspaceFetch,
} from "@/lib/session-client";

import { writeWorkspaceLocation } from "@/lib/workspace-location";

import {
  rememberActiveConversation,
} from "@/lib/conversation-location";

type AuthState =
  | "checking"
  | "locked"
  | "authenticated"
  | "unavailable";

export default function AuthGate({
  children,
  publicMode,
}: {
  children: (guest: boolean) => ReactNode;
  publicMode: boolean;
}) {
  const [state, setState] = useState<AuthState>("checking");
  const [guest, setGuest] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ownerDialog = useRef<HTMLDialogElement>(null);
  const motion = useVisualMotion();
  const [entryPhase, setEntryPhase] = useState<"login" | "laptop" | "network">("login");

  function openEntry() {
    const dialog = ownerDialog.current;
    if (!dialog || dialog.open || state !== "locked" || busy) return;
    const animate = motion && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    setEntryPhase(animate ? "laptop" : "login");
    dialog.showModal();
  }

  useEffect(() => {
    if (entryPhase === "login" || state !== "locked") return;
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    let timer: number | undefined;
    function schedule() {
      window.clearTimeout(timer);
      if (!motion || media.matches) {
        timer = window.setTimeout(() => setEntryPhase("login"), 0);
      } else if (!document.hidden) {
        timer = window.setTimeout(() => setEntryPhase(entryPhase === "laptop" ? "network" : "login"), entryPhase === "laptop" ? 3200 : 2800);
      }
    }
    schedule();
    document.addEventListener("visibilitychange", schedule);
    media.addEventListener("change", schedule);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", schedule);
      media.removeEventListener("change", schedule);
    };
  }, [entryPhase, motion, state]);

  useEffect(() => {
    if (state !== "locked" || !ownerDialog.current?.open) return;
    const selector = entryPhase === "login" ? (publicMode ? ".aegis-auth-submit" : "#owner-username") : ".aegis-entry-skip";
    ownerDialog.current.querySelector<HTMLElement>(selector)?.focus();
  }, [entryPhase, state, publicMode]);

  useEffect(() => {
    let active = true;

    async function check() {
      try {
        const response = await fetch("/api/auth/session", {
          cache: "no-store",
          signal: AbortSignal.timeout(12000),
        });

        if (!active) return;

        const body = await response.json();

        if (!active) return;

        setGuest(body.role === "guest");

        setState(
          response.ok && body.authenticated === true &&
            acceptSession(response) &&
            (body.role === "guest" ||
              (!publicMode && body.role === "owner"))
            ? "authenticated"
            : response.status === 401
              ? "locked"
              : "unavailable"
        );
      } catch {
        if (active) setState("unavailable");
      }
    }

    void check();

    function expired() {
      active = false;
      clearWorkspaceSession();
      rememberActiveConversation(null);
      setState("locked");
    }

    function changed(event: StorageEvent) {
      if (event.key === "aegis-session-change") {
        active = false;
        expired();
        window.location.reload();
      }
    }

    window.addEventListener("storage", changed);
    window.addEventListener("aegis-session-expired", expired);

    return () => {
      active = false;
      window.removeEventListener("storage", changed);

      window.removeEventListener(
        "aegis-session-expired",
        expired
      );
    };
  }, [publicMode]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    setBusy(true);
    setError("");

    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          username,
          password,
        }),
        cache: "no-store",
        signal: AbortSignal.timeout(12000),
      });

      const result = await response.json();

      if (
        response.ok &&
        result.authenticated === true &&
        result.role === "owner" &&
        hasSessionBinding(response)
      ) {
        clearWorkspaceSession();
        rememberActiveConversation(null);
        writeWorkspaceLocation(
          window.location.pathname === "/career"
            ? "jobs"
            : window.location.pathname === "/assistant"
              ? "chat"
              : "overview",
          "general",
          true,
        );
        notifySessionChange();
        window.location.reload();
      } else {
        setError(
          response.status === 429
            ? "Too many attempts. Please wait before retrying."
            : response.status === 401
              ? "Invalid username or password."
              : "Authentication unavailable."
        );
      }
    } catch {
      setError("Unable to connect to local authentication.");
    } finally {
      setPassword("");
      setShowPassword(false);
      setBusy(false);
    }
  }

  async function startPublicSession() {
    if (busy) return;

    setBusy(true);
    setError("");

    try {
      const response = await fetch("/api/auth/guest", {
        method: "POST",
        cache: "no-store",
        signal: AbortSignal.timeout(12000),
      });

      const result = await response.json();

      if (
        response.ok &&
        result.authenticated === true &&
        result.role === "guest" &&
        hasSessionBinding(response)
      ) {
        clearWorkspaceSession();
        rememberActiveConversation(null);
        writeWorkspaceLocation(
          window.location.pathname === "/career"
            ? "jobs"
            : window.location.pathname === "/assistant"
              ? "chat"
              : "overview",
          "general",
          true,
        );
        notifySessionChange();
        window.location.reload();
      } else {
        setError(
          response.status === 429
            ? "Public workspace is busy. Please try again later."
            : "Unable to start a public session."
        );
      }
    } catch {
      setError("Unable to connect to the public workspace.");
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    if (busy) return;

    setBusy(true);
    setError("");

    try {
      const response = await workspaceFetch("/api/auth/logout", {
        method: "POST",
        cache: "no-store",
        signal: AbortSignal.timeout(12000),
      });

      if (!response.ok) {
        throw new Error("Logout failed");
      }

      clearWorkspaceSession();
      rememberActiveConversation(null);
      notifySessionChange();
      window.location.reload();
    } catch {
      setError("Logout failed. Please retry.");
    } finally {
      setBusy(false);
    }
  }

  if (state === "authenticated") {
    return (
      <>


        {error && (
          <div role="alert" className="aegis-auth-error">
            {error}
          </div>
        )}

        <SessionActionContext.Provider value={
          <button
            type="button"
            className="secondary-button career-signout"
            onClick={logout}
            disabled={busy}
          >
            <LogOut size={16} />
            {busy
              ? "Signing out..."
              : guest ? "End session" : "Sign out"}
          </button>
        }>
          {children(guest)}
        </SessionActionContext.Provider>
      </>
    );
  }

  return (
    <AegisIntelligence>
      <aside className="aegis-auth-hero">
        <div className="aegis-auth-hero-brand">
          <Shield size={25} />
          <strong>Aegis Intelligence</strong>
        </div>

        <AegisLaunchStory />

        <div className="aegis-auth-hero-footer">
          Personal intelligence. Intentional control.
        </div>
      </aside>
      {state === "locked" && (
        <div className="aegis-film-access aegis-film-entry">
          <button
            type="button"
            className="aegis-film-primary"
            aria-haspopup="dialog"
            disabled={busy}
            onClick={openEntry}
          >
            Get started <span aria-hidden="true">→</span>
          </button>
        </div>
      )}
      <dialog
        ref={ownerDialog}
        className="aegis-film-dialog"
        data-entry-phase={state === "locked" ? entryPhase : "login"}
        aria-label={publicMode ? "Guest workspace access" : "Secure workspace access"}
        onCancel={event => {
          if (busy) event.preventDefault();
        }}
        onClose={() => { setEntryPhase("login"); setPassword(""); setShowPassword(false); setError(""); }}
        open={state !== "locked" ? true : undefined}
      >
        {state === "locked" && (
          <button
            type="button"
            className="aegis-film-close"
            aria-label="Close workspace access"
            disabled={busy}
            onClick={() => ownerDialog.current?.close()}
          >
            ×
          </button>
        )}
      {state === "locked" && entryPhase !== "login" ? (
        <section className="aegis-entry-film" aria-label="Aegis product introduction">
          <div className="aegis-entry-brand"><Shield size={22}/> Aegis Intelligence</div>
          <div className="aegis-entry-scene" key={entryPhase}>
            {entryPhase === "laptop" ? (
              <>
                <div className="aegis-entry-copy"><small>AEGIS INTELLIGENCE</small><h2>Open a world<br/><span>of possibilities.</span></h2></div>
                <div className="aegis-entry-product-preview" aria-hidden="true">
                  <div className="aegis-entry-screen">
                    <div className="aegis-entry-mini-nav"><strong>◇ Aegis</strong>{[["WORKSPACE","Overview","AI Assistant","Tasks","Career"],["PRODUCTIVITY","Email","Calendar","Research","Coding","Browser"],["SYSTEM","Memory","Approvals","Settings"]].map(([group,...labels])=><div className="entry-nav-group" key={group}><small>{group}</small>{labels.map(label=><span key={label} data-active={label==="Overview"}>{label}</span>)}</div>)}</div>
                    <div className="entry-full-body">
                      <header><strong>Overview</strong><span>Illustrative preview · Secure access</span></header>
                      <div className="entry-full-hero"><small>SYSTEM OVERVIEW</small><strong>Make more<br/><span>of every day.</span></strong><p>View service status, security controls and available features.</p><div className="entry-full-orb"><div className="launch-orb-skin"/></div></div>
                      <div className="entry-action-grid">{[["Start a conversation","Explore ideas and work through code","Ask Aegis"],["Advance your career","Discover roles and manage applications","Open Career"],["Control your workspace","Manage preferences and security","Open Settings"]].map(([title,description,action],i)=><section key={title} data-tone={i}><strong>{title}</strong><p>{description}</p><b>{action} →</b></section>)}</div>
                      <div className="entry-detail-grid"><section><strong>Workspace records</strong><div className="entry-record-grid">{["Open tasks","Interviews","Pending decisions","Planned events","Tasks","Career","Email","Calendar","Research","Coding","Browser","Memory","Approvals"].map((label,i)=><div key={label} data-tone={i%6}><span>{label}</span><b>—</b></div>)}</div></section><div className="entry-status-stack"><section><strong>System status</strong><p>Backend · Database · AI provider</p><small>Available after sign in</small></section><section><strong>Approvals</strong><p>Review pending decisions</p></section><section><strong>Agent execution</strong><p>Local career operations · External accounts not connected</p><b>Agent diagnostics</b></section></div></div>
                    </div>
                  </div>
                </div>
                <p>Designed around you.</p>
              </>
            ) : (
              <>
                <div className="aegis-entry-copy"><small>ONE CONNECTED WORKSPACE</small><h2>Everything.<br/><span>Working together.</span></h2></div>
                <svg className="aegis-entry-network" viewBox="0 0 620 240" role="img" aria-label="Aegis connects Career, Assistant, Research, Memory and Documents">
                  <defs><linearGradient id="aegisEntrySpectrum"><stop stopColor="#009cff"/><stop offset=".35" stopColor="#825aff"/><stop offset=".7" stopColor="#f04aad"/><stop offset="1" stopColor="#ffad52"/></linearGradient></defs>
                  <g className="aegis-entry-connections" stroke="url(#aegisEntrySpectrum)" fill="none" strokeWidth="2.5"><path d="M310 115 Q220 40 92 36 M310 115 Q400 40 528 36 M310 115 Q220 190 92 190 M310 115 Q400 190 528 190 M310 115 V220"/></g>
                  {([[92,36,"Career"],[528,36,"Assistant"],[92,190,"Research"],[528,190,"Memory"],[310,220,"Documents"]] as const).map(([x,y,label],index) => <g key={label} className="aegis-entry-node" data-tone={index%6} style={{animationDelay:`${index * 120}ms`}}><rect x={x-66} y={y-18} width="132" height="36" rx="12"/><text x={x} y={y+5} textAnchor="middle">{label}</text></g>)}
                  <circle cx="310" cy="115" r="48" fill="var(--auth-panel)" stroke="url(#aegisEntrySpectrum)" strokeWidth="5"/><path d="M310 88 Q315 110 337 115 Q315 120 310 142 Q305 120 283 115 Q305 110 310 88Z" fill="url(#aegisEntrySpectrum)"/>
                </svg>
                <p>Personal by design. Under your control.</p>
              </>
            )}
          </div>
          <div className="aegis-entry-footer"><button type="button" className="aegis-entry-skip" onClick={() => setEntryPhase("login")}>Skip introduction →</button></div>
        </section>
      ) : <div className="aegis-login-device" data-framed={state === "locked"}>
        <div className="aegis-login-display">
          <div className="aegis-login-camera" aria-hidden="true"/>
          <section className="aegis-auth-card">
        <div className="aegis-auth-icon">
          <Shield size={36} />
        </div>

        <div className="aegis-auth-eyebrow">
          {publicMode
            ? "PUBLIC INTELLIGENCE WORKSPACE"
            : "PRIVATE INTELLIGENCE WORKSPACE"}
        </div>

        <h1>{publicMode ? "Explore Aegis" : "Welcome to Aegis"}</h1>

        <p>{publicMode
          ? "Explore the functional Aegis workspace with AI disabled."
          : "Secure access to your personal assistant."}</p>

        {state === "checking" ? (
          <p role="status">Verifying secure session...</p>
        ) : state === "unavailable" ? (
          <>
            <p role="alert">
              Authentication is unavailable.
            </p>

            <button
              className="aegis-auth-submit"
              onClick={() => window.location.reload()}
            >
              Retry connection
            </button>
          </>
        ) : publicMode ? (
          <>
            <p>
              Your workspace is temporary and isolated from other
              visitors. Use sample information rather than sensitive
              personal records.
            </p>
            {error && (
              <div role="alert" className="aegis-auth-error">
                {error}
              </div>
            )}
            <button
              type="button"
              className="aegis-auth-submit"
              disabled={busy}
              onClick={() => void startPublicSession()}
            >
              {busy ? "Starting workspace..." : "Explore as Guest"}
            </button>
          </>
        ) : (
          <form onSubmit={login}>
            <label htmlFor="owner-username">
              Username
            </label>

            <div className="aegis-auth-field">
              <UserRound size={18} aria-hidden="true" />
              <input
              placeholder="Enter your username"
              id="owner-username"
              name="username"
              autoComplete="username"
              value={username}
              onChange={(event) =>
                setUsername(event.target.value)
              }
              maxLength={128}
              required
              disabled={busy}
            />

            </div>

            <label htmlFor="owner-password">
              Password
            </label>

            <div className="aegis-auth-field">
              <LockKeyhole size={18} aria-hidden="true" />
              <input
              placeholder="Enter your password"
              id="owner-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(event) =>
                setPassword(event.target.value)
              }
              maxLength={128}
              required
              disabled={busy}
            />
              <button
                type="button"
                className="aegis-password-toggle"
                aria-label={showPassword
                  ? "Hide password"
                  : "Show password"}
                aria-pressed={showPassword}
                disabled={busy}
                onClick={() => setShowPassword(value => !value)}
              >
                {showPassword
                  ? <EyeOff size={18} />
                  : <Eye size={18} />}
              </button>
            </div>

            {error && (
              <div role="alert" className="aegis-auth-error">
                {error}
              </div>
            )}

            <button
              type="submit"
              className="aegis-auth-submit"
              disabled={busy}
            >
              <LockKeyhole size={17} />
              {busy ? "Authenticating..." : "Owner Login"}
            </button>
          </form>
        )}


        {!publicMode && state === "locked" && (
          <div className="aegis-auth-guest">
            <div className="aegis-auth-divider">
              <span>OR</span>
            </div>

            <button
              type="button"
              className="aegis-auth-guest-button"
              disabled={busy}
              onClick={() => void startPublicSession()}
            >
              <UserRound size={18} />
              {busy ? "Please wait..." : "Explore as Guest"}
            </button>

            <p className="aegis-auth-guest-note">
              Temporary isolated workspace · AI disabled
            </p>
          </div>
        )}

        {publicMode && (
          <div className="aegis-auth-footer">
            Temporary session · AI disabled
          </div>
        )}
          </section>
        </div>
        <div className="aegis-login-base" aria-hidden="true"/>
      </div>}
      </dialog>
    </AegisIntelligence>
  );
}
