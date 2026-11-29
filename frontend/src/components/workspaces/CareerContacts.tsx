"use client";

import {
  useEffect, useRef, useState,
} from "react";

import {
  UserRound, Plus, Link2,
  Search, Mail, RefreshCw,
} from "lucide-react";

import {
  listRecords,
  saveRecord,
  type WorkspaceRecord,
} from "@/lib/workspaces";

const CONTACT_PREFIX = "career-contact:v1:";

type ContactKind =
  "Recruiter" |
  "Technical recruiter" |
  "Hiring manager" |
  "Team member" |
  "Professional connection";

const CONTACT_TYPES: ContactKind[] = [
  "Recruiter",
  "Technical recruiter",
  "Hiring manager",
  "Team member",
  "Professional connection",
];

type Contact = {
  name: string;
  company: string;
  title: string;
  kind: ContactKind;
  email: string;
  profileUrl: string;
  notes: string;
  applicationId?: string;
  applicationRole?: string;
};

type ContactEntry = {
  record: WorkspaceRecord;
  person: Contact;
};

function emptyContact(company = ""): Contact {
  return {
    name: "",
    company,
    title: "",
    kind: "Recruiter",
    email: "",
    profileUrl: "",
    notes: "",
    applicationId: "",
    applicationRole: "",
  };
}

function normalize(value: string) {
  return value.trim().toLowerCase()
    .replace(/\\s+/g, " ");
}

function normalizeProfileUrl(value: string) {
  if (!value.trim()) return "";

  const parsed = new URL(value.trim());

  if (
    parsed.protocol !== "https:" ||
    parsed.username ||
    parsed.password ||
    parsed.port ||
    parsed.hostname === "localhost" ||
    !parsed.hostname.includes(".")
  ) {
    throw new Error("Enter a public HTTPS profile URL.");
  }

  const host = parsed.hostname.toLowerCase();

  if (
    host === "linkedin.com" ||
    host.endsWith(".linkedin.com")
  ) {
    if (!parsed.pathname.startsWith("/in/")) {
      throw new Error(
        "Use an individual LinkedIn profile URL.",
      );
    }
  }

  parsed.hash = "";

  if (
    host === "linkedin.com" ||
    host.endsWith(".linkedin.com")
  ) {
    parsed.search = "";
  }

  return parsed.toString();
}

function decode(record: WorkspaceRecord): ContactEntry | null {
  if (!record.reference.startsWith(CONTACT_PREFIX)) {
    return null;
  }

  try {
    const value = JSON.parse(record.notes) as Contact;

    if (!value || typeof value !== "object") return null;

    for (const field of [
      "name", "company", "title", "email",
      "profileUrl", "notes",
    ] as const) {
      if (typeof value[field] !== "string") {
        return null;
      }
    }

    if (!CONTACT_TYPES.includes(value.kind)) {
      return null;
    }

    if (
      value.applicationId !== undefined &&
      typeof value.applicationId !== "string"
    ) return null;

    if (
      value.applicationRole !== undefined &&
      typeof value.applicationRole !== "string"
    ) return null;

    return { record, person: value };
  } catch {
    return null;
  }
}

