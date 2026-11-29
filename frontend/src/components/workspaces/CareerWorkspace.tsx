"use client";

import {
  useEffect,
  useLayoutEffect,
  useContext,
  useRef,
  useState,
} from "react";

import {
  BriefcaseBusiness,
  UserRound,
  Files,
  FileUp,
  ShieldCheck,
  GraduationCap,
  SlidersHorizontal,
  Link2,
  Code,
} from "lucide-react";

import FunctionalWorkspace from "./FunctionalWorkspace";
import { SessionActionContext } from "../auth/SessionAction";
import { useVisualMotion } from "@/lib/appearance-motion";
import JobSourcesPanel from "./JobSourcesPanel";
import DiscoverPanel from "./DiscoverPanel";
import CareerRelationships from "./CareerRelationships";
import { Building2, Send } from "lucide-react";
import {
  Search, LayoutDashboard, ArrowRight, Sun, Moon,
} from "lucide-react";
import {
  getWorkspaceCounts,
  WORKSPACE_CONFIG,
} from "@/lib/workspaces";

import {
  getProfile,
  saveProfile,
  listResumes,
  getResume,
  uploadResume,
  mutateResume,
  downloadResume,
  loadResumePreview,
  type CareerProfile,
  type ProfileSnapshot,
  type Resume,
  type ResumeDetail,
} from "@/lib/career";

import "./CareerWorkspace.css";
import "./CareerDedicated.css";

type Section =
  "home" | "discover" | "applications" |
  "profile" | "documents" | "sources" | "companies" | "outreach";

type StringField = {
  [K in keyof CareerProfile]:
    CareerProfile[K] extends string ? K : never;
}[keyof CareerProfile];

const PROFILE_FIELDS: {
  key: StringField;
  label: string;
  max: number;
  multiline?: boolean;
}[] = [
  { key: "full_name", label: "Full name", max: 300 },
  { key: "headline", label: "Professional headline", max: 300 },
  { key: "email", label: "Email", max: 300 },
  { key: "phone", label: "Phone", max: 300 },
  { key: "location", label: "Current location", max: 300 },
  { key: "summary", label: "Professional summary", max: 8000, multiline: true },
  { key: "education", label: "Education", max: 12000, multiline: true },
  { key: "experience", label: "Work experience", max: 20000, multiline: true },
  { key: "projects", label: "Projects and accomplishments", max: 12000, multiline: true },
  { key: "work_authorization", label: "Work authorization", max: 1000 },
  { key: "linkedin_url", label: "LinkedIn profile URL", max: 2000 },
  { key: "portfolio_url", label: "Portfolio URL", max: 2000 },
  { key: "github_url", label: "GitHub profile URL", max: 2000 },
];

function errorMessage(error: unknown) {
  return error instanceof Error
    ? error.message
    : "Career operation failed.";
}

function Feedback({
  error, notice,
}: {
  error: string;
  notice: string;
}) {
  return (
    <>
      {error && (
        <p className="notice error-notice" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="notice" role="status">{notice}</p>
      )}
    </>
  );
}

