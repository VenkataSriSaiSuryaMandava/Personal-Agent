"use client";

import {
  useEffect, useMemo, useRef, useState,
} from "react";

import {
  Building2, Send, Mail, Search,
  RefreshCw, BriefcaseBusiness, FileText,
} from "lucide-react";

import {
  listRecords,
  saveRecord,
  type WorkspaceRecord,
  type RecordWorkspace,
} from "@/lib/workspaces";

import CareerContacts from "./CareerContacts";
import "./CareerRelationships.css";

type Purpose =
  "Job inquiry" |
  "Referral request" |
  "Application follow-up" |
  "Networking" |
  "Interview thank-you";

const PURPOSES: Purpose[] = [
  "Job inquiry",
  "Referral request",
  "Application follow-up",
  "Networking",
  "Interview thank-you",
];

const OUTREACH_PREFIX = "career-outreach:";
const COMPANY_PREFIX = "career-company:v1:";

function researchUrl(query: string) {
  return "https://www.google.com/search?q=" +
    encodeURIComponent(query);
}

async function loadRecords(workspace: RecordWorkspace) {
  const records: WorkspaceRecord[] = [];

  let offset: number | null = 0;

  // Bound local reads, with explicit truncation.
  for (let page = 0; page < 10 && offset !== null; page++) {
    const result = await listRecords(workspace, offset);
    records.push(...result.records);
    offset = result.next_offset;
  }

  return {
    records,
    truncated: offset !== null,
  };
}

function messageTemplate(
  purpose: Purpose,
  contact: string,
  employer: string,
  role: string,
) {
  const name = contact.trim() || "[Name]";
  const company = employer.trim() || "[Company]";
  const position = role.trim() || "[Role]";

  const messages: Record<Purpose, string> = {
    "Job inquiry":
      `I am interested in the ${position} opportunity at ${company}. I would appreciate any guidance about the role and application process.`,

    "Referral request":
      `I am exploring the ${position} opportunity at ${company}. If you are comfortable sharing advice about the referral process, I would appreciate your guidance.`,

    "Application follow-up":
      `I wanted to follow up regarding my application for ${position} at ${company}. I remain interested in the opportunity and would appreciate any available updates.`,

    "Networking":
      `I am interested in learning more about the work at ${company}. I would appreciate the opportunity to connect and hear about your professional experience.`,

    "Interview thank-you":
      `Thank you for taking the time to discuss the ${position} opportunity at ${company}. I appreciated learning more about the role and team.`,
  };

  return [
    `Hi ${name},`,
    "",
    messages[purpose],
    "",
    "Thank you for your time.",
    "",
    "Best regards,",
    "[Your name]",
  ].join(String.fromCharCode(10));
}

