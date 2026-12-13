import type { JobDetail, PublicAnalysisAttempt } from "@/lib/discovery";

const STATUS: Record<string, string> = {
  verified: "Source text organized by Gemini",
  validation_failed: "AI output did not pass evidence validation. Original posting retained.",
  ai_unavailable: "Gemini analysis unavailable. Original posting retained.",
  source_unavailable: "Public evidence could not be retrieved for AI analysis.",
  source_mismatch: "The retrieved evidence could not be linked to this posting.",
  input_limit: "The complete evidence exceeded the AI analysis limit. Original posting retained.",
  not_eligible: "AI analysis is available for retrieved public postings.",
};

import { sectionPosting, postingFragments, isPostingBoilerplate, isEligibility } from "@/lib/posting-sections";

const SECTIONS = [
  ["overview", "Role overview"],
  ["responsibilities", "Responsibilities"],
  ["required", "Required qualifications"],
  ["preferred", "Preferred qualifications"],
  ["compensation", "Compensation"],
  ["benefits", "Benefits"],
  ["eligibility", "Eligibility"],
] as const;
const FIELDS = [
  ["identifier", "Posting ID"],
  ["seniority", "Seniority"],
  ["compensation", "Published compensation"],
  ["valid_through", "Application deadline"],
  ["application_url", "Published application URL"],
] as const;

export default function PublicJobEvidence({ job, attempt }: { job: JobDetail; attempt?: PublicAnalysisAttempt }) {
  const data = job.intelligence;
  const parsed = sectionPosting(job.description);
  const publicCategories = {
    overview: ["overview"], responsibilities: ["responsibilities"],
    required: ["required_qualifications"], preferred: ["preferred_qualifications"],
    compensation: ["compensation"], benefits: ["benefits"], eligibility: ["authorization_and_sponsorship"],
  };
  const organized = data?.status === "verified" && data.format_version === "public-job-clauses-v4" && data.source.description === job.description ? data.sections : [];
  const status = attempt?.status ?? data?.status ?? "";
  return (
    <section className="career-description-section">
      {SECTIONS.map(([key, label]) => {
        const lines = parsed[key] ?? organized.filter(item =>
          publicCategories[key].includes(item.category),
        ).flatMap(item => postingFragments(item.text)).filter(line =>
          !isPostingBoilerplate(line) && (key === "eligibility" ? isEligibility(line) : !isEligibility(line)),
        );
        if (!lines.length) return null;
        return <section key={key}>
          <h4>{label}</h4>
          {key === "overview" ? <p className="discover-description">{lines.slice(0, 3).join(" ")}</p> :
            <ul>{lines.map((line, index) => <li key={index}>{line.replace(/^[-*•]\s+/, "")}</li>)}</ul>}
        </section>;
      })}
      {data?.source.compensation && !parsed.compensation && !organized.some(item => item.category === "compensation") &&
        <p>Published compensation · {data.source.compensation}</p>}
      <details className="ji-details">
        <summary>Original posting and source details</summary>
        <p className="discover-description">{job.description || "No description supplied."}</p>
        {status && <p className="muted">{data?.format_version !== "public-job-clauses-v4" && status === "verified" ? "Previous classification superseded. Showing local extraction." : STATUS[status] ?? "Public evidence unavailable."}</p>}
        {data && <>
          <p className="muted">Retrieved from {data.source_url} · {new Date(data.retrieved_at * 1000).toLocaleString()}</p>
          <dl className="discover-posting-metadata">
            {FIELDS.filter(([key]) => data.source[key]).map(([key, label]) => (
              <div key={key}><dt>{label}</dt><dd>{data.source[key]}</dd></div>
            ))}
          </dl>
          {data.source.description !== job.description && <details>
            <summary>Retrieved webpage text</summary>
            <p className="discover-description">{data.source.description}</p>
          </details>}
        </>}
      </details>
    </section>
  );
}
