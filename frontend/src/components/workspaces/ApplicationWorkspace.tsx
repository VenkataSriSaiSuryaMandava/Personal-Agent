"use client";

import { useState, type ReactNode } from "react";
import type { WorkspaceRecord } from "@/lib/workspaces";
import ApplicationDocuments from "./ApplicationDocuments";
import JobIntelligence from "./JobIntelligence";

const tabs = ["Overview", "Match", "Resume", "Cover Letter", "Apply"] as const;

export default function ApplicationWorkspace({
  record, busy, onBack, overview,
}: {
  record: WorkspaceRecord;
  busy: boolean;
  onBack: () => void;
  overview: ReactNode;
}) {
  const [selected, setSelected] = useState<(typeof tabs)[number]>("Overview");
  const [visited, setVisited] = useState<string[]>([]);
  const href = (() => {
    try {
      const url = new URL(record.reference);
      if (url.protocol === "https:" && !url.username && !url.password) return url.href;
    } catch { /* A manually tracked application can have no link. */ }
    return undefined;
  })();

  return <section className="career-focused-application">
    <button className="secondary-button" type="button" onClick={onBack}>Back to pipeline</button>
    <h2>{record.title}</h2>
    {record.detail && <p className="muted">{record.detail}</p>}
    <nav className="fw-actions" aria-label="Application sections">
      {tabs.map(tab => <button key={tab} type="button" className="secondary-button"
        aria-pressed={selected === tab} onClick={() => {
          setSelected(tab);
          setVisited(previous => previous.includes(tab) ? previous : [...previous, tab]);
        }}>{tab}</button>)}
    </nav>
    <div hidden={selected !== "Overview"}>{overview}</div>
    {visited.includes("Match") && <div hidden={selected !== "Match"}>
      <JobIntelligence applicationId={record.id} disabled={busy}/>
    </div>}
    {visited.includes("Resume") && <div hidden={selected !== "Resume"}>
      <ApplicationDocuments applicationId={record.id} revision={record.revision} disabled={busy} fixedKind="tailored_resume"/>
    </div>}
    {visited.includes("Cover Letter") && <div hidden={selected !== "Cover Letter"}>
      <ApplicationDocuments applicationId={record.id} revision={record.revision} disabled={busy} fixedKind="cover_letter"/>
    </div>}
    {selected === "Apply" && <div className="panel fw-record">
      <h3>Apply on the employer site</h3>
      <p>Download your reviewed documents from the Resume and Cover Letter tabs. Update the application stage after applying.</p>
      {href ? <a className="secondary-button" href={href} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Open posting</a> :
        <p>Add a posting URL in Overview.</p>}
    </div>}
  </section>;
}