function ProfilePanel() {
  const [snapshot, setSnapshot] =
    useState<ProfileSnapshot | null>(null);

  const [lists, setLists] = useState({
    skills: "",
    target_roles: "",
    target_locations: "",
  });

  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const mounted = useRef(false);
  const operation = useRef(false);

  function apply(result: ProfileSnapshot) {
    setSnapshot(result);

    setLists({
      skills: result.profile.skills.join(", "),
      target_roles: result.profile.target_roles.join(", "),
      target_locations: result.profile.target_locations.join(", "),
    });
  }

  useEffect(() => {
    let active = true;
    mounted.current = true;

    getProfile()
      .then(result => {
        if (active) apply(result);
      })
      .catch(error => {
        if (active) setError(errorMessage(error));
      })
      .finally(() => {
        if (active) setBusy(false);
      });

    return () => {
      active = false;
      mounted.current = false;
    };
  }, []);

  function change<K extends keyof CareerProfile>(
    key: K,
    value: CareerProfile[K],
  ) {
    setSnapshot(current => current ? {
      ...current,
      profile: {
        ...current.profile,
        [key]: value,
      },
    } : current);
  }

  async function perform(
    action: () => Promise<ProfileSnapshot>,
    success: string,
  ) {
    if (operation.current || busy) return;

    operation.current = true;
    setBusy(true);
    setError("");
    setNotice("");

    try {
      const result = await action();

      if (!mounted.current) return;

      apply(result);
      setNotice(success);

    } catch (failure) {
      if (mounted.current) {
        setError(errorMessage(failure));
      }
    } finally {
      operation.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  async function submit() {
    if (!snapshot) return;

    const split = (value: string) =>
      value.split(/[,\n]/)
        .map(item => item.trim())
        .filter(Boolean);

    await perform(
      () => saveProfile({
        ...snapshot,
        profile: {
          ...snapshot.profile,
          skills: split(lists.skills),
          target_roles: split(lists.target_roles),
          target_locations: split(lists.target_locations),
        },
      }),
      "Career profile saved locally.",
    );
  }

  const fieldsCompleted = snapshot
    ? PROFILE_FIELDS.filter(
        field => snapshot.profile[field.key].trim().length > 0,
      ).length + Object.values(lists).filter(
        value => value.trim().length > 0,
      ).length
    : 0;

  const fieldTotal = PROFILE_FIELDS.length + 3;

  const completion = Math.round(
    fieldsCompleted / fieldTotal * 100,
  );

  return (
    <section className="panel fw-form career-panel career-profile-v2">
      <header className="career-profile-hero">
        <div className="career-profile-identity">
          <div className="career-profile-avatar">
            <UserRound size={32}/>
          </div>

          <div>
            <span className="career-kicker">
              PROFESSIONAL IDENTITY
            </span>
            <h2>
              {snapshot?.profile.full_name.trim() || "My Profile"}
            </h2>
            <p>
              {snapshot?.profile.headline.trim() ||
                "Build your professional identity"}
            </p>
            {snapshot?.profile.location.trim() && (
              <small>{snapshot.profile.location}</small>
            )}
          </div>
        </div>

        {snapshot && (
          <div className="career-profile-progress">
            <div>
              <span>Profile field completion</span>
              <strong>{completion}%</strong>
            </div>
            <progress
              max={100}
              value={completion}
              aria-label="Profile field completion"
            />
            <small>
              {fieldsCompleted} of {fieldTotal} tracked text and
              list fields filled. Includes optional fields and
              unsaved edits.
            </small>
          </div>
        )}
      </header>

      <div className="career-profile-summary">
        <div>
          <ShieldCheck size={17}/>
          Private profile
        </div>
        <span>
          Used for local career matching. Not sent to cloud AI
          by this profile form.
        </span>
      </div>

      <Feedback error={error} notice={notice}/>

      <button
        className="secondary-button"
        disabled={busy}
        onClick={() => {
          if (
            snapshot &&
            !window.confirm("Reload saved profile and discard unsaved edits?")
          ) return;

          void perform(getProfile, "Saved profile reloaded.");
        }}
      >
        Refresh profile
      </button>

      {!snapshot ? (
        <p role="status">
          {busy ? "Loading profile..." : "Profile unavailable."}
        </p>
      ) : (
        <form
          onSubmit={event => {
            event.preventDefault();
            void submit();
          }}
        >
          <fieldset disabled={busy} className="career-fields">
            <section className="career-group career-wide">
              <h3 className="career-group-heading">
                <UserRound size={18}/>
                Personal information
                <span className="career-group-number">
                  01
                </span>
              </h3>
              <p className="career-group-description">
                Your identity, contact details and location.
              </p>
              <div className="career-fields">
            {PROFILE_FIELDS.filter(field => ["full_name", "headline", "email", "phone", "location"].includes(field.key)).map(field => (
              <label
                key={field.key}
                className={field.multiline ? "career-wide" : ""}
              >
                {field.label}
                {field.multiline ? (
                  <textarea
                    rows={3}
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                ) : (
                  <input
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                )}
              </label>
            ))}

              </div>
            </section>

            <section className="career-group career-wide career-experience-group">
              <h3 className="career-group-heading">
                <GraduationCap size={18}/>
                Professional experience
                <span className="career-group-number">
                  02
                </span>
              </h3>
              <p className="career-group-description">
                Your background, education and accomplishments.
              </p>
              <div className="career-fields">
            {PROFILE_FIELDS.filter(field => ["summary", "education", "experience", "projects"].includes(field.key)).map(field => (
              <label
                key={field.key}
                className={field.multiline ? "career-wide" : ""}
              >
                {field.label}
                {field.multiline ? (
                  <textarea
                    rows={3}
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                ) : (
                  <input
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                )}
              </label>
            ))}

              </div>
            </section>

            <section className="career-group career-wide">
              <h3 className="career-group-heading">
                <Code size={18}/>
                Skills
                <span className="career-group-number">
                  03
                </span>
              </h3>
              <p className="career-group-description">
                Technical and professional capabilities.
              </p>
              <div className="career-fields">
            {([
              ["skills", "Skills"],
              ["target_roles", "Target roles"],
              ["target_locations", "Target locations"],
            ] as const).filter(([key]) => ["skills"].includes(key)).map(([key, label]) => (
              <label key={key} className="career-wide">
                {label} — comma separated
                <textarea
                  rows={2}
                  maxLength={key === "skills" ? 30000 : 9000}
                  value={lists[key]}
                  onChange={event => setLists(previous => ({
                    ...previous,
                    [key]: event.target.value,
                  }))}
                />
              </label>
            ))}

              </div>
            </section>

            <section className="career-group career-wide career-preferences-group">
              <h3 className="career-group-heading">
                <SlidersHorizontal size={18}/>
                Job preferences
                <span className="career-group-number">
                  04
                </span>
              </h3>
              <p className="career-group-description">
                Define the opportunities that suit your goals.
              </p>
              <div className="career-fields">
            {([
              ["skills", "Skills"],
              ["target_roles", "Target roles"],
              ["target_locations", "Target locations"],
            ] as const).filter(([key]) => ["target_roles", "target_locations"].includes(key)).map(([key, label]) => (
              <label key={key} className="career-wide">
                {label} — comma separated
                <textarea
                  rows={2}
                  maxLength={key === "skills" ? 30000 : 9000}
                  value={lists[key]}
                  onChange={event => setLists(previous => ({
                    ...previous,
                    [key]: event.target.value,
                  }))}
                />
              </label>
            ))}

            {PROFILE_FIELDS.filter(field => ["work_authorization"].includes(field.key)).map(field => (
              <label
                key={field.key}
                className={field.multiline ? "career-wide" : ""}
              >
                {field.label}
                {field.multiline ? (
                  <textarea
                    rows={3}
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                ) : (
                  <input
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                )}
              </label>
            ))}

            <label>
              Preferred work arrangement
              <select
                value={snapshot.profile.work_mode}
                onChange={event => change(
                  "work_mode",
                  event.target.value as CareerProfile["work_mode"],
                )}
              >
                <option value="any">Any</option>
                <option value="remote">Remote</option>
                <option value="hybrid">Hybrid</option>
                <option value="onsite">On-site</option>
              </select>
            </label>

            <label>
              Employment type
              <select
                value={snapshot.profile.employment_type}
                onChange={event => change(
                  "employment_type",
                  event.target.value as CareerProfile["employment_type"],
                )}
              >
                <option value="any">Any</option>
                <option value="full_time">Full-time</option>
                <option value="part_time">Part-time</option>
                <option value="contract">Contract</option>
                <option value="internship">Internship</option>
              </select>
            </label>

            <label>
              Sponsorship required
              <select
                value={snapshot.profile.sponsorship_required}
                onChange={event => change(
                  "sponsorship_required",
                  event.target.value as CareerProfile["sponsorship_required"],
                )}
              >
                <option value="unknown">Not specified</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </label>

            <label>
              Salary currency
              <input
                maxLength={3}
                value={snapshot.profile.salary_currency}
                onChange={event => change(
                  "salary_currency",
                  event.target.value.toUpperCase(),
                )}
              />
            </label>

            {([
              ["salary_min", "Minimum annual salary"],
              ["salary_max", "Maximum annual salary"],
            ] as const).map(([key, label]) => (
              <label key={key}>
                {label}
                <input
                  type="number"
                  min={0}
                  max={10000000}
                  step={1}
                  value={snapshot.profile[key] ?? ""}
                  onChange={event => change(
                    key,
                    event.target.value === ""
                      ? null
                      : Number(event.target.value),
                  )}
                />
              </label>
            ))}

              </div>
            </section>

            <section className="career-group career-wide">
              <h3 className="career-group-heading">
                <Link2 size={18}/>
                Professional links
                <span className="career-group-number">
                  05
                </span>
              </h3>
              <p className="career-group-description">
                Connect your portfolio and professional presence.
              </p>
              <div className="career-fields">
            {PROFILE_FIELDS.filter(field => ["linkedin_url", "portfolio_url", "github_url"].includes(field.key)).map(field => (
              <label
                key={field.key}
                className={field.multiline ? "career-wide" : ""}
              >
                {field.label}
                {field.multiline ? (
                  <textarea
                    rows={3}
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                ) : (
                  <input
                    maxLength={field.max}
                    value={snapshot.profile[field.key]}
                    onChange={event =>
                      change(field.key, event.target.value)
                    }
                  />
                )}
              </label>
            ))}

              </div>
            </section>

            <div className="career-wide fw-actions career-profile-actions">
              <span className="muted">Changes stay local when saved.</span>
              <button
                type="submit"
                className="secondary-button fw-primary"
              >
                {busy ? "Saving..." : "Save profile"}
              </button>
            </div>
          </fieldset>
        </form>
      )}
    </section>
  );
}

function OriginalResumePreview({
  record,
  onClose,
}: {
  record: Resume;
  onClose: () => void;
}) {
  const [preview, setPreview] = useState<{ url: string } | { text: string } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    let url: string | undefined;
    loadResumePreview(record).then(result => {
      if (!active) return;
      if (typeof result === "string") {
        setPreview({ text: result });
      } else {
        url = URL.createObjectURL(result);
        setPreview({ url });
      }
    }).catch(failure => {
      if (active) setError(errorMessage(failure));
    });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [record]);

  return (
    <section className="career-original-preview" aria-label="Original resume preview">
      <div className="fw-actions">
        <strong>{record.title} — original file</strong>
        <button type="button" className="secondary-button" onClick={onClose}>
          Close preview
        </button>
      </div>
      {error ? <p role="alert">{error} Use Download to open the original file.</p>
        : !preview ? <p role="status">Preparing original document…</p>
        : "url" in preview ? (
          <>
            <p className="muted">Open the PDF in your browser&apos;s native viewer to see its original formatting. If unavailable, download the file instead.</p>
            <a className="secondary-button fw-primary" href={preview.url}
              target="_blank" rel="noopener noreferrer">Open PDF preview in new tab</a>
          </>
        ) : <pre className="career-original-text">{preview.text}</pre>}
    </section>
  );
}

function DocumentsPanel({ visible }: { visible: boolean }) {
  const [records, setRecords] = useState<Resume[]>([]);
  const [selected, setSelected] =
    useState<ResumeDetail | null>(null);

  const [previewRecord, setPreviewRecord] = useState<Resume | null>(null);
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");

  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const input = useRef<HTMLInputElement>(null);
  const mounted = useRef(false);
  const operation = useRef(false);

  useEffect(() => {
    let active = true;
    mounted.current = true;

    listResumes()
      .then(result => {
        if (active) setRecords(result);
      })
      .catch(error => {
        if (active) setError(errorMessage(error));
      })
      .finally(() => {
        if (active) setBusy(false);
      });

    return () => {
      active = false;
      mounted.current = false;
    };
  }, []);

  async function perform(
    action: () => Promise<void>,
  ) {
    if (busy || operation.current) return;

    operation.current = true;
    setPreviewRecord(null);
    setBusy(true);
    setError("");
    setNotice("");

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

  function show(result: ResumeDetail) {
    if (!mounted.current) return;
    setSelected(result);
    setText(result.extracted_text);
  }

  async function reload() {
    const result = await listResumes();
    if (mounted.current) setRecords(result);
  }

  async function reconcile() {
    try {
      await reload();
    } catch {
      if (mounted.current) {
        setError("Change saved. Refresh documents to reload the list.");
      }
    }
  }

  function discardAllowed() {
    return !selected ||
      selected.extracted_text === text ||
      window.confirm("Discard unsaved extracted-text edits?");
  }

  return (
    <section className="panel fw-form career-panel career-resume-library">
      <div className="career-panel-heading">
        <span className="career-kicker">YOUR DOCUMENTS</span>
        <h2>Resume library</h2>
        <p className="muted">
          Maintain your master resume and original versions.
          Job-specific documents are managed within applications.
        </p>
      </div>

      <div className="career-metrics">
        <div className="career-metric">
          <span>Resume versions</span>
          <strong>{records.length} / 20</strong>
        </div>
        <div className="career-metric">
          <span>Active master resume</span>
          <strong>
            {records.find(record => record.is_active)?.title
              ?? "Not selected"}
          </strong>
        </div>
      </div>

      <p className="notice">
        Text extraction runs locally. Review the result before
        using it. Image-only PDFs may require manual text entry.
      </p>

      <Feedback error={error} notice={notice}/>

      {!busy && records.length === 0 && (
        <div className="career-empty">
          <Files size={30}/>
          <h3>No resume versions yet</h3>
          <p className="muted">
            Upload your first resume to build your private document library.
          </p>
        </div>
      )}

      <div className="career-documents">
        {[...records].sort((a, b) => b.is_active - a.is_active).map(record => (
          <article
            className="career-document"
            key={record.id}
            data-active={!!record.is_active}
            data-selected={selected?.id === record.id}
          >
            <strong>{record.title}</strong>
            <p className="muted">
              {Math.max(1, Math.round(record.size_bytes / 1024))} KB
              {" · "}
              {record.is_active ? "Master resume" : "Saved version"}
            </p>

            <div className="fw-actions">
              {(record.media_type === "application/pdf" || record.media_type === "text/plain") && (
                <button type="button" className="secondary-button fw-primary" disabled={busy}
                  onClick={() => setPreviewRecord(record)}>
                  Preview original
                </button>
              )}
              {record.media_type !== "application/pdf" && record.media_type !== "text/plain" && (
                <small className="muted">DOCX: download for original formatting or review extracted text.</small>
              )}
              <button
                className="secondary-button"
                disabled={busy}
                onClick={() => {
                  if (!discardAllowed()) return;
                  void perform(async () =>
                    show(await getResume(record.id)),
                  );
                }}
              >
                Review text
              </button>

              <button
                className="secondary-button"
                disabled={busy || !!record.is_active}
                onClick={() => {
                  if (!discardAllowed()) return;

                  void perform(async () => {
                    await mutateResume(record, "activate");

                    if (!mounted.current) return;

                    setSelected(null);
                    setText("");
                    setNotice("Active resume updated.");
                    await reconcile();
                  });
                }}
              >
                Set active
              </button>

              <button
                className="secondary-button"
                disabled={busy}
                onClick={() => void perform(
                  () => downloadResume(
                    record, () => mounted.current,
                  ),
                )}
              >
                Download
              </button>

              <button
                className="secondary-button fw-delete"
                disabled={busy}
                onClick={() => {
                  if (!discardAllowed()) return;

                  if (!window.confirm(
                    "Delete this resume version? Existing backups may still contain it.",
                  )) return;

                  void perform(async () => {
                    await mutateResume(record, "delete");

                    if (!mounted.current) return;

                    setSelected(null);
                    setText("");
                    setNotice("Resume version deleted.");
                    await reconcile();
                  });
                }}
              >
                Delete
              </button>
            </div>
            {visible && previewRecord?.id === record.id && (
              <OriginalResumePreview key={record.id} record={record}
                onClose={() => setPreviewRecord(null)}/>
            )}
          </article>
        ))}
      </div>
      {selected && (
        <form className="career-review" onSubmit={event => {
          event.preventDefault();

          void perform(async () => {
            const result = await mutateResume(
              selected, "edit", text,
            ) as ResumeDetail;

            if (!mounted.current) return;

            show(result);
            setNotice("Reviewed text saved. Original file unchanged.");
            await reconcile();
          });
        }}>
          <fieldset disabled={busy} className="career-fields">
            <label className="career-wide">
              Extracted text — {selected.title}
              <textarea
                rows={16}
                maxLength={100000}
                value={text}
                onChange={event => setText(event.target.value)}
              />
            </label>

            <div className="career-wide fw-actions">
              <button
                type="submit"
                className="secondary-button fw-primary"
                disabled={text === selected.extracted_text}
              >
                Save reviewed text
              </button>
            </div>
          </fieldset>
        </form>
      )}

      <h3>Upload a resume version</h3>
      <form className="career-upload" onSubmit={event => {
        event.preventDefault();

        if (!file || !title.trim() || !discardAllowed()) return;

        void perform(async () => {
          const result = await uploadResume(
            file, title.trim(),
          );

          if (!mounted.current) return;

          show(result);
          setFile(null);
          setTitle("");

          if (input.current) input.current.value = "";

          setNotice("Resume uploaded and parsed locally.");
          await reconcile();
        });
      }}>
        <fieldset disabled={busy} className="career-fields">
          <label>
            Resume version name
            <input
              required
              maxLength={160}
              value={title}
              onChange={event => setTitle(event.target.value)}
            />
          </label>

          <label className="career-file-picker career-wide">
            <FileUp size={30}/>
            <strong>Choose a resume document</strong>
            <span>PDF, DOCX or TXT · Maximum 10 MiB</span>
            <input
              ref={input}
              required
              type="file"
              accept=".pdf,.docx,.txt"
              onChange={event => {
                const chosen = event.target.files?.[0] ?? null;
                setFile(chosen);

                if (chosen) {
                  setTitle(
                    chosen.name.replace(/\.[^.]+$/, "").slice(0, 160),
                  );
                }
              }}
            />
          </label>

          <div className="career-wide fw-actions">
            <button
              type="submit"
              className="secondary-button fw-primary"
              disabled={!file || records.length >= 20}
            >
              {busy ? "Working..." : "Upload and extract text"}
            </button>
          </div>
        </fieldset>
      </form>

      <button
        className="secondary-button"
        disabled={busy}
        onClick={() => {
          if (!discardAllowed()) return;

          void perform(async () => {
            await reload();

            if (mounted.current) {
              setSelected(null);
              setText("");
              setNotice("Documents refreshed.");
            }
          });
        }}
      >
        Refresh documents
      </button>

    </section>
  );
}

function CareerHome({
  revision,
  onOpen,
}: {
  revision: number;
  onOpen: (section: Section) => void;
}) {
  const [counts, setCounts] =
    useState<Record<string, number> | null>(null);

  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    let active = true;

    getWorkspaceCounts()
      .then(result => {
        if (active) {
          setCounts(result.statuses.jobs);
          setUnavailable(false);
        }
      })
      .catch(() => {
        if (active) {
          setCounts(null);
          setUnavailable(true);
        }
      });

    return () => {
      active = false;
    };
  }, [revision]);

  return (
    <section className="career-home">
      <header className="career-home-heading">
        <span className="career-kicker">CAREER COMMAND CENTER</span>
        <h2>Your future.<br/><span className="aegis-editorial-gradient">In focus.</span></h2>
        <p>
          Discover opportunities, evaluate your compatibility
          and prepare for your next career move.
        </p>
        <div className="fw-actions">
          <button
            type="button"
            className="secondary-button fw-primary"
            onClick={() => onOpen("discover")}
          >
            Discover opportunities <ArrowRight size={15}/>
          </button>
        </div>
      </header>

      <section className="career-home-section">
        <div className="career-home-section-heading">
          <h3>Application activity</h3>
          <button
            type="button"
            className="secondary-button"
            onClick={() => onOpen("applications")}
          >
            View applications
          </button>
        </div>

        {unavailable && (
          <p role="alert">Application activity is unavailable.</p>
        )}

        <div className="career-home-metrics">
          {WORKSPACE_CONFIG.jobs.statuses.map(stage => (
            <div key={stage}>
              <span>{stage}</span>
              <strong>{counts ? counts[stage] ?? 0 : "—"}</strong>
            </div>
          ))}
        </div>
      </section>

      <section className="career-home-section">
        <h3>Your career toolkit</h3>
        <p className="muted">
          Keep your profile, documents and opportunity sources ready.
        </p>
        <div className="career-home-links">
          {([
            ["documents", "Master resume",
              "Manage your original resume in one place.", Files],
            ["profile", "Career profile",
              "Maintain qualifications and job preferences.", UserRound],
            ["sources", "Job sources",
              "Choose employers and supported job boards.", Search],
            ["applications", "Application documents",
              "Review saved job-specific resumes and letters.",
              BriefcaseBusiness],
          ] as const).map(([key, title, description, Icon]) => (
            <button
              type="button"
              key={title}
              onClick={() => onOpen(key)}
            >
              <Icon size={22}/>
              <div>
                <strong>{title}</strong>
                <p>{description}</p>
              </div>
              <ArrowRight size={16}/>
            </button>
          ))}
        </div>
      </section>
    </section>
  );
}

