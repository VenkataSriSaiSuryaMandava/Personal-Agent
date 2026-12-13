"use client";

import { useState, useRef } from "react";
import { listResumes } from "@/lib/career";
import { workspaceFetch } from "@/lib/session-client";

type Review = {
  challenge: string; digest: string; expires_at: number; model: string;
  resume_id: string; job_id: string; resume_revision: number; job_revision: number;
  prompt: string; instructions: string; response_schema: object;
  privacy_notice: string; transmission_enabled: boolean;
};
type Evidence = { requirement: string; evidence: string; status: string };
const hex = /^[a-f0-9]{64}$/;

async function post(path: "preview" | "execute", body: object) {
  const response = await workspaceFetch(`/api/agent/career/candidate-ai/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`Candidate review unavailable (${response.status}). Check Owner session and AI settings.`);
  return await response.json();
}

export default function CandidateReview({ jobId, disabled }: { jobId: string; disabled: boolean }) {
  const [review, setReview] = useState<Review | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [items, setItems] = useState<Evidence[]>([]);
  const lock = useRef(false);
  async function preview() {
    if (lock.current || disabled) return;
    lock.current = true; setBusy(true); setApproved(false); setReview(null); setItems([]); setMessage("");
    try {
      const master = (await listResumes()).find(resume => resume.is_active === 1);
      if (!master) throw new Error("Activate a master resume first.");
      const r = await post("preview", { resume_id: master.id, job_id: jobId });
      if (!r || typeof r.challenge !== "string" || !hex.test(r.challenge) || typeof r.digest !== "string" || !hex.test(r.digest)
        || r.resume_id !== master.id || r.job_id !== jobId || r.resume_revision !== master.revision
        || typeof r.expires_at !== "number" || r.expires_at <= Date.now()/1000 || typeof r.prompt !== "string"
        || typeof r.instructions !== "string" || !r.response_schema || typeof r.response_schema !== "object"
        || typeof r.model !== "string" || typeof r.privacy_notice !== "string" || typeof r.transmission_enabled !== "boolean") {
        throw new Error("Invalid review or changed evidence. Review again.");
      }
      setReview(r);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Review unavailable."); }
    finally { lock.current = false; setBusy(false); }
  }
  async function execute() {
    if (lock.current || disabled || !review || !approved || !review.transmission_enabled) return;
    if (review.expires_at <= Date.now()/1000) { setReview(null); setApproved(false); setMessage("Review expired. Preview again."); return; }
    lock.current = true; setBusy(true); setApproved(false); setReview(null); setMessage("");
    try {
      const result = await post("execute", { challenge: review.challenge, digest: review.digest, approved: true });
      if (result?.digest !== review.digest || result?.job_id !== jobId || result?.resume_id !== review.resume_id
        || result?.status !== "unverified_ai_assessment" || !Array.isArray(result?.assessment?.items)
        || result.assessment.items.length > 100 || !result.assessment.items.every((i: Evidence) => i && typeof i.requirement === "string" && typeof i.evidence === "string" && ["matched", "partial", "missing", "conflict", "not_assessable"].includes(i.status))) throw new Error("Invalid assessment response.");
      setItems(result.assessment.items);
      setMessage("AI evidence review — not a hiring decision or verified eligibility result.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Assessment unavailable. Preview again."); }
    finally { lock.current = false; setBusy(false); }
  }
  return <section className="ji-panel" aria-label="Optional AI evidence review">
    <h3>Optional Gemini evidence review</h3>
    <p className="muted">Local assessment remains available without sending your resume. Preview the exact selected content before deciding whether to share it.</p>
    <button type="button" className="secondary-button" disabled={disabled || busy} onClick={() => void preview()}>Preview selected data</button>
    {message && <p role="status">{message}</p>}
    {review && <div>
      <p>{review.privacy_notice}</p>
      <p>Model: {review.model} · Resume revision {review.resume_revision} · expires {new Date(review.expires_at*1000).toLocaleTimeString()}</p>
      <h4>Exact prompt</h4><pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: 320, overflow: "auto" }}>{review.prompt}</pre>
      <details><summary>Provider instructions and response schema</summary><pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{review.instructions}{"\n"}{JSON.stringify(review.response_schema, null, 2)}</pre></details>
      {!review.transmission_enabled ? <p role="status">Transmission disabled pending provider terms review.</p> : <label><input type="checkbox" checked={approved} disabled={busy} onChange={e => setApproved(e.target.checked)}/> I approve sending this exact reviewed content to Gemini once.</label>}
      <div className="fw-actions"><button type="button" className="secondary-button" disabled={disabled || busy || !approved || !review.transmission_enabled} onClick={() => void execute()}>Send approved request</button>
      <button type="button" className="secondary-button" disabled={busy} onClick={() => { setReview(null); setApproved(false); }}>Discard review</button></div>
    </div>}
    {items.length > 0 && <ul>{items.map((item, index) => <li key={index}><strong>{item.status}: {item.requirement}</strong>{item.evidence && <blockquote>{item.evidence}</blockquote>}</li>)}</ul>}
  </section>;
}
