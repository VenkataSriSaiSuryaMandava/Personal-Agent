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
  printApplicationDocument,
} from "@/lib/application-preparation";

import { downloadApplicationDocx } from "@/lib/application-docx";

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
}: {
  applicationId: string;
  revision: number;
  disabled: boolean;
}) {
  const mounted = useRef(false);
  const operating = useRef(false);

  const [context, setContext] =
    useState<DocumentContext | null>(null);

  const [selected, setSelected] =
    useState<DocumentDetail | null>(null);

  const [kind, setKind] =
    useState<DocumentKind>("tailored_resume");

  const [title, setTitle] =
    useState("Tailored resume");

  const [content, setContent] = useState("");

  const [targetRole, setTargetRole] = useState("");
  const [targetCompany, setTargetCompany] = useState("");
  const [jobRequirements, setJobRequirements] = useState("");

  const [reviewed, setReviewed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    mounted.current = true;

    return () => {
      mounted.current = false;
    };
  }, []);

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

      if (mounted.current) setContext(result);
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

      setTitle(LABELS[kind]);
      setContent(prepared);
      setReviewed(false);

      setNotice(
        "Local draft prepared. Review all content before saving.",
      );
    });
  }

  async function save() {
    if (!context || !context.master_resume) return;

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

      setContext(previous => previous
        ? {
            ...previous,
            documents: [
              result,
              ...previous.documents.filter(
                item => item.id !== result.id,
              ),
            ],
          }
        : previous,
      );

      setNotice(
        "Document version saved to this application.",
      );
    });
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
    <details className="application-documents">
      <summary>Application documents</summary>

      <p className="muted">
        Tailored documents belong to this application.
        Your original resume is stored separately and
        is never overwritten here.
      </p>

      <button
        type="button"
        className="secondary-button"
        disabled={locked}
        onClick={() => void load()}
      >
        {context ? "Refresh documents" : "Open documents"}
      </button>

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

          {Object.entries(LABELS).map(([type, label]) => {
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

              <pre>{selected.content}</pre>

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
                  onClick={() => {
                    try {
                      printApplicationDocument(
                        selected.title,
                        selected.content,
                      );
                    } catch (failure) {
                      setError(
                        failure instanceof Error
                          ? failure.message
                          : "Unable to open print preview.",
                      );
                    }
                  }}
                >
                  Print / Save PDF
                </button>

                <button
                  type="button"
                  className="secondary-button"
                  disabled={locked}
                  onClick={() => {
                    try {
                      downloadApplicationDocx(
                        selected.title,
                        selected.content,
                      );
                    } catch (failure) {
                      setError(
                        failure instanceof Error
                          ? failure.message
                          : "Unable to export Word document.",
                      );
                    }
                  }}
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
            <details className="application-document-editor">
              <summary>Save a tailored document</summary>

              <p className="muted">
                Prepare a local draft from your active resume
                and career profile, or enter your own content.
                Review every claim before saving.
                Nothing is sent to an external AI provider.
              </p>

              <label>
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
              </label>

              <label>
                Target role
                <input
                  value={targetRole}
                  maxLength={200}
                  disabled={locked}
                  onChange={event =>
                    setTargetRole(event.target.value)
                  }
                />
              </label>

              <label>
                Target company
                <input
                  value={targetCompany}
                  maxLength={200}
                  disabled={locked}
                  onChange={event =>
                    setTargetCompany(event.target.value)
                  }
                />
              </label>

              <label>
                Job requirements
                <textarea
                  value={jobRequirements}
                  maxLength={30000}
                  rows={5}
                  disabled={locked}
                  placeholder="Paste relevant requirements from the job posting."
                  onChange={event =>
                    setJobRequirements(event.target.value)
                  }
                />
              </label>

              <button
                type="button"
                className="secondary-button"
                disabled={
                  locked ||
                  !targetRole.trim() ||
                  !targetCompany.trim()
                }
                onClick={() => void prepare()}
              >
                Prepare local draft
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
                Tailored document content
                <textarea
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
            </details>
          )}
        </>
      )}
    </details>
  );
}