export default function CareerWorkspace({
  publicMode,
  onAssistant,
  standalone = false,
  dark = true,
  themeDisabled = false,
  onToggleTheme,
  onBack,
}: {
  publicMode: boolean;
  onAssistant: () => void;
  standalone?: boolean;
  dark?: boolean;
  themeDisabled?: boolean;
  onToggleTheme?: () => void;
  onBack?: () => void;
}) {
  const sessionAction = useContext(SessionActionContext);
  const contentRef = useRef<HTMLElement>(null);
  const visualMotion = useVisualMotion();

  const [section, setSection] =
    useState<Section>("home");

  const [applicationVersion, setApplicationVersion] = useState(0);
  const [outreachCompany, setOutreachCompany] = useState("");

  const [outreachContact, setOutreachContact] =
    useState({
      name: "",
      email: "",
      role: "",
    });
  const [discoveryVersion, setDiscoveryVersion] = useState(0);
  const [visited, setVisited] = useState<Section[]>(["home"]);

  function openSection(key: Section) {
    setVisited(previous =>
      previous.includes(key) ? previous : [...previous, key],
    );
    setSection(key);

    contentRef.current?.scrollTo({
      top: 0,
      behavior: "instant",
    });
  }

  useLayoutEffect(() => {
    contentRef.current?.scrollTo({ top: 0, behavior: "instant" });
  }, [section]);

  useEffect(() => {
    const element = contentRef.current;
    if (!element || !visualMotion || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const animation = element.animate([{opacity: .68}, {opacity: 1}], {duration: 260, easing: "ease-out"});
    return () => animation.cancel();
  }, [section, visualMotion]);

  const sectionNames: Record<Section, string> = {
    home: "Overview",
    discover: "Discover",
    applications: "Applications",
    profile: "My Profile",
    documents: "Resume Library",
    sources: "Job Sources",
    companies: "Companies",
    outreach: "Outreach",
  };

  return (
    <div className={
      standalone
        ? "career-workspace career-dedicated"
        : "career-workspace"
    }>
      <header className="career-header">
        {standalone && onToggleTheme && (
          <button
            type="button"
            className="career-theme-toggle icon-button"
            aria-label={dark
              ? "Switch to light mode"
              : "Switch to dark mode"}
            title={dark
              ? "Switch to light mode"
              : "Switch to dark mode"}
            disabled={themeDisabled}
            onClick={onToggleTheme}
          >
            {dark ? <Sun size={18}/> : <Moon size={18}/>}
          </button>
        )}
        {standalone && (
          <button
            type="button"
            className="career-back"
            onClick={onBack}
          >
            ← Back to Aegis
          </button>
        )}
        <div className="career-header-title">
          <span className="eyebrow">
            {publicMode ? "PUBLIC WORKSPACE" : "PRIVATE WORKSPACE"}
          </span>
          <div className="career-heading">
            <BriefcaseBusiness size={28}/>
            <h1>Career</h1>
          </div>
          <p className="muted">
            Your opportunities, applications and career documents.
          </p>
        </div>
        <div className="career-header-actions">
          <span className="career-privacy">
            <ShieldCheck size={15}/>
            {publicMode ? "Temporary isolated session" : "Local and private"}
          </span>
          {standalone && sessionAction}
        </div>
      </header>
      <div className="career-layout">
      <nav className="career-tabs" aria-label="Career sections">
        <p className="career-nav-caption">WORKSPACE</p>
        {([
          ["home", "Overview", LayoutDashboard],
          ["discover", "Discover", Search],
          ["applications", "Applications", BriefcaseBusiness],
          ["companies", "Companies", Building2],
          ["outreach", "Outreach", Send],
          ["profile", "My Profile", UserRound],
          ["documents", "Resume Library", Files],
          ["sources", "Job Sources", Search],
        ] as const).map(([key, label, Icon]) => (
          <button
            key={key}
            type="button"
            className="secondary-button"
            aria-pressed={section === key}
            onClick={() => openSection(key)}
          >
            <Icon size={16}/>
            {label}
          </button>
        ))}
        <div className="career-nav-footer">
          <span>
            {publicMode ? "Guest workspace" : "Private career data"}
          </span>
          <small>
            {publicMode
              ? "Temporary Guest session"
              : "Stored in your local workspace"}
          </small>
        </div>
      </nav>

      <main className="career-content" ref={contentRef}>
        <div className="career-breadcrumb">
          Career / {sectionNames[section]}
        </div>

      {section === "home" && (
        <CareerHome
          revision={applicationVersion}
          onOpen={openSection}
        />
      )}

      {visited.includes("discover") && (
        <div hidden={section !== "discover"}>
          <DiscoverPanel
            publicMode={publicMode}
            key={discoveryVersion}
            onManageSources={() => openSection("sources")}
            onOpenApplications={() => openSection("applications")}
            onSaved={() => setApplicationVersion(value => value + 1)}
          />
        </div>
      )}

      {visited.includes("applications") && (
      <div
        className="career-applications"
        hidden={section !== "applications"}
      >
        <FunctionalWorkspace
          refreshVersion={applicationVersion}
          workspace="jobs"
          publicMode={publicMode}
          onAssistant={onAssistant}
        />
      </div>

      )}

      {visited.includes("profile") && (
        <div hidden={section !== "profile"}>
          <ProfilePanel/>
        </div>
      )}

      {(section === "companies" || section === "outreach") && (
        <CareerRelationships
          mode={section}
          publicMode={publicMode}
          company={outreachCompany}
          initialContact={outreachContact}
          onContactChange={setOutreachContact}
          onCompanyChange={setOutreachCompany}
          onOutreach={name => {
            setOutreachCompany(name);
            openSection("outreach");
          }}
        />
      )}

      {section === "sources" && (
        <JobSourcesPanel
          onChanged={() => setDiscoveryVersion(value => value + 1)}
        />
      )}

      {visited.includes("documents") && (
        <div hidden={section !== "documents"}>
          <DocumentsPanel visible={section === "documents"}/>
        </div>
      )}
      </main>
      </div>
    </div>
  );
}