export default function CareerRelationships({
  mode,
  publicMode,
  company,
  onCompanyChange,
  onOutreach,
  initialContact,
  onContactChange,
}: {
  mode: "companies" | "outreach";
  publicMode: boolean;
  company: string;
  onCompanyChange: (name: string) => void;
  onOutreach: (name: string) => void;
  initialContact: {
    name: string;
    email: string;
    role: string;
  };
  onContactChange: (value: {
    name: string;
    email: string;
    role: string;
  }) => void;
}) {
  const [applications, setApplications] =
    useState<WorkspaceRecord[]>([]);

  const [drafts, setDrafts] =
    useState<WorkspaceRecord[]>([]);

  const [companyRecords, setCompanyRecords] =
    useState<WorkspaceRecord[]>([]);

  const [companyUrl, setCompanyUrl] = useState("");
  const [companyNotes, setCompanyNotes] = useState("");

  const [editingCompany, setEditingCompany] =
    useState<WorkspaceRecord | undefined>();

  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [recordsReady, setRecordsReady] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [truncated, setTruncated] = useState(false);
  const [refresh, setRefresh] = useState(0);

  const [companyView, setCompanyView] =
    useState<"companies" | "people">("companies");

  const [contact, setContact] =
    useState(initialContact.name);

  const [recipient, setRecipient] =
    useState(initialContact.email);

  const [role, setRole] =
    useState(initialContact.role);
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [purpose, setPurpose] =
    useState<Purpose>("Job inquiry");

  const [editing, setEditing] =
    useState<WorkspaceRecord | undefined>();

  const operation = useRef(false);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    if (publicMode) return;

    let active = true;

    Promise.all([
      loadRecords("jobs"),
      loadRecords("email"),
      loadRecords("research"),
    ])
      .then(([jobs, email, research]) => {
        if (!active) return;

        setApplications(jobs.records);
        setRecordsReady(true);

        setCompanyRecords(
          research.records.filter(record =>
            record.reference.startsWith(COMPANY_PREFIX)
          ),
        );

        setDrafts(email.records.filter(
          record => record.reference.startsWith(OUTREACH_PREFIX),
        ));

        setTruncated(
          jobs.truncated ||
          email.truncated ||
          research.truncated
        );
        setError("");
      })
      .catch(failure => {
        if (active) {
          setError(
            failure instanceof Error
              ? failure.message
              : "Unable to load Career records.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [publicMode, refresh, mode]);

  const companies = useMemo(() => {
    const groups = new Map<string, {
      name: string;
      applications: WorkspaceRecord[];
    }>();

    for (const application of applications) {
      const name = application.detail.trim();

      if (!name) continue;

      const key = name.toLocaleLowerCase();

      const existing = groups.get(key);

      if (existing) {
        existing.applications.push(application);
      } else {
        groups.set(key, {
          name,
          applications: [application],
        });
      }
    }

    for (const record of companyRecords) {
      const name = record.title.trim();
      const key = name.toLocaleLowerCase();

      if (name && !groups.has(key)) {
        groups.set(key, {
          name,
          applications: [],
        });
      }
    }

    return [...groups.values()].sort(
      (a, b) => a.name.localeCompare(b.name),
    );
  }, [applications, companyRecords]);

  const selected = companies.find(
    item => item.name === company,
  );

  const visibleCompanies = companies.filter(
    item => item.name.toLowerCase()
      .includes(search.toLowerCase()),
  );

  const visibleDrafts = drafts.filter(
    item =>
      [item.title, item.detail, item.reference]
        .join(" ")
        .toLowerCase()
        .includes(search.toLowerCase()),
  );

  function selectCompany(name: string) {
    onCompanyChange(name);

    const existing = companyRecords.find(record =>
      record.title.trim().toLowerCase() ===
      name.trim().toLowerCase()
    );

    setEditingCompany(existing);

    setCompanyUrl(
      existing
        ? existing.reference.slice(COMPANY_PREFIX.length)
        : "",
    );

    setCompanyNotes(existing?.notes ?? "");
    setNotice("");
    setError("");
  }

  async function saveCompany() {
    if (
      publicMode ||
      operation.current ||
      loading ||
      !recordsReady
    ) return;

    setError("");
    setNotice("");

    const name = company.trim();

    if (!name) {
      setError("Enter a company name.");
      return;
    }

    if (
      name.length > 160 ||
      /[\\r\\n\\t]/.test(name) ||
      companyNotes.length > 8000
    ) {
      setError("Company profile exceeds storage limits.");
      return;
    }

    let url = "";

    try {
      if (companyUrl.trim()) {
        const parsed = new URL(companyUrl.trim());

        if (
          parsed.protocol !== "https:" ||
          parsed.username ||
          parsed.password ||
          parsed.port ||
          !parsed.hostname.includes(".") ||
          parsed.hostname === "localhost"
        ) {
          throw new Error(
            "Enter a public HTTPS company URL.",
          );
        }

        if (
          parsed.hostname === "linkedin.com" ||
          parsed.hostname.endsWith(".linkedin.com")
        ) {
          if (!parsed.pathname.startsWith("/company/")) {
            throw new Error(
              "Use a LinkedIn company page URL.",
            );
          }

          parsed.search = "";
        }

        parsed.hash = "";
        url = parsed.toString();
      }

      if ((COMPANY_PREFIX + url).length > 2000) {
        throw new Error("Company URL is too long.");
      }

      if (truncated) {
        throw new Error(
          "Complete duplicate checking is unavailable.",
        );
      }

      const duplicate = companyRecords.find(record =>
        record.id !== editingCompany?.id &&
        (
          record.title.trim().toLowerCase() ===
            name.toLowerCase() ||
          (
            !!url &&
            record.reference === COMPANY_PREFIX + url
          )
        )
      );

      if (duplicate) {
        throw new Error(
          "Company already exists. Select its existing record.",
        );
      }
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "Invalid company information.",
      );
      return;
    }

    operation.current = true;
    setBusy(true);

    try {
      const record = await saveRecord(
        "research",
        {
          title: name,
          detail: "Career company profile",
          notes: companyNotes.trim(),
          status: "planned",
          reference: COMPANY_PREFIX + url,
          scheduled_at: "",
          priority: "normal",
        },
        editingCompany,
      );

      if (!mounted.current) return;

      setEditingCompany(record);
      setCompanyUrl(url);

      setCompanyRecords(previous => [
        record,
        ...previous.filter(item => item.id !== record.id),
      ]);

      setNotice(
        "Company saved locally. Source details remain unverified.",
      );
    } catch (failure) {
      if (mounted.current) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Unable to save company.",
        );
      }
    } finally {
      operation.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  function prepareDraft() {
    if (!company.trim() || !role.trim()) {
      setError("Enter the company and role first.");
      return;
    }

    setError("");
    setNotice("");

    setSubject(`${purpose} — ${role} at ${company}`.slice(0, 160));

    setMessage(
      messageTemplate(purpose, contact, company, role),
    );
  }

  function clearDraft() {
    setEditing(undefined);

    onContactChange({
      name: "",
      email: "",
      role: "",
    });

    setContact("");
    setRecipient("");
    setRole("");
    setSubject("");
    setMessage("");
    setPurpose("Job inquiry");
    setError("");
    setNotice("");
  }

  function editDraft(record: WorkspaceRecord) {
    setEditing(record);
    setSubject(record.title);
    setRecipient(record.detail);
    setMessage(record.notes);

    onCompanyChange(
      record.reference.slice(OUTREACH_PREFIX.length),
    );

    setContact("");
    setRole("");
    setNotice("");
    setError("");
  }

  async function saveDraft() {
    if (
      publicMode ||
      operation.current ||
      loading ||
      !recordsReady
    ) return;

    if (
      !company.trim() ||
      !subject.trim() ||
      !message.trim()
    ) {
      setError("Company, subject and message are required.");
      return;
    }

    if (
      subject.trim().length > 160 ||
      /[\\r\\n\\t]/.test(subject) ||
      message.length > 8000 ||
      recipient.trim().length > 500 ||
      (OUTREACH_PREFIX + company.trim()).length > 2000
    ) {
      setError("Draft exceeds supported Email storage limits.");
      return;
    }

    if (
      recipient.trim() &&
      !/^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(recipient.trim())
    ) {
      setError("Enter a valid recipient email format.");
      return;
    }

    operation.current = true;
    setBusy(true);
    setError("");
    setNotice("");

    try {
      const record = await saveRecord(
        "email",
        {
          title: subject.trim(),
          detail: recipient.trim(),
          notes: message,
          status: "draft",
          reference: OUTREACH_PREFIX + company.trim(),
          scheduled_at: "",
          priority: "normal",
        },
        editing,
      );

      if (!mounted.current) return;

      setEditing(record);

      setDrafts(previous => [
        record,
        ...previous.filter(item => item.id !== record.id),
      ]);

      setNotice(
        "Draft saved in Email. No message has been sent.",
      );
    } catch (failure) {
      if (mounted.current) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Unable to save draft.",
        );
      }
    } finally {
      operation.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  if (publicMode) {
    return (
      <section className="panel career-panel">
        <h2>{mode === "companies" ? "Companies" : "Outreach"}</h2>
        <p className="muted">
          Professional relationships and outreach drafts
          are available in the private Owner workspace.
        </p>
      </section>
    );
  }

  return (
    <section className="panel career-panel relationship-workspace">
      <header className="relationship-heading">
        <div>
          <h2>
            {mode === "companies" ? "Companies" : "Outreach"}
          </h2>

          <p className="muted">
            {mode === "companies"
              ? "Employers associated with your saved applications."
              : "Prepare messages using your shared Email drafts."}
          </p>
        </div>

        <button
          type="button"
          className="secondary-button"
          disabled={busy || loading}
          onClick={() => {
            setRecordsReady(false);
            setLoading(true);
            setRefresh(value => value + 1);
          }}
        >
          <RefreshCw size={15}/>
          Refresh
        </button>
      </header>

      {error && (
        <p className="notice error-notice" role="alert">
          {error}
        </p>
      )}

      {notice && (
        <p className="notice" role="status">{notice}</p>
      )}

      {loading && (
        <p className="muted" role="status">Loading records...</p>
      )}

      {truncated && (
        <p className="notice">
          Showing a bounded selection of loaded records.
          Counts are not database-wide totals.
        </p>
      )}

      {mode === "companies" && (
        <div className="relationship-tabs">
          <button
            type="button"
            className="secondary-button"
            aria-pressed={companyView === "companies"}
            onClick={() => setCompanyView("companies")}
          >
            Companies
          </button>
          <button
            type="button"
            className="secondary-button"
            aria-pressed={companyView === "people"}
            onClick={() => setCompanyView("people")}
          >
            People &amp; Contacts
          </button>
        </div>
      )}

      {mode === "companies" && companyView === "people" ? (
        <CareerContacts
          company={company}
          publicMode={publicMode}
          onPrepareOutreach={person => {
            clearDraft();

            const handoff = {
              name: person.name,
              email: person.email,
              role: person.applicationRole ?? "",
            };

            onContactChange(handoff);
            setContact(handoff.name);
            setRecipient(handoff.email);
            setRole(handoff.role);

            onCompanyChange(person.company);
            onOutreach(person.company);
          }}
        />
      ) : (
      <>
      <div className="relationship-search">
        <Search size={16}/>
        <input
          aria-label="Search records"
          placeholder={
            mode === "companies"
              ? "Search companies"
              : "Search outreach drafts"
          }
          value={search}
          onChange={event => setSearch(event.target.value)}
        />
      </div>

      <div className="relationship-layout">
        <aside className="relationship-list">
          {mode === "companies" ? (
            <>
              <h3>Companies ({visibleCompanies.length})</h3>

              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={() => selectCompany("")}
              >
                <Building2 size={16}/>
                Add or import company
              </button>

              {visibleCompanies.map(item => (
                <button
                  type="button"
                  className="secondary-button relationship-item"
                  key={item.name}
                  aria-pressed={company === item.name}
                  onClick={() => selectCompany(item.name)}
                >
                  <Building2 size={19}/>

                  <span>
                    <strong>{item.name}</strong>
                    <small>
                      {item.applications.length} loaded applications
                    </small>
                  </span>
                </button>
              ))}

              {!loading && !visibleCompanies.length && (
                <p className="muted">
                  No matching companies in loaded applications.
                </p>
              )}
            </>
          ) : (
            <>
              <h3>Outreach ({visibleDrafts.length})</h3>

              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={clearDraft}
              >
                <FileText size={15}/>
                New draft
              </button>

              {visibleDrafts.map(item => (
                <button
                  type="button"
                  className="secondary-button relationship-item"
                  key={item.id}
                  disabled={busy}
                  aria-pressed={editing?.id === item.id}
                  onClick={() => editDraft(item)}
                >
                  <Mail size={18}/>

                  <span>
                    <strong>{item.title}</strong>
                    <small>{item.status}</small>
                  </span>
                </button>
              ))}
            </>
          )}
        </aside>

        <div className="relationship-detail">
          {mode === "companies" ? (
            <>
            <div className="relationship-form">
              <h3>Company profile</h3>

              <label>
                Company name
                <input
                  value={company}
                  maxLength={160}
                  disabled={busy}
                  onChange={event =>
                    onCompanyChange(event.target.value)
                  }
                />
              </label>

              <label>
                Company website or LinkedIn URL
                <input
                  type="url"
                  value={companyUrl}
                  maxLength={1000}
                  disabled={busy}
                  onChange={event =>
                    setCompanyUrl(event.target.value)
                  }
                />
              </label>

              <label>
                Research and private notes
                <textarea
                  rows={4}
                  value={companyNotes}
                  maxLength={2000}
                  disabled={busy}
                  onChange={event =>
                    setCompanyNotes(event.target.value)
                  }
                />
              </label>

              <button
                type="button"
                className="secondary-button"
                disabled={
                  busy || loading ||
                  !recordsReady ||
                  truncated || !company.trim()
                }
                onClick={() => void saveCompany()}
              >
                Save company profile
              </button>

              <p className="muted">
                URLs are registered as research sources.
                Automated retrieval is not available yet.
              </p>
            </div>

            {selected ? (
              <>
                <div className="relationship-heading">
                  <div>
                    <h3>{selected.name}</h3>
                    <p className="muted">
                      Application-derived company record
                    </p>
                  </div>

                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => onOutreach(selected.name)}
                  >
                    <Send size={15}/>
                    Prepare outreach
                  </button>
                </div>

                <h4>Research</h4>

                <div className="relationship-tabs">
                  {[
                    {
                      label: "Official website",
                      query: selected.name + " official website",
                    },
                    {
                      label: "Careers",
                      query: selected.name + " careers jobs",
                    },
                    {
                      label: "Recruiters",
                      query: selected.name +
                        " recruiter talent acquisition LinkedIn",
                    },
                    {
                      label: "Hiring teams",
                      query: selected.name +
                        " hiring manager engineering LinkedIn",
                    },
                  ].map(item => (
                    <a
                      key={item.label}
                      className="secondary-button"
                      href={researchUrl(item.query)}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {item.label}
                    </a>
                  ))}
                </div>

                <p className="muted">
                  Research opens an external public search.
                  Results are not automatically verified or imported.
                </p>

                <h4>Applications</h4>

                {selected.applications.map(item => (
                  <div className="relationship-record" key={item.id}>
                    <BriefcaseBusiness size={18}/>

                    <div>
                      <strong>{item.title}</strong>
                      <p className="muted">{item.status}</p>
                    </div>
                  </div>
                ))}

                <p className="muted">
                  Company details and recruiter identities
                  have not been independently verified.
                </p>
              </>
            ) : (
              <p className="muted">
                Select or add a company to review
                related applications and contacts.
              </p>
            )}
            </>
          ) : (
            <div className="relationship-form">
              <h3>{editing ? "Edit draft" : "Compose outreach"}</h3>

              <div className="relationship-fields">
                <label>
                  Company
                  <input
                    value={company}
                    maxLength={200}
                    disabled={busy}
                    onChange={event =>
                      onCompanyChange(event.target.value)
                    }
                  />
                </label>

                <label>
                  Job title
                  <input
                    value={role}
                    maxLength={200}
                    disabled={busy}
                    onChange={event => setRole(event.target.value)}
                  />
                </label>

                <label>
                  Contact name
                  <input
                    value={contact}
                    maxLength={200}
                    disabled={busy}
                    onChange={event =>
                      setContact(event.target.value)
                    }
                  />
                </label>

                <label>
                  Recipient email (if known)
                  <input
                    type="email"
                    value={recipient}
                    maxLength={300}
                    disabled={busy}
                    onChange={event =>
                      setRecipient(event.target.value)
                    }
                  />
                </label>

                <label>
                  Purpose
                  <select
                    value={purpose}
                    disabled={busy}
                    onChange={event =>
                      setPurpose(event.target.value as Purpose)
                    }
                  >
                    {PURPOSES.map(item => (
                      <option key={item}>{item}</option>
                    ))}
                  </select>
                </label>
              </div>

              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={prepareDraft}
              >
                <FileText size={15}/>
                Prepare template
              </button>

              <label>
                Subject
                <input
                  value={subject}
                  maxLength={160}
                  disabled={busy}
                  onChange={event =>
                    setSubject(event.target.value)
                  }
                />
              </label>

              <label>
                Message
                <textarea
                  value={message}
                  rows={12}
                  maxLength={8000}
                  disabled={busy}
                  onChange={event =>
                    setMessage(event.target.value)
                  }
                />
              </label>

              <button
                type="button"
                className="secondary-button"
                disabled={
                  busy ||
                  loading ||
                  !recordsReady ||
                  !company.trim() ||
                  !subject.trim() ||
                  !message.trim()
                }
                onClick={() => void saveDraft()}
              >
                <Mail size={16}/>
                {busy ? "Saving..." : "Save to Email"}
              </button>

              <p className="muted">
                Review template claims and placeholders before
                using the message. Saving creates a local Email
                draft, not an external send.
              </p>
            </div>
          )}
        </div>
      </div>
      </>
      )}
    </section>
  );
}
