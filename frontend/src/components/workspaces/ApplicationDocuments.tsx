"use client";

import { useEffect, useRef, useState } from "react";

import {
  getDocumentContext,
  getApplicationDocument,
  saveApplicationDocument,
  type DocumentContext,
  type DocumentDetail,
  type DocumentKind,
} from "@/lib/application-documents";

import { getResume, getProfile } from "@/lib/career";

import {
  prepareApplicationContent,
  resumeEditingNotes,
  printApplicationDocument,
} from "@/lib/application-preparation";


import { downloadApplicationDocx } from "@/lib/application-docx";

import ApplicationPaper from "./ApplicationPaper";

import "./ApplicationDocuments.css";

const LABELS: Record<DocumentKind, string> = {
  tailored_resume: "Tailored resume",
  cover_letter: "Cover letter",
  application_package: "Application package",
};

export default function ApplicationDocuments({
  applicationId,
  revision,
  disabled,
  fixedKind,
}: {
  applicationId: string;
  revision: number;
  disabled: boolean;
  fixedKind?: DocumentKind;
}) {
  const mounted = useRef(false);
  const operating = useRef(false);
  const editorRef = useRef<HTMLTextAreaElement>(null);

  const [context, setContext] =
    useState<DocumentContext | null>(null);

  const [selected, setSelected] =
    useState<DocumentDetail | null>(null);

  const [kind, setKind] =
    useState<DocumentKind>(fixedKind ?? "tailored_resume");

  const [title, setTitle] =
    useState(LABELS[fixedKind ?? "tailored_resume"]);

  const [content, setContent] = useState("");
  const [editingNotes, setEditingNotes] = useState<string[]>([]);

  const [targetRole, setTargetRole] = useState("");
  const [targetCompany, setTargetCompany] = useState("");
  const [jobRequirements, setJobRequirements] = useState("");

  const [reviewed, setReviewed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    mounted.current = true;
    let active = true;
    void getDocumentContext(applicationId).then(result => {
      if (!active) return;
      setContext(result);
      setTargetRole(result.job.role);
      setTargetCompany(result.job.company);
      setJobRequirements(result.job.description);
    }).catch(failure => {
      if (active) setError(failure instanceof Error ? failure.message : "Could not load document sources.");
    });

    return () => {
      active = false;
      mounted.current = false;
    };
  }, [applicationId]);

  async function perform(action: () => Promise<void>) {
    if (disabled || operating.current) return;

    operating.current = true;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      await action();
    } catch (failure) {
      if (mounted.current) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Document operation failed.",
        );
      }
    } finally {
      operating.current = false;

      if (mounted.current) setBusy(false);
    }
  }

  async function load() {
    await perform(async () => {
      const result = await getDocumentContext(applicationId);

      if (!mounted.current) return;

      setContext(result);
      setTargetRole(result.job.role);
      setTargetCompany(result.job.company);
      setJobRequirements(previous => previous.trim() ? previous : result.job.description);
      setEditingNotes([]);
      setReviewed(false);
    });
  }

  async function preview(id: string) {
    await perform(async () => {
      const result = await getApplicationDocument(
        applicationId, id,
      );

      if (mounted.current) setSelected(result);
    });
  }

  async function prepare() {
    if (!context?.master_resume) return;

    if (
      !targetRole.trim() ||
      !targetCompany.trim()
    ) {
      setError("Enter the target role and company.");
      return;
    }

    if (!jobRequirements.trim()) {
      setError("Paste the job description or key requirements first.");
      return;
    }

    if (context.application_revision !== revision) {
      setError("Application changed. Refresh documents first.");
      return;
    }

    if (
      content.trim() &&
      !window.confirm("Replace your unsaved document draft?")
    ) return;

    await perform(async () => {
      const master = context.master_resume;

      if (!master) {
        throw new Error("No active master resume.");
      }

      const [resume, profile] = await Promise.all([
        getResume(master.id),
        getProfile(),
      ]);

      if (
        resume.revision !== master.revision ||
        resume.is_active !== 1 ||
        profile.revision !== context.profile_revision
      ) {
        throw new Error(
          "Resume or profile changed. Refresh documents first.",
        );
      }

      if (!mounted.current) return;

      const prepared = prepareApplicationContent({
        kind,
        resumeText: resume.extracted_text,
        profile: profile.profile,
        role: targetRole,
        company: targetCompany,
        requirements: jobRequirements,
      });

      setTitle(`${LABELS[kind]} - ${targetCompany} - ${targetRole}`.slice(0, 160));
      setContent(prepared);
      setEditingNotes(kind === "tailored_resume" ? resumeEditingNotes(resume.extracted_text, jobRequirements) : []);
      setSelected(null);
      setReviewed(false);
      setNotice("Editable draft generated locally. Review its claims before saving or downloading.");
      requestAnimationFrame(() => editorRef.current?.focus());
    });
  }

  async function save() {
    if (!context || !context.master_resume) return;

    if (kind === "cover_letter" && unsignedLetter(content)) {
      setError("Add your name after the closing before saving.");
      return;
    }

    if (!reviewed) {
      setError("Review and confirm the document before saving.");
      return;
    }

    if (context.application_revision !== revision) {
      setError("Application changed. Refresh documents first.");
      return;
    }

    await perform(async () => {
      const result = await saveApplicationDocument(
        context, kind, title, content,
      );

      if (!mounted.current) return;

      setSelected(result);
      setContent("");
      setReviewed(false);

      try {
        const refreshed = await getDocumentContext(
          applicationId,
        );

        if (mounted.current) setContext(refreshed);
      } catch {
        if (mounted.current) {
          setContext(previous => previous ? { ...previous, documents: [result, ...previous.documents] } : previous);
          setNotice("Document saved. Refresh sources if the version list is out of date.");
        }
        return;
      }

      setNotice(
        "Document version saved to this application.",
      );
    });
  }

  function unsignedLetter(text: string) {
    return /\[your (?:name|email)\]/i.test(text) || /^Sincerely,\s*$/i.test(text.trimEnd().split("\n").at(-1) ?? "");
  }

  function exportDocument(format: "pdf" | "docx", documentTitle: string, text: string) {
    setError("");
    try {
      if (format === "pdf") printApplicationDocument(documentTitle, text);
      else downloadApplicationDocx(documentTitle, text);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Unable to export this document.");
    }
  }

  function download() {
    if (!selected || disabled || busy) return;

    const blob = new Blob(
      [selected.content],
      { type: "text/plain;charset=utf-8" },
    );

    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");

    anchor.href = url;
    anchor.download =
      `${selected.kind}-v${selected.version}-${selected.id}.txt`;

    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();

    window.setTimeout(
      () => URL.revokeObjectURL(url), 1000,
    );
  }

  const locked = disabled || busy;
  return (
    <details open={fixedKind ? true : undefined} className="application-documents">
      <summary>{fixedKind ? LABELS[fixedKind] : "Application documents"}</summary>

      <div className="application-document-sources">
        <p className="muted">Drafts are generated locally from your master resume and the job posting. Gemini is available for public posting analysis only.</p>
        {context && <span className="application-local-badge">Local drafting</span>}
        {(context || error) ? <button type="button" className="secondary-button" disabled={locked} onClick={() => void load()}>
          {context ? "Refresh sources" : "Retry loading sources"}
        </button> : <span role="status" className="muted">Loading document sources…</span>}
      </div>

      {error && (
        <p className="notice error-notice" role="alert">
          {error}
        </p>
      )}

      {notice && (
        <p className="notice" role="status">{notice}</p>
      )}

      {context && (
        <>
          <p className="muted">
            Master resume: {
              context.master_resume
                ? context.master_resume.title
                : "No active resume"
            }
          </p>

          {!context.master_resume && (
            <p>
              Activate your master resume in My Profile
              before saving a new tailored document.
              Existing documents remain available.
            </p>
          )}

          {Object.entries(LABELS).filter(([type]) => !fixedKind || type === fixedKind).map(([type, label]) => {
            const versions = context.documents.filter(
              item => item.kind === type,
            ).sort((a, b) => b.version - a.version);

            return (
              <section className="application-document-group"
                key={type}>
                <h4>{label}</h4>

                {versions.length === 0 && (
                  <p className="muted">
                    No saved versions.
                  </p>
                )}

                {versions.map(item => (
                  <div
                    className="application-document-row"
                    key={item.id}
                  >
                    <div>
                      <strong>{item.title}</strong>
                      <p className="muted">
                        Version {item.version}
                        {" · "}
                        {new Date(
                          item.created_at * 1000,
                        ).toLocaleDateString()}
                      </p>
                    </div>

                    <button
                      type="button"
                      className="secondary-button"
                      disabled={locked}
                      onClick={() => void preview(item.id)}
                    >
                      Preview
                    </button>
                  </div>
                ))}
              </section>
            );
          })}

          {selected && (
            <section className="application-document-preview">
              <h4>
                {selected.title} · v{selected.version}
              </h4>

              <p className="muted">
                Source resume revision:
                {" "}{selected.source_resume_revision}
                {" · "}Profile revision:
                {" "}{selected.profile_revision}
              </p>

              <ApplicationPaper content={selected.content}/>

              <div className="fw-actions">
                <button
                  type="button"
                  className="secondary-button"
                  disabled={locked}
                  onClick={download}
                >
                  Download TXT
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  disabled={locked}
                  onClick={() => exportDocument("pdf", selected.title, selected.content)}
                >
                  Print / Save PDF
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  disabled={locked}
                  onClick={() => exportDocument("docx", selected.title, selected.content)}
                >
                  Download DOCX
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  disabled={locked || !context.master_resume}
                  onClick={() => {
                    if (content && !window.confirm(
                      "Replace your unsaved document draft?"
                    )) return;

                    setKind(selected.kind);
                    setTitle(selected.title);
                    setContent(selected.content);
                    setReviewed(false);
                  }}
                >
                  Create revised version
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setSelected(null)}
                >
                  Close preview
                </button>
              </div>
            </section>
          )}

          {context.master_resume && (
            <details open={fixedKind ? true : undefined} className="application-document-editor">
              <summary>{LABELS[kind]} editor</summary>

              <p className="muted">Generate an editable {LABELS[kind].toLowerCase()}, or write directly in the editor.</p>

              {!fixedKind && <label>
                Document type
                <select
                  value={kind}
                  disabled={locked}
                  onChange={event => {
                    const value = event.target.value as DocumentKind;
                    if (
                      content.trim() &&
                      !window.confirm(
                        "Discard your current document draft?"
                      )
                    ) return;

                    setKind(value);
                    setTitle(LABELS[value]);
                    setContent("");
                    setReviewed(false);
                  }}
                >
                  {Object.entries(LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>}

              <details className="application-posting-fields" open={!jobRequirements && !context.job.description ? true : undefined}>
                <summary>Job details · {targetRole || "Role"}{targetCompany ? " at " + targetCompany : ""}</summary>
              <label>
                Target role
                <input
                  value={targetRole}
                  maxLength={500}
                  disabled={locked}
                  onChange={event => {
                    setTargetRole(event.target.value);
                    setReviewed(false);
                  }}
                />
              </label>

              <label>
                Target company
                <input
                  value={targetCompany}
                  maxLength={500}
                  disabled={locked}
                  onChange={event => {
                    setTargetCompany(event.target.value);
                    setReviewed(false);
                  }}
                />
              </label>

              <label>
                Job description or requirements
                {context.job.description && (
                  <span className="muted"> · Loaded from the linked posting</span>
                )}
                <textarea
                  value={jobRequirements}
                  maxLength={30000}
                  rows={5}
                  disabled={locked}
                  placeholder="Paste relevant requirements from the job posting."
                  onChange={event => {
                    setJobRequirements(event.target.value);
                    setReviewed(false);
                  }}
                />
              </label>

              </details>
              {!jobRequirements.trim() && <p className="muted">Add the job description in Job details to enable generation.</p>}
              <button
                type="button"
                className="secondary-button fw-primary"
                disabled={
                  locked ||
                  !targetRole.trim() ||
                  !targetCompany.trim() ||
                  !jobRequirements.trim()
                }
                onClick={() => void prepare()}
              >
                {busy ? "Working…" : `${content ? "Regenerate" : "Generate"} ${LABELS[kind].toLowerCase()}`}
              </button>

              <label>
                Document title
                <input
                  value={title}
                  maxLength={160}
                  disabled={locked}
                  onChange={event => {
                    setTitle(event.target.value);
                    setReviewed(false);
                  }}
                />
              </label>

              <label>
                Editable draft
                <textarea
                  ref={editorRef}
                  value={content}
                  maxLength={100000}
                  rows={12}
                  disabled={locked}
                  onChange={event => {
                    setContent(event.target.value);
                    setReviewed(false);
                  }}
                />
              </label>

              {content.trim() && editingNotes.length > 0 && (
                <details>
                  <summary>Evidence and suggested edits</summary>
                  <p>The draft prioritizes supported bullets within their existing sections. Check the suggestions before adding any new detail.</p>
                  <ul>{editingNotes.map(note => <li key={note}>{note}</li>)}</ul>
                </details>
              )}
              {content.trim() && (
                <details className="application-document-preview">
                  <summary>Preview draft</summary>
                  <ApplicationPaper content={content}/>
                </details>
              )}

              <label
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <input
                  type="checkbox"
                  style={{ width: "auto" }}
                  checked={reviewed}
                  disabled={locked}
                  onChange={event =>
                    setReviewed(event.target.checked)
                  }
                />
                I reviewed this document and confirmed
                that its claims are accurate.
              </label>

              <div className="fw-actions">
              <button
                type="button"
                className="secondary-button"
                disabled={
                  locked ||
                  !reviewed ||
                  !title.trim() ||
                  !content.trim() ||
                  context.application_revision !== revision
                }
                onClick={() => void save()}
              >
                Save new document version
              </button>
                {(["docx", "pdf"] as const).map(format => (
                  <button type="button" key={format} className="secondary-button"
                    disabled={locked || !reviewed || !title.trim() || !content.trim() ||
                      (kind === "cover_letter" && unsignedLetter(content))}
                    onClick={() => exportDocument(format, title, content)}>
                    {format === "docx" ? "Download draft DOCX" : "Print / Save draft PDF"}
                  </button>
                ))}
              </div>
            </details>
          )}
        </>
      )}
    </details>
  );
}
