"use client";

import { useState } from "react";
import { getResume, listResumes } from "@/lib/career";
import { getDocumentContext } from "@/lib/application-documents";
import type { JobDetail } from "@/lib/discovery";
import { assessEligibility, assessResume, type EligibilityResult, type ResumeAssessment } from "@/lib/resume-assessment";

import "./JobIntelligence.css";

type Props = { disabled: boolean } & ({ job: JobDetail; applicationId?: never } |
  { applicationId: string; job?: never });

export default function JobIntelligence({ job, applicationId, disabled }: Props) {
  const [assessment, setAssessment] = useState<ResumeAssessment | null>(null);
  const [eligibility, setEligibility] = useState<EligibilityResult[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function analyze() {
    setBusy(true);
    setAssessment(null);
    setEligibility([]);
    setMessage("");
    try {
      const context = applicationId ? await getDocumentContext(applicationId) : null;
      const description = (job?.assessment_description ?? job?.description ?? context?.job.description) || "";
      if (!description.trim()) throw new Error("Add a posting description in Discover to assess this role.");
      const master = context ? context.master_resume : (await listResumes()).find(resume => resume.is_active === 1);
      if (!master) throw new Error("Activate a master resume in Resume Library.");
      const resume = await getResume(master.id);
      if (resume.is_active !== 1 || resume.revision !== master.revision) {
        throw new Error("The active resume changed. Run the assessment again.");
      }
      if (!resume.extracted_text.trim()) throw new Error("The active resume has no extracted text.");
      setEligibility(assessEligibility(resume.extracted_text, description));
      const result = assessResume(resume.extracted_text, description);
      setAssessment(result);
      setMessage(result ? `Assessed ${resume.title} · revision ${resume.revision}` : "No scorable qualifications found.");
    } catch (failure) {
      setMessage(failure instanceof Error ? failure.message : "Assessment unavailable.");
    } finally {
      setBusy(false);
    }
  }

  const isTechnical = (requirement: string) => !eligibility.some(item => item.requirement === requirement);
  const strengths = assessment?.strengths.filter(item => isTechnical(item.requirement)) ?? [];
  const gaps = assessment?.gaps.filter(item => isTechnical(item.requirement)) ?? [];
  const requiredGaps = gaps.filter(item => item.importance === "required");
  const preferredGaps = gaps.filter(item => item.importance === "preferred");
  const lowConfidence = (assessment?.technicalCriteriaCount ?? 0) < 3;

  return (
    <section className="ji-panel">
      <div className="ji-heading">
        <h3>Resume compatibility</h3>
        <button type="button" className="secondary-button" disabled={disabled || busy} onClick={() => void analyze()}>
          {busy ? "Assessing…" : "Assess resume"}
        </button>
      </div>
      {message && <p role="status" className="muted">{message}</p>}
      {assessment && <>
        {assessment.technicalCriteriaCount === 0
          ? <p>Technical alignment unavailable from the extracted requirements.</p>
          : <p className="ji-summary"><strong>{strengths.length} supported</strong> · {requiredGaps.length} required to review
              {preferredGaps.length > 0 && <> · {preferredGaps.length} preferred to review</>}</p>}
        {lowConfidence && assessment.technicalCriteriaCount > 0 && (
          <p className="muted">Only a few requirements could be assessed. Check the original posting before drawing a conclusion.</p>
        )}
        {strengths.length > 0 && <section className="ji-evidence-group">
          <h4>Supported by your resume</h4>
          <ul>{strengths.slice(0, 3).map(item => <li key={item.requirement}>
            <strong>{item.requirement}</strong>
            <blockquote>{item.evidence[0]}</blockquote>
          </li>)}</ul>
        </section>}
        {requiredGaps.length > 0 && <section className="ji-evidence-group">
          <h4>Required qualifications to review</h4>
          <ul>{requiredGaps.slice(0, 3).map(item => <li key={item.requirement}>
            <strong>{item.requirement}</strong><span>{item.status}</span>
          </li>)}</ul>
        </section>}
        {preferredGaps.length > 0 && <details className="ji-details">
          <summary>Preferred qualifications to review ({preferredGaps.length})</summary>
          <ul>{preferredGaps.map(item => <li key={item.requirement}>{item.requirement} · {item.status}</li>)}</ul>
        </details>}
        <details className="ji-details">
          <summary>Complete assessment</summary>
          <p>Local evidence review across {assessment.technicalCriteriaCount} technical criteria. Eligibility is evaluated separately.</p>
          <ul>
            {strengths.map(item => <li key={item.requirement}>{item.requirement}<ul>{item.evidence.map((line, index) => <li key={index}>{line}</li>)}</ul></li>)}
            {requiredGaps.map(item => <li key={item.requirement}>{item.requirement} · {item.status}</li>)}
          </ul>
        </details>
      </>}
      {eligibility.length > 0 && <section aria-label="Eligibility">
        <h4>Eligibility</h4>
        <ul>{eligibility.map(item => <li key={item.requirement}>
          <strong>{item.status}</strong> · {item.requirement}
          {item.evidence && <p className="muted">{item.evidence}</p>}
        </li>)}</ul>
      </section>}
    </section>
  );
}
