import type { CareerProfile } from "@/lib/career";
import { assessResume, prioritizeResumeEvidence, selectResumeExamples } from "./resume-assessment";

import { sectionPosting } from "./posting-sections";
import { documentParagraphs, documentStyles } from "./application-layout";

type DocumentKind =
  "tailored_resume" |
  "cover_letter" |
  "application_package";

type PreparationInput = {
  kind: DocumentKind;
  resumeText: string;
  profile: CareerProfile;
  role: string;
  company: string;
  requirements: string;
};

function normalize(value: string) {
  return value.trim().replace(/\s+/g, " ").toLowerCase();
}

function singleLine(value: string) {
  return value.trim().replace(/\s+/g, " ");
}

function containsPhrase(text: string, phrase: string) {
  const haystack = " " + normalize(text) + " ";
  const needle = normalize(phrase);

  if (!needle) return false;

  let offset = 0;

  while (offset < haystack.length) {
    const start = haystack.indexOf(needle, offset);

    if (start === -1) return false;

    const before = haystack[start - 1] ?? " ";
    const after = haystack[start + needle.length] ?? " ";

    if (
      !/[\p{L}\p{N}]/u.test(before) &&
      !/[\p{L}\p{N}]/u.test(after)
    ) return true;

    offset = start + needle.length;
  }

  return false;
}

export function prepareApplicationContent(
  input: PreparationInput,
): string {
  const role = singleLine(input.role);
  const company = singleLine(input.company);
  const original = input.resumeText.trim();

  if (!role || !company) {
    throw new Error("Role and company are required.");
  }

  if (!input.requirements.trim()) {
    throw new Error("Add the job description or its key requirements before generating a draft.");
  }

  if (!original) {
    throw new Error(
      "The active resume has no extracted text. Review it first.",
    );
  }

  const profile = input.profile;

  // Only use skills explicitly present in both
  // the profile and the active master resume.
  const supportedSkills = [
    ...new Set(
      profile.skills
        .map(singleLine)
        .filter(skill =>
          skill &&
          containsPhrase(original, skill) &&
          containsPhrase(input.requirements, skill)
        ),
    ),
  ].slice(0, 15);

  const ordered = prioritizeResumeEvidence(original, input.requirements);
  const examples = selectResumeExamples(original, input.requirements);
  const posting = sectionPosting(input.requirements);
  const postingEvidence = [...(posting.required ?? []), ...(posting.preferred ?? []), ...(posting.responsibilities ?? [])].join("\n") || input.requirements;
  const relevantTerms = [
    "Python", "SQL", "JavaScript", "TypeScript", "React", "Node.js", "Java", "C++",
    "Rust", "PyTorch", "TensorFlow", "PostgreSQL", "Kubernetes", "Docker",
    "FastAPI", "AWS", "machine learning", "signal processing", "distributed systems",
  ];
  // Require both posting and non-negated resume evidence for every highlighted skill.
  const evidenceLines = original.split(/\r?\n/).filter(line =>
    !/\b(?:no|without|lack(?:ing|s)?)\s+(?:\w+\s+){0,3}(?:experience|knowledge|proficiency)|\bnot\b/i.test(line),
  );
  const relevantSkills = [...supportedSkills, ...relevantTerms]
    .filter((skill, index, skills) => skills.findIndex(value => normalize(value) === normalize(skill)) === index)
    .filter(skill => containsPhrase(postingEvidence, skill) && evidenceLines.some(line => containsPhrase(line, skill)))
    .slice(0, 8);
  const heading = /^(?:experience|work experience|professional experience|employment history|projects|research|education|skills|technical skills):?\s*$/im.exec(ordered);
  const highlights = relevantSkills.length ? "Role-relevant skills\n" + relevantSkills.join(" · ") : "";
  const resume = !highlights ? ordered : heading && heading.index > 0
    ? ordered.slice(0, heading.index).trimEnd() + "\n\n" + highlights + "\n\n" + ordered.slice(heading.index)
    : ordered + "\n\n" + highlights;
  if (input.kind === "tailored_resume" && resume === original && !examples.length &&
      !assessResume(original, input.requirements)?.strengths.length) {
    throw new Error("No relevant resume evidence was found for this posting. Check the job details or write a tailored version in the editor.");
  }

  const firstLine = original.split(/\r?\n/, 1)[0].trim();
  const possibleName = /^[\p{Lu}][\p{L}'.’-]+(?:\s+[\p{Lu}][\p{L}'.’-]+){1,3}$/u.test(firstLine) &&
    !/\b(?:resume|curriculum|vitae|engineer|developer|scientist|manager|graduate|student|designer|consultant)\b/i.test(firstLine)
    ? firstLine : "";
  const name = singleLine(profile.full_name) || possibleName;
  const exampleSentences = [...new Set(examples.map(example =>
    example.split(/(?<=[.!?])\s+(?=[A-Z][a-z])/)[0].replace(/[.!?]$/, ""),
  ))].slice(0, 2);
  const prose = exampleSentences.map(example =>
    `I ${example.charAt(0).toLowerCase()}${example.slice(1)}.`);
  if (input.kind !== "tailored_resume" && !prose.length && !relevantSkills.length) {
    throw new Error("No role-specific example was found in the active resume. Add a relevant project or skill to your master, or write the letter in the editor.");
  }
  const focus = posting.responsibilities?.find(line =>
    /^(?:build|develop|design|create|maintain|implement|research|perform|lead|support|analyze|evaluate|deliver)\b/i.test(line) &&
    line.length <= 130 && !/[!?]/.test(line),
  );
  const letter = [
    "Dear Hiring Team,",
    "",
    `I am applying for the ${role} position at ${company}.`,
    "",
    ...(focus ? [`I am particularly interested in the opportunity to ${focus.charAt(0).toLowerCase()}${focus.slice(1).replace(/[.]$/, "")}.`, ""] : []),
    ...(prose.length ? [prose.join(" "), ""] : [`My resume documents work with ${relevantSkills.join(", ")}.`, ""]),
    `I would welcome a conversation about how that experience could support the ${role} team.`,
    "",
    "Thank you for your consideration.",
    "",
    "Sincerely,",
    ...(name ? [name] : []),
  ].join("\n");

  const packageContent = [
    "APPLICATION PACKAGE",
    "",
    `Position: ${role}`,
    `Company: ${company}`,
    "",
    "COVER LETTER",
    "",
    letter,
    "",
    "RESUME",
    "",
    resume,
  ].join("\n");

  const result =
    input.kind === "tailored_resume"
      ? resume
      : input.kind === "cover_letter"
        ? letter
        : packageContent;

  if (result.length > 100000) {
    throw new Error(
      "Prepared document exceeds the storage limit.",
    );
  }

  return result;
}

