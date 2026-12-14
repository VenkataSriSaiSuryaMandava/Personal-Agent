"use client";

import { useState } from "react";
import { getResume, listResumes } from "@/lib/career";
import { getDocumentContext } from "@/lib/application-documents";
import { getJobIntelligence, type JobDetail } from "@/lib/discovery";
import type { JobIntelligenceResult } from "@/lib/matching";
import { assessEligibility, assessResume, type EligibilityResult, type ResumeAssessment } from "@/lib/resume-assessment";

import "./JobIntelligence.css";

type Props = { disabled: boolean; section?: "Compatibility" | "Company" } & ({ job: JobDetail; applicationId?: never } |
  { applicationId: string; job?: never });

export default function JobIntelligence({ job, applicationId, disabled, section = "Compatibility" }: Props) {
  const [intelligence, setIntelligence] = useState<JobIntelligenceResult | null>(null);
  const [assessment, setAssessment] = useState<ResumeAssessment | null>(null);
  const [eligibility, setEligibility] = useState<EligibilityResult[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [metricsUnavailable, setMetricsUnavailable] = useState(false);

  async function loadIntelligence(id: string) {
    setMetricsUnavailable(false);
    try {
      setIntelligence(await getJobIntelligence(id));
    } catch {
      setMetricsUnavailable(true);
    }
  }

  async function analyze() {
    setBusy(true);
    setAssessment(null);
    setIntelligence(null);
    setEligibility([]);
    setMessage("");
    setMetricsUnavailable(false);
    try {
      if (job) {
        await loadIntelligence(job.id);
      }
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

  if (section === "Company" && job) {
    const company = intelligence?.company;
    return <section className="ji-panel">
      <div className="ji-heading">
        <h3>{company?.company ?? job.company}</h3>
        <button type="button" className="secondary-button" disabled={busy || disabled}
          onClick={() => {
            setBusy(true);
            void loadIntelligence(job.id).finally(() => setBusy(false));
          }}>
          {busy ? "Loading…" : "Load company summary"}
        </button>
      </div>
      {metricsUnavailable ? <p role="status">Company summary is temporarily unavailable.</p> : company ? <>
        <p>{company.open_listings} open listings in the indexed board</p>
        <p className="muted">{company.provenance}{company.stale ? " · Cached data may be stale" : ""}</p>
      </> : intelligence && <p>No indexed company summary is available for this listing.</p>}
    </section>;
  }

  return (
    <section className="ji-panel">
      <div className="ji-heading">
        <h3>Resume compatibility</h3>
        <button type="button" className="secondary-button" disabled={disabled || busy} onClick={() => void analyze()}>
          {busy ? "Assessing…" : "Assess resume"}
        </button>
      </div>
      {message && <p role="status" className="muted">{message}</p>}
      {metricsUnavailable && <p role="status">Compatibility scores are temporarily unavailable.</p>}
      {intelligence && <>
        <div className="ji-metrics" aria-label="Compatibility scores">
          {[
            { label: "Overall Match", value: intelligence.matching.score },
            { label: "Estimated ATS Alignment", value: intelligence.resume_alignment?.score },
            { label: "Evidence Coverage", value: intelligence.matching.applicable_weight
              ? intelligence.matching.evidence_coverage : null },
          ].map(({ label, value }) => (
            <div className="ji-metric" key={label}>
              <span>{label}</span>
              <strong>{value == null ? "Insufficient evidence" : `${value}%`}</strong>
            </div>
          ))}
        </div>
        <details className="ji-details">
          <summary>Scoring and supporting evidence</summary>
          <p>Overall Match uses weighted profile evidence. Evidence Coverage is the share of applicable weight evaluated.</p>
          <p>Estimated ATS Alignment measures active-resume mentions across at least three identified required or preferred skills. Required skills count twice. This is an internal estimate.</p>
          <ul>
            {intelligence.matching.dimensions.map(dimension => (
              <li key={dimension.name} data-match-status={dimension.status}>
                <strong>{dimension.name.replaceAll("_", " ")}</strong>
                {" · "}{{
                  matched: "Evidence found", mismatch: "Confirmed mismatch",
                  unknown: "Needs review", not_applicable: "Not applicable",
                }[dimension.status]}<p>{dimension.explanation}</p>
              </li>
            ))}
            {intelligence.matching.qualifications.map(item => (
              <li key={JSON.stringify([item.skill, item.importance])}>
                <strong>{item.skill}</strong>{" · "}{item.importance}{" · "}{{
                  profile_match: "Declared in profile", resume_mention: "Mentioned in resume",
                  not_evidenced: "Needs review",
                }[item.status]}<p>{item.listing_evidence}</p>
              </li>
            ))}
          </ul>
        </details>
      </>}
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
