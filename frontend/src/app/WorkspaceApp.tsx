"use client";

import {
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import { PanelLeft, MessageSquare, BriefcaseBusiness, Settings2 } from "lucide-react";

import { useVisualMotion } from "@/lib/appearance-motion";
import { useBrowserAppearance, setBrowserAppearance, readBrowserAppearance as browserAppearanceAtLoad } from "@/lib/browser-appearance";
import AuthGate from "@/components/auth/AuthGate";
import Sidebar from "@/components/layout/Sidebar";
import Header from "@/components/layout/Header";
import {
  Button,
  Notification,
  WorkspaceSkeleton,
} from "@/components/ui/WorkspaceUI";
import Conversation from "@/components/dashboard/Conversation";
import SystemStatus from "@/components/dashboard/SystemStatus";
import Approvals from "@/components/dashboard/Approvals";
import SettingsWorkspace from "@/components/settings/SettingsWorkspace";
import Notes from "@/components/Notes";
import FunctionalWorkspace from "@/components/workspaces/FunctionalWorkspace";
import CareerWorkspace from "@/components/workspaces/CareerWorkspace";
import WorkspaceSummary from "@/components/workspaces/WorkspaceSummary";

import {
  readWorkspaceLocation,
  writeWorkspaceLocation,
  type SettingsSection,
} from "@/lib/workspace-location";

import {
  navigation,
  type Workspace,
} from "@/lib/navigation";

import {
  getSettings,
  resetSettings,
  updateSettings,
  type GeneralPreferences,
  type SecurityPreferences,
  type SettingsSnapshot,
} from "@/lib/settings";

function subscribeColorScheme(callback: () => void) {
  const media = window.matchMedia(
    "(prefers-color-scheme: dark)"
  );

  media.addEventListener("change", callback);

  return () => {
    media.removeEventListener("change", callback);
  };
}

function getColorScheme() {
  return window.matchMedia(
    "(prefers-color-scheme: dark)"
  ).matches;
}

function serverColorScheme() {
  return true;
}

export default function WorkspaceApp({
  publicMode,
}: {
  publicMode: boolean;
}) {
  return (
    <AuthGate publicMode={publicMode}>
      {guest => <Dashboard publicMode={publicMode || guest} />}
    </AuthGate>
  );
}

function Dashboard({ publicMode }: { publicMode: boolean }) {
  const motion = useVisualMotion();
  const [active, setActive] =
    useState<Workspace>("overview");

  const [settingsSection, setSettingsSection] =
    useState<SettingsSection>("general");

  const [snapshot, setSnapshot] =
    useState<SettingsSnapshot | null>(null);

  const [collapsed, setCollapsed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);

  const operation = useRef(false);
  const navigationRevision = useRef(0);
  const workspaceContent = useRef<HTMLDivElement>(null);

  function clearNavigationNotice() {
    navigationRevision.current += 1;
    setMessage("");
    setFailed(false);
  }

  const systemDark = useSyncExternalStore(
    subscribeColorScheme,
    getColorScheme,
    serverColorScheme
  );

  const browserAppearance = useBrowserAppearance();
  const theme = browserAppearance ?? snapshot?.settings.theme ?? "system";

  const dark = theme === "system"
    ? systemDark
    : theme === "dark";

  const current = navigation.find(
    item => item.id === active
  )!;

  useEffect(() => {
    let mounted = true;

    getSettings()
      .then(result => {
        if (!mounted) return;

        setSnapshot(result);
        if (!browserAppearanceAtLoad()) setBrowserAppearance(result.settings.theme);

        const location = readWorkspaceLocation(
          result.settings.startup_workspace
        );

        setActive(location.workspace);
        setSettingsSection(location.section);

        writeWorkspaceLocation(
          location.workspace,
          location.section,
          true
        );
      })
      .catch(() => {
        if (!mounted) return;

        const location = readWorkspaceLocation();

        setActive(location.workspace);
        setSettingsSection(location.section);

        setFailed(true);
        setMessage(
          "Saved preferences are unavailable. Reload settings to retry."
        );
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });

    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    function restoreLocation() {
      workspaceContent.current?.scrollTo({ top: 0, behavior: "instant" });
      navigationRevision.current += 1;
      setMessage("");
      setFailed(false);

      const location = readWorkspaceLocation(
        snapshot?.settings.startup_workspace ?? "overview"
      );

      setActive(location.workspace);
      setSettingsSection(location.section);
    }

    window.addEventListener(
      "popstate",
      restoreLocation
    );

    return () => {
      window.removeEventListener(
        "popstate",
        restoreLocation
      );
    };
  }, [snapshot?.settings.startup_workspace]);

  useEffect(() => {
    const element = workspaceContent.current;
    if (!element || loading || !motion || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const animation = element.animate([{opacity: .68}, {opacity: 1}], {duration: 260, easing: "ease-out"});
    return () => animation.cancel();
  }, [active, settingsSection, loading, motion]);

  function navigate(workspace: Workspace) {
    workspaceContent.current?.scrollTo({ top: 0, behavior: "instant" });
    clearNavigationNotice();

    const section =
      workspace === "settings" && active === "settings"
        ? settingsSection
        : "general";

    setActive(workspace);
    setSettingsSection(section);

    writeWorkspaceLocation(
      workspace,
      section
    );
  }

  function navigateSettings(section: SettingsSection) {
    workspaceContent.current?.scrollTo({ top: 0, behavior: "instant" });
    clearNavigationNotice();
    setActive("settings");
    setSettingsSection(section);

    writeWorkspaceLocation(
      "settings",
      section
    );
  }

  async function perform(
    action: () => Promise<SettingsSnapshot>,
    success: string
  ): Promise<boolean> {
    if (operation.current) return false;

    operation.current = true;
    const startedAt = navigationRevision.current;

    setBusy(true);
    setMessage("");

    try {
      const result = await action();

      setSnapshot(result);

      if (startedAt === navigationRevision.current) {
        setFailed(false);
        setMessage(success);
      }

      return true;
    } catch (error) {
      if (startedAt === navigationRevision.current) {
        setFailed(true);

        setMessage(
          error instanceof Error
            ? error.message
            : "Settings operation failed."
        );
      }

      return false;
    } finally {
      operation.current = false;
      setBusy(false);
    }
  }

  async function save(
    changes: Partial<GeneralPreferences & SecurityPreferences>
  ) {
    if (!snapshot) return false;

    const ok = await perform(
      () => updateSettings(changes, snapshot.revision),
      "Preferences saved."
    );
    if (ok && changes.theme) setBrowserAppearance(changes.theme);
    return ok;
  }

  async function reset() {
    if (!snapshot) return false;

    return perform(
      async () => { const result = await resetSettings(snapshot.revision); setBrowserAppearance(result.settings.theme); return result; },
      "General preferences restored."
    );
  }

  async function reload() {
    return perform(
      getSettings,
      "Settings reloaded."
    );
  }


  if (active === "jobs") {
    return (
      <div
        className="career-standalone"
        data-theme={dark ? "dark" : "light"}
        data-visual-motion={motion ? "on" : "off"}
        data-workspace="jobs"
      >
        <CareerWorkspace
                  standalone
                  dark={dark}
                  themeDisabled={loading || busy || !snapshot}
                  onToggleTheme={() => {
                    void save({ theme: dark ? "light" : "dark" });
                  }}
                  onBack={() => navigate("overview")}
                  publicMode={publicMode}
                  onAssistant={() => navigate("chat")}
                />
      </div>
    );
  }

  return (
    <div
      className="app-shell ac-shell"
      data-theme={dark ? "dark" : "light"}
        data-visual-motion={motion ? "on" : "off"}
      data-sidebar={collapsed ? "collapsed" : "expanded"}
      data-workspace={active}
    >
      {active !== "chat" && <Sidebar active={active} onNavigate={navigate}/>}

      <main className="main-content">
        <div className="ac-topbar-wrap">
          {active === "chat" ? (
            <button type="button" className="secondary-button" onClick={() => navigate("overview")}>← Back to Aegis</button>
          ) : (
          <button
            className="icon-button ac-sidebar-toggle"
            aria-label={
              collapsed ? "Expand sidebar" : "Collapse sidebar"
            }
            aria-expanded={!collapsed}
            onClick={() => setCollapsed(!collapsed)}
          >
            <PanelLeft size={19}/>
          </button>
          )}

          <Header
            title={current.label}
            dark={dark}
            guest={publicMode}
            onNavigate={navigate}
            commandDisabled={loading}
            themeDisabled={loading || busy || !snapshot}
            onToggleTheme={() => {
              void save({ theme: dark ? "light" : "dark" });
            }}
          />
        </div>

        <div className="workspace-content ac-workspace" ref={workspaceContent}>
          {message && (
            <Notification
              message={message}
              failed={failed}
              onDismiss={() => setMessage("")}
            />
          )}

          {loading ? (
            <WorkspaceSkeleton />
          ) : (
            <>
              <div
                className="ac-chat-workspace"
                hidden={active !== "chat"}
              >
                <Conversation
                  guest={publicMode}
                  retain={!publicMode &&
                    snapshot?.settings.retain_conversations === true}
                />
              </div>


              {active === "overview" && (
                <>
                  <div className="page-heading">
                    <div className="eyebrow">
                      SYSTEM OVERVIEW
                    </div>
                    <h1>Make more<br/><span className="aegis-editorial-gradient">of every day.</span></h1>
                    <p>
                      View service status, security controls
                      and available features.
                    </p>
                  </div>

                  <div className="aegis-launch-grid">
                    <section className="panel ac-overview-card">
                      <MessageSquare size={24}/>
                      <h2>Start a conversation</h2>
                      <p>{publicMode
                        ? "AI is disabled in this session."
                        : "Ask questions, explore ideas and work through code."}</p>
                      <Button variant="primary" onClick={() => navigate("chat")}>
                        {publicMode ? "Open Chat" : "Ask Aegis →"}
                      </Button>
                    </section>
                    <section className="panel ac-overview-card">
                      <BriefcaseBusiness size={24}/>
                      <h2>Advance your career</h2>
                      <p>Discover roles, manage applications and prepare documents.</p>
                      <Button variant="primary" onClick={() => navigate("jobs")}>
                        Open Career →
                      </Button>
                    </section>
                    <section className="panel ac-overview-card">
                      <Settings2 size={24}/>
                      <h2>Control your workspace</h2>
                      <p>Manage preferences, providers and security controls.</p>
                      <Button variant="secondary" onClick={() => navigate("settings")}>
                        Open Settings →
                      </Button>
                    </section>
                  </div>

                  <div className="dashboard-grid aegis-overview-grid">
                    <div className="right-column">
                      <WorkspaceSummary onNavigate={navigate}/>
                      <Approvals onOpen={() => navigate("approvals")}/>
                    </div>
                    <div className="right-column">
                      <SystemStatus/>
                      <section className="panel">
                        <div className="panel-heading"><h2>Agent execution</h2></div>
                        <p className="muted">
                          Local career operations are available.
                          Automatic scheduling is not enabled.
                          External accounts are not connected.
                        </p>
                        <button type="button" className="secondary-button"
                          onClick={() => navigateSettings("agents")}>
                          Open agent diagnostics
                        </button>
                      </section>
                    </div>
                  </div>
                </>
              )}

              {active === "settings" && (
                snapshot ? (
                  <SettingsWorkspace
                    publicMode={publicMode}
                    section={settingsSection}
                    onSectionChange={navigateSettings}
                    snapshot={{...snapshot, settings:{...snapshot.settings, theme}}}
                    busy={busy}
                    onSave={save}
                    onReset={reset}
                    onReload={reload}
                  />
                ) : (
                  <section className="panel as-panel">
                    <h2>Settings unavailable</h2>
                    <p>
                      Saved preferences could not be loaded.
                    </p>
                    <button
                      className="secondary-button"
                      disabled={busy}
                      onClick={() => void reload()}
                    >
                      Reload settings
                    </button>
                  </section>
                )
              )}




              {active === "notes" && (publicMode ? <p>Owner access required</p> : <Notes />)}
              {active !== "notes" && active !== "chat" &&
               active !== "overview" &&
               active !== "settings" &&
               (
                <FunctionalWorkspace
                  key={active}
                  workspace={active}
                  publicMode={publicMode}
                  onAssistant={() => navigate("chat")}
                />
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}