export function printApplicationDocument(
  title: string,
  content: string,
) {
  // Use DOM text nodes. Never interpret resume
  // or application content as HTML or JavaScript.
  const preview = window.open(
    "",
    "_blank",
    "width=850,height=1000",
  );

  if (!preview) {
    throw new Error("Allow the print preview popup.");
  }

  preview.opener = null;

  const doc = preview.document;

  doc.title = title;

  const style = doc.createElement("style");
  style.textContent = documentStyles + `
    @page { size: letter; margin: .75in; }
    body { margin: 0; background: #eee; }
    .application-paper { max-width: 7in; margin: 16px auto; padding: .75in; }
    button { display: block; margin: 16px auto; padding: 9px 16px; }
    @media print {
      body { background: #fff; }
      .application-paper { margin: 0; padding: 0; max-width: none; }
      button { display: none; }
    }
  `;
  doc.head.appendChild(style);

  const button = doc.createElement("button");
  button.type = "button";
  button.textContent = "Print / Save as PDF";

  button.addEventListener(
    "click",
    () => preview.print(),
  );

  const body = doc.createElement("main");
  body.className = "application-paper";
  body.append(...documentParagraphs(content).map(line => {
    const paragraph = doc.createElement("p");
    paragraph.className = line.style;
    paragraph.textContent = line.text;
    return paragraph;
  }));
  doc.body.replaceChildren(button, body);
}

export function resumeEditingNotes(resume: string, posting: string): string[] {
  const match = assessResume(resume, posting);
  if (!match) return [];
  return [
    ...match.strengths.filter(item => item.evidence.length).slice(0, 2).map(item =>
      `Keep the evidence for “${item.requirement}” near the top of its current section: ${item.evidence[0]}`),
    ...match.gaps.filter(item => item.importance === "required").slice(0, 2).map(item =>
      `If your experience supports “${item.requirement}”, add a specific project, outcome or duration you can verify.`),
  ];
}