export default function CareerContacts({
  company,
  publicMode,
  onPrepareOutreach,
}: {
  company: string;
  publicMode: boolean;
  onPrepareOutreach: (person: Contact) => void;
}) {
  const [contacts, setContacts] =
    useState<ContactEntry[]>([]);

  const [applications, setApplications] =
    useState<WorkspaceRecord[]>([]);

  const [applicationListComplete,
    setApplicationListComplete] = useState(false);

  const [person, setPerson] =
    useState<Contact>(() => emptyContact(company));

  const [editing, setEditing] =
    useState<WorkspaceRecord | undefined>();

  const [search, setSearch] = useState("");
  const [importUrl, setImportUrl] = useState("");
  const [companyOnly, setCompanyOnly] = useState(false);

  const [loading, setLoading] = useState(true);
  const [directoryReady, setDirectoryReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [truncated, setTruncated] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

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

    async function load() {
      const records: ContactEntry[] = [];
      let offset: number | null = 0;

      for (
        let page = 0;
        page < 10 && offset !== null;
        page++
      ) {
        const result = await listRecords(
          "research", offset,
        );

        for (const record of result.records) {
          const entry = decode(record);
          if (entry) records.push(entry);
        }

        offset = result.next_offset;
      }

      if (!active) return;

      const jobs: WorkspaceRecord[] = [];
      let jobOffset: number | null = 0;

      for (
        let page = 0;
        page < 10 && jobOffset !== null;
        page++
      ) {
        const result = await listRecords(
          "jobs", jobOffset,
        );

        jobs.push(...result.records);
        jobOffset = result.next_offset;
      }

      if (!active) return;

      setApplications(jobs);
      setApplicationListComplete(jobOffset === null);

      setContacts(records);
      setDirectoryReady(offset === null);
      setTruncated(offset !== null);
      setError("");
    }

    void load()
      .catch(failure => {
        if (active) {
          setError(
            failure instanceof Error
              ? failure.message
              : "Unable to load contacts.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [publicMode, refresh]);

  const visible = contacts.filter(({ person: entry }) => {
    if (
      companyOnly &&
      company &&
      normalize(entry.company) !== normalize(company)
    ) {
      return false;
    }

    return [
      entry.name,
      entry.company,
      entry.title,
      entry.kind,
      entry.email,
    ].join(" ").toLowerCase()
      .includes(search.toLowerCase());
  });

  function change<K extends keyof Contact>(
    key: K,
    value: Contact[K],
  ) {
    setPerson(previous => ({
      ...previous,
      [key]: value,
    }));
    setNotice("");
  }

  function reset() {
    setEditing(undefined);
    setPerson(emptyContact(company));
    setImportUrl("");
    setError("");
    setNotice("");
  }

  function registerUrl() {
    try {
      const url = normalizeProfileUrl(importUrl);

      if (!url) {
        throw new Error("Enter a profile URL.");
      }

      setPerson(previous => ({
        ...previous,
        profileUrl: url,
      }));

      setNotice("");

      setError("");
      setNotice(
        "Profile URL registered. Complete the contact details manually. No profile data was retrieved.",
      );
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "Invalid profile URL.",
      );
    }
  }

  async function saveContact() {
    if (
      publicMode ||
      operation.current ||
      !directoryReady ||
      loading
    ) return;

    setError("");
    setNotice("");

    let clean: Contact;

    try {
      clean = {
        name: person.name.trim(),
        company: person.company.trim(),
        title: person.title.trim(),
        kind: person.kind,
        email: person.email.trim(),
        profileUrl: normalizeProfileUrl(person.profileUrl),
        notes: person.notes.trim(),
        applicationId: person.applicationId ?? "",
        applicationRole: person.applicationRole ?? "",
      };

      if (!clean.name || !clean.company) {
        throw new Error(
          "Contact name and company are required.",
        );
      }

      if (
        clean.email &&
        !/^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(clean.email)
      ) {
        throw new Error("Enter a valid email format.");
      }

      if (clean.applicationId) {
        const linked = applications.find(
          item =>
            String(item.id) === clean.applicationId &&
            normalize(item.detail) === normalize(clean.company),
        );

        if (!linked) {
          throw new Error(
            "Select an existing application at this company.",
          );
        }

        clean.applicationRole = linked.title;
      } else {
        clean.applicationRole = "";
      }

      if (
        clean.name.length > 160 ||
        clean.company.length > 500 ||
        JSON.stringify(clean).length > 8000 ||
        (CONTACT_PREFIX + clean.profileUrl).length > 2000
      ) {
        throw new Error(
          "Contact exceeds the supported storage limits.",
        );
      }

      if (/[\\r\\n\\t]/.test(clean.name)) {
        throw new Error(
          "Contact name must be a single line.",
        );
      }

      if (truncated) {
        throw new Error(
          "The directory exceeds the current load limit. Duplicate checking is incomplete.",
        );
      }

      const duplicate = contacts.find(entry => {
        if (entry.record.id === editing?.id) return false;

        const other = entry.person;

        return (
          (
            clean.profileUrl &&
            clean.profileUrl === other.profileUrl
          ) ||
          (
            clean.email &&
            normalize(clean.email) === normalize(other.email)
          ) ||
          (
            normalize(clean.name) === normalize(other.name) &&
            normalize(clean.company) === normalize(other.company)
          )
        );
      });

      if (duplicate) {
        throw new Error(
          "A matching contact already exists. Edit the existing contact instead.",
        );
      }
    } catch (failure) {
      setError(
        failure instanceof Error
          ? failure.message
          : "Invalid contact.",
      );
      return;
    }

    operation.current = true;
    setBusy(true);

    try {
      const record = await saveRecord(
        "research",
        {
          title: clean.name,
          detail: clean.company,
          notes: JSON.stringify(clean),
          status: "planned",
          reference: CONTACT_PREFIX + clean.profileUrl,
          scheduled_at: "",
          priority: "normal",
        },
        editing,
      );

      if (!mounted.current) return;

      setEditing(record);
      setPerson(clean);

      setContacts(previous => [
        { record, person: clean },
        ...previous.filter(
          entry => entry.record.id !== record.id,
        ),
      ]);

      setNotice(
        "Contact saved. Identity and mailbox ownership remain unverified.",
      );
    } catch (failure) {
      if (mounted.current) {
        setError(
          failure instanceof Error
            ? failure.message
            : "Unable to save contact.",
        );
      }
    } finally {
      operation.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  if (publicMode) {
    return (
      <p className="muted">
        Contacts are available in the private Owner workspace.
      </p>
    );
  }

  return (
    <div className="relationship-workspace">
      <div className="relationship-heading">
        <div>
          <h3>People &amp; Contacts</h3>
          <p className="muted">
            Recruiters, hiring managers and professional connections.
          </p>
        </div>

        <button
          type="button"
          className="secondary-button"
          disabled={busy || loading}
          onClick={() => {
            setDirectoryReady(false);
            setLoading(true);
            setRefresh(value => value + 1);
          }}
        >
          <RefreshCw size={15}/>
          Refresh
        </button>
      </div>

      {error && (
        <p className="notice error-notice" role="alert">
          {error}
        </p>
      )}

      {notice && (
        <p className="notice" role="status">{notice}</p>
      )}

      {truncated && (
        <p className="notice">
          Directory load limit reached. Contact creation
          is disabled until complete duplicate checking is available.
        </p>
      )}

      <div className="relationship-search">
        <Search size={16}/>
        <input
          aria-label="Search contacts"
          placeholder="Search name, company or title"
          value={search}
          onChange={event => setSearch(event.target.value)}
        />
      </div>

      {company && (
        <label className="relationship-checkbox">
          <input
            type="checkbox"
            checked={companyOnly}
            onChange={event =>
              setCompanyOnly(event.target.checked)
            }
          />
          Only contacts at {company}
        </label>
      )}

      <div className="relationship-layout">
        <aside className="relationship-list">
          <h4>Contacts ({visible.length})</h4>

          <button
            type="button"
            className="secondary-button"
            disabled={busy}
            onClick={reset}
          >
            <Plus size={16}/>
            Add contact
          </button>

          {visible.map(({ record, person: entry }) => (
            <button
              type="button"
              className="secondary-button relationship-item"
              key={record.id}
              disabled={busy}
              aria-pressed={editing?.id === record.id}
              onClick={() => {
                setEditing(record);
                setPerson(entry);
                setNotice("");
                setError("");
              }}
            >
              <UserRound size={20}/>
              <span>
                <strong>{entry.name}</strong>
                <small>{entry.kind} · {entry.company}</small>
              </span>
            </button>
          ))}

          {!loading && visible.length === 0 && (
            <p className="muted">No matching contacts.</p>
          )}
        </aside>

        <div className="relationship-detail relationship-form">
          <h3>{editing ? "Edit contact" : "New contact"}</h3>

          <div className="relationship-form">
            <label>
              Import recruiter or professional profile URL
              <input
                type="url"
                value={importUrl}
                maxLength={1000}
                disabled={busy}
                placeholder="https://www.linkedin.com/in/..."
                onChange={event =>
                  setImportUrl(event.target.value)
                }
              />
            </label>

            <button
              type="button"
              className="secondary-button"
              disabled={busy || !importUrl.trim()}
              onClick={registerUrl}
            >
              <Link2 size={16}/>
              Register profile URL
            </button>

            <p className="muted">
              Automated profile retrieval is not available.
              Register the source and complete details manually.
            </p>
          </div>

          <div className="relationship-fields">
            <label>
              Full name
              <input
                value={person.name}
                maxLength={160}
                disabled={busy}
                onChange={event =>
                  change("name", event.target.value)
                }
              />
            </label>

            <label>
              Company
              <input
                value={person.company}
                maxLength={200}
                disabled={busy}
                onChange={event =>
                  setPerson(previous => ({
                    ...previous,
                    company: event.target.value,
                    applicationId: "",
                    applicationRole: "",
                  }))
                }
              />
            </label>

            <label>
              Professional title
              <input
                value={person.title}
                maxLength={200}
                disabled={busy}
                onChange={event =>
                  change("title", event.target.value)
                }
              />
            </label>

            <label>
              Contact type
              <select
                value={person.kind}
                disabled={busy}
                onChange={event =>
                  change(
                    "kind",
                    event.target.value as ContactKind,
                  )
                }
              >
                {CONTACT_TYPES.map(type => (
                  <option key={type}>{type}</option>
                ))}
              </select>
            </label>

            <label>
              Professional email
              <input
                type="email"
                value={person.email}
                maxLength={300}
                disabled={busy}
                onChange={event =>
                  change("email", event.target.value)
                }
              />
            </label>

            <label>
              Profile or evidence URL
              <input
                type="url"
                value={person.profileUrl}
                maxLength={1000}
                disabled={busy}
                onChange={event =>
                  change("profileUrl", event.target.value)
                }
              />
            </label>
          </div>

          <label>
            Related application

            <select
              value={person.applicationId ?? ""}
              disabled={busy || loading}
              onChange={event => {
                const id = event.target.value;

                const selected = applications.find(
                  item => String(item.id) === id,
                );

                setPerson(previous => ({
                  ...previous,
                  applicationId: id,
                  applicationRole: selected?.title ?? "",
                }));

                setNotice("");
              }}
            >
              <option value="">No application linked</option>

              {applications
                .filter(item =>
                  normalize(item.detail) ===
                  normalize(person.company)
                )
                .map(item => (
                  <option
                    key={item.id}
                    value={String(item.id)}
                  >
                    {item.title} — {item.status}
                  </option>
                ))}
            </select>
          </label>

          {!applicationListComplete && !loading && (
            <p className="muted">
              Application selection is limited to loaded records.
            </p>
          )}

          <div className="relationship-tabs">
            <a
              className="secondary-button"
              href={
                "https://www.google.com/search?q=" +
                encodeURIComponent(
                  person.company + " " +
                  person.kind + " LinkedIn"
                )
              }
              target="_blank"
              rel="noopener noreferrer"
            >
              Find professional contacts
            </a>

            {person.name.trim() && (
              <a
                className="secondary-button"
                href={
                  "https://www.google.com/search?q=" +
                  encodeURIComponent(
                    person.name + " " +
                    person.company + " professional profile"
                  )
                }
                target="_blank"
                rel="noopener noreferrer"
              >
                Research contact identity
              </a>
            )}
          </div>

          <p className="muted">
            External searches help you locate public professional
            information. No identity or email is automatically verified.
          </p>

          <label>
            Private notes
            <textarea
              rows={4}
              value={person.notes}
              maxLength={2000}
              disabled={busy}
              onChange={event =>
                change("notes", event.target.value)
              }
            />
          </label>

          <div className="relationship-verification">
            <strong>Contact evidence</strong>
            <small>Identity: Not independently verified</small>
            <small>
              Email provenance:
              {person.email ? " User-provided" : " Unknown"}
            </small>
            <small>Mailbox verification: Not checked</small>
          </div>

          <div className="relationship-tabs">
            <button
              type="button"
              className="secondary-button"
              disabled={
                busy ||
                loading ||
                !directoryReady ||
                truncated ||
                !person.name.trim() ||
                !person.company.trim()
              }
              onClick={() => void saveContact()}
            >
              {busy ? "Saving..." : "Save contact"}
            </button>

            <button
              type="button"
              className="secondary-button"
              disabled={busy || !editing}
              onClick={() => {
                const entry = contacts.find(
                  item => item.record.id === editing?.id,
                );

                if (entry) {
                  onPrepareOutreach(entry.person);
                }
              }}
            >
              <Mail size={16}/>
              Prepare outreach
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
