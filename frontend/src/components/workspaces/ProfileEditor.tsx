"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  BriefcaseBusiness, ChevronDown, Code, FileText, GraduationCap, Link2,
  MapPin, Plus, ShieldCheck, Trash2, UserRound,
} from "lucide-react";
import {
  getProfile, listResumes, saveProfile, type CareerProfile, type HistoryDates,
  type ProfileAddress, type ProfileEducation, type ProfileExperience,
  type ProfileProject, type ProfileSnapshot, type Resume,
} from "@/lib/career";
import "./ProfileEditor.css";

function Field({ label, value, onChange, type = "text", max = 300 }: {
  label: string; value: string; onChange: (value: string) => void; type?: string; max?: number;
}) {
  return <label>{label}<input type={type} value={value} maxLength={max}
    onChange={event => onChange(event.target.value)}/></label>;
}

function Notes({ label, value, onChange, max = 4000 }: {
  label: string; value: string; onChange: (value: string) => void; max?: number;
}) {
  return <label className="profile-span">{label}<textarea rows={4} maxLength={max}
    value={value} onChange={event => onChange(event.target.value)}/></label>;
}

function Select({ label, value, onChange, options }: {
  label: string; value: string; onChange: (value: string) => void; options: readonly (readonly [string, string])[];
}) {
  return <label>{label}<select value={value} onChange={event => onChange(event.target.value)}>
    {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
  </select></label>;
}

function NumberField({ label, value, onChange, min = 0, max = 100, step = "any" }: {
  label: string; value: number | null; onChange: (value: number | null) => void; min?: number; max?: number; step?: string;
}) {
  return <label>{label}<input type="number" min={min} max={max} step={step}
    value={value ?? ""} onChange={event => onChange(event.target.value === "" ? null : event.target.valueAsNumber)}/></label>;
}

function ProfileSection({ label, icon, children }: {label: string; icon: ReactNode; children: ReactNode}) {
  return <details className="profile-section" open>
    <summary>{icon}<h3>{label}</h3><ChevronDown size={16} className="profile-chevron"/></summary>
    <div className="profile-fields">{children}</div>
  </details>;
}

const dateDefaults = { start_date: "", end_date: "", current: false };
const employment = [
  ["full_time", "Full-time"], ["part_time", "Part-time"], ["contract", "Contract"], ["internship", "Internship"],
] as const;
const authorization = [
  ["", "Unspecified"], ["authorized", "Authorized to work"],
  ["not_authorized", "Not currently authorized"], ["varies", "Varies by country or role"],
] as const;

function Dates({ entry, update, currentLabel }: {
  entry: HistoryDates; update: (change: Partial<HistoryDates>) => void; currentLabel: string;
}) {
  return <>
    <Field label="Start date" type="date" value={entry.start_date} onChange={start_date => update({start_date})}/>
    <label>End date<input type="date" disabled={entry.current} value={entry.end_date}
      min={entry.start_date || undefined} onChange={event => update({end_date: event.target.value})}/></label>
    <label className="profile-checkbox"><input type="checkbox" checked={entry.current}
      onChange={event => update({current: event.target.checked})}/>{currentLabel}</label>
  </>;
}

function RecordGroup<T>({ label, singular, entries, onChange, blank, summarize, fields, legacy }: {
  label: string; singular: string; entries: T[]; onChange: (entries: T[]) => void;
  blank: T; summarize: (entry: T) => string; fields: (entry: T, update: (change: Partial<T>) => void) => ReactNode;
  legacy: string;
}) {
  const [keys, setKeys] = useState(() => entries.map((_, index) => index));
  const nextKey = useRef(entries.length);
  const openNew = useRef<number | null>(null);
  return <div className="profile-span profile-record-group">
    {entries.map((entry, index) => (
      <details className="profile-record" key={keys[index]} ref={element => {
        if (element && keys[index] === openNew.current) {
          element.open = true;
          openNew.current = null;
          element.querySelector("summary")?.focus();
        }
      }}>
        <summary><span>{summarize(entry) || `New ${singular}`}</span><ChevronDown size={16} className="profile-chevron"/></summary>
        <div className="profile-fields">
          {fields(entry, change => onChange(entries.map((item, position) => position === index ? {...item, ...change} : item)))}
          <div className="profile-span"><button type="button" className="secondary-button profile-delete"
            onClick={() => {
              if (!window.confirm(`Remove this ${singular} from the draft?`)) return;
              setKeys(keys.filter((_, position) => position !== index));
              onChange(entries.filter((_, position) => position !== index));
            }}><Trash2 size={15}/> Remove {singular}</button></div>
        </div>
      </details>
    ))}
    <button type="button" className="secondary-button" disabled={entries.length >= 30}
      onClick={() => {
        const key = nextKey.current++;
        openNew.current = key;
        setKeys([...keys, key]);
        onChange([...entries, blank]);
      }}><Plus size={16}/> {label}</button>
    {legacy && <details className="profile-legacy"><summary>Previously saved {singular} notes</summary><p>{legacy}</p></details>}
  </div>;
}

const identity = [
  ["first_name", "First name", "text"], ["last_name", "Last name", "text"],
  ["email", "Email address", "email"], ["phone", "Phone number", "tel"],
] as const;
const addressFields = [
  ["line1", "Address line 1"], ["line2", "Address line 2 (optional)"],
  ["city", "City"], ["region", "State or province"], ["country", "Country"], ["postal_code", "ZIP or postal code"],
] as const;

export default function ProfileEditor({ career = false, visible = true, onOpenResumes }: {
  career?: boolean; visible?: boolean; onOpenResumes?: () => void;
}) {
  const [snapshot, setSnapshot] = useState<ProfileSnapshot | null>(null);
  const [draft, setDraft] = useState<CareerProfile | null>(null);
  const [editorVersion, setEditorVersion] = useState(0);
  const [skills, setSkills] = useState("");
  const [master, setMaster] = useState<Resume | null>(null);
  const [resumeStatus, setResumeStatus] = useState("Loading active resume…");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const inFlight = useRef(false);

  function apply(result: ProfileSnapshot) {
    setSnapshot(result);
    setDraft(result.profile);
    setSkills(result.profile.skills.join(", "));
    setEditorVersion(version => version + 1);
  }

  useEffect(() => {
    let active = true;
    getProfile().then(result => { if (active) apply(result); })
      .catch((failure: Error) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!career || !visible) return;
    let active = true;
    listResumes().then(items => {
      if (!active) return;
      setMaster(items.find(item => item.is_active === 1) ?? null);
      setResumeStatus("No active master resume");
    }).catch(() => {
      if (active) {
        setMaster(null);
        setResumeStatus("Resume status unavailable");
      }
    });
    return () => { active = false; };
  }, [career, visible]);

  const dirty = !!draft && !!snapshot &&
    (draft !== snapshot.profile || skills !== snapshot.profile.skills.join(", "));
  function change(update: Partial<CareerProfile>) {
    setDraft(previous => previous ? {...previous, ...update} : previous);
    setNotice("");
  }

  async function perform(action: () => Promise<ProfileSnapshot>, success: string) {
    if (inFlight.current || busy) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      apply(await action());
      setNotice(success);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Profile operation failed.");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  function submit() {
    if (!draft || !snapshot) return;
    const changedName = draft.first_name !== snapshot.profile.first_name || draft.last_name !== snapshot.profile.last_name;
    const profile = {
      ...draft,
      full_name: changedName ? [draft.first_name, draft.last_name].map(name => name.trim()).filter(Boolean).join(" ") : draft.full_name,
      skills: career ? skills.split(",").map(skill => skill.trim()).filter(Boolean) : draft.skills,
    };
    void perform(() => saveProfile({...snapshot, profile}), "Profile saved locally.");
  }

  return <section className="profile-editor">
    <header className="profile-hero">
      <div className="profile-avatar"><UserRound size={31}/></div>
      <div>
        <h2>{career ? "My Profile" : "Profile"}</h2>
        <p>{[draft?.first_name, draft?.last_name].filter(Boolean).join(" ") || draft?.full_name || "Your personal information"}</p>
      </div>
      <span className="profile-private"><ShieldCheck size={16}/> Private workspace</span>
    </header>
    {error && <p className="notice error-notice" role="alert">{error}</p>}
    <form onSubmit={event => { event.preventDefault(); submit(); }}>
      <div className="profile-toolbar">
        <span role="status">{busy ? "Working…" : notice || (dirty ? "Unsaved changes" : snapshot ? "All changes saved" : "Profile unavailable")}</span>
        <button type="button" className="secondary-button" disabled={busy}
          onClick={() => {
            if (!dirty || window.confirm("Reload the saved profile and discard this draft?")) {
              void perform(getProfile, "Saved profile reloaded.");
            }
          }}>Refresh profile</button>
        <button type="submit" className="secondary-button fw-primary" disabled={busy || !dirty}>Save profile</button>
      </div>
      {draft && snapshot && <fieldset className="profile-form" disabled={busy}>
        <ProfileSection label="Personal information" icon={<UserRound size={19}/>}>
          {!draft.first_name && !draft.last_name && draft.full_name &&
            <p className="profile-span muted">Previously saved name: {draft.full_name}</p>}
          {identity.map(([key, label, type]) => <Field key={key} label={label} type={type}
            max={key === "first_name" ? 149 : key === "last_name" ? 150 : 300}
            value={draft[key]} onChange={value => change({[key]: value})}/>)}
        </ProfileSection>
        <ProfileSection label="Current address" icon={<MapPin size={19}/>}>
          {draft.location && <p className="profile-span muted">Previously saved location: {draft.location}</p>}
          {addressFields.map(([key, label]) => <Field key={key} label={label} value={draft.address[key]}
            onChange={value => change({address: {...draft.address, [key]: value} satisfies ProfileAddress})}/>)}
        </ProfileSection>
        {career && <>
          <ProfileSection label="Professional summary" icon={<FileText size={19}/>}>
            <Notes label="Summary" value={draft.summary} max={8000} onChange={summary => change({summary})}/>
          </ProfileSection>
          <ProfileSection label="Education" icon={<GraduationCap size={19}/>}>
            <RecordGroup key={editorVersion} label="Add education" singular="education entry"
              entries={draft.education_records} legacy={draft.education} onChange={education_records => change({education_records})}
              blank={{...dateDefaults, school: "", degree: "", field: "", gpa: null, grading_scale: null} satisfies ProfileEducation}
              summarize={entry => [entry.school, entry.degree].filter(Boolean).join(" · ")}
              fields={(entry, update) => <>
                <Field label="School or university" value={entry.school} onChange={school => update({school})}/>
                <Field label="Degree" value={entry.degree} onChange={degree => update({degree})}/>
                <Field label="Course or field of study" value={entry.field} onChange={field => update({field})}/>
                <NumberField label="GPA" value={entry.gpa} onChange={gpa => update({gpa})}/>
                <NumberField label="Grading scale (optional)" value={entry.grading_scale} min={0.01} onChange={grading_scale => update({grading_scale})}/>
                <Dates entry={entry} update={update} currentLabel="Currently studying"/>
              </>}/>
          </ProfileSection>
          <ProfileSection label="Professional experience" icon={<BriefcaseBusiness size={19}/>}>
            <RecordGroup key={editorVersion} label="Add experience" singular="experience entry"
              entries={draft.experience_records} legacy={draft.experience} onChange={experience_records => change({experience_records})}
              blank={{...dateDefaults, company: "", title: "", location: "", employment_type: "", description: ""} satisfies ProfileExperience}
              summarize={entry => [entry.title, entry.company].filter(Boolean).join(" · ")}
              fields={(entry, update) => <>
                <Field label="Company name" value={entry.company} onChange={company => update({company})}/>
                <Field label="Job title" value={entry.title} onChange={title => update({title})}/>
                <Field label="Location" value={entry.location} onChange={location => update({location})}/>
                <Select label="Employment type" value={entry.employment_type}
                  options={[["", "Unspecified"], ...employment, ["temporary", "Temporary"], ["volunteer", "Volunteer"], ["other", "Other"]]}
                  onChange={value => update({employment_type: value as ProfileExperience["employment_type"]})}/>
                <Dates entry={entry} update={update} currentLabel="Currently working here"/>
                <Notes label="Responsibilities and achievements" value={entry.description} onChange={description => update({description})}/>
              </>}/>
          </ProfileSection>
          <ProfileSection label="Projects" icon={<Code size={19}/>}>
            <RecordGroup key={editorVersion} label="Add project" singular="project"
              entries={draft.project_records} legacy={draft.projects} onChange={project_records => change({project_records})}
              blank={{title: "", description: ""} satisfies ProfileProject} summarize={entry => entry.title}
              fields={(entry, update) => <>
                <Field label="Project title" value={entry.title} onChange={title => update({title})}/>
                <Notes label="Description" value={entry.description} onChange={description => update({description})}/>
              </>}/>
          </ProfileSection>
          <ProfileSection label="Skills" icon={<Code size={19}/>}>
            <Notes label="Skills, separated by commas" value={skills} max={30000} onChange={value => { setSkills(value); setNotice(""); }}/>
          </ProfileSection>
          <ProfileSection label="Employment and authorization" icon={<ShieldCheck size={19}/>}>
            <Select label="Work authorization" value={draft.work_authorization}
              options={authorization.some(([value]) => value === draft.work_authorization) ? authorization :
                [...authorization, [draft.work_authorization, "Keep previously saved authorization"]]}
              onChange={work_authorization => change({work_authorization})}/>
            <Select label="Visa sponsorship required" value={draft.sponsorship_required}
              options={[["unknown", "Unspecified"], ["yes", "Yes"], ["no", "No"]]}
              onChange={value => change({sponsorship_required: value as CareerProfile["sponsorship_required"]})}/>
            <Select label="Preferred work arrangement" value={draft.work_mode}
              options={[["any", "Unspecified"], ["remote", "Remote"], ["hybrid", "Hybrid"], ["onsite", "On-site"]]}
              onChange={value => change({work_mode: value as CareerProfile["work_mode"]})}/>
            <Select label="Preferred employment type" value={draft.employment_type}
              options={[["any", "Unspecified"], ...employment]}
              onChange={value => change({employment_type: value as CareerProfile["employment_type"]})}/>
            <Field label="Salary currency (ISO code)" value={draft.salary_currency} max={3}
              onChange={value => change({salary_currency: value.toUpperCase()})}/>
            <NumberField label="Minimum salary" value={draft.salary_min} max={10000000} step="1" onChange={salary_min => change({salary_min})}/>
            <NumberField label="Maximum salary" value={draft.salary_max} max={10000000} step="1" onChange={salary_max => change({salary_max})}/>
          </ProfileSection>
          <ProfileSection label="Professional links" icon={<Link2 size={19}/>}>
            {([["linkedin_url", "LinkedIn"], ["github_url", "GitHub"], ["portfolio_url", "Portfolio"]] as const)
              .map(([key, label]) => <Field key={key} label={label} max={2000} value={draft[key]}
                type="url" onChange={value => change({[key]: value})}/>)}
          </ProfileSection>
          <ProfileSection label="Active master resume" icon={<FileText size={19}/>}>
            <div className="profile-span profile-resume">
              <span>{master ? `${master.title} · Revision ${master.revision}` : resumeStatus}</span>
              <button type="button" className="secondary-button" onClick={onOpenResumes}>Open Resume Library</button>
            </div>
          </ProfileSection>
        </>}
      </fieldset>}
    </form>
  </section>;
}
