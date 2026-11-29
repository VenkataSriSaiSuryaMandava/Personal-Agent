import type { CareerProfile } from "@/lib/career";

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

  // Preserve original experience, education,
  // dates and qualifications without rewriting them.
  const resume = [
    original,
    ...(supportedSkills.length
      ? [
          "",
          "RELEVANT SKILLS",
          supportedSkills.join(" | "),
        ]
      : []),
  ].join("\n");

  const letter = [
    "Dear Hiring Team,",
    "",
    `I am writing to express my interest in the ${role} position at ${company}.`,
    "",
    ...(supportedSkills.length
      ? [
          "My resume includes experience or skills related to the following requirements: " +
          supportedSkills.join(", ") + ".",
          "",
        ]
      : []),
    `I would welcome the opportunity to discuss my background and how it may align with your team's needs.`,
    "",
    "Thank you for considering my application.",
    "",
    "Sincerely,",
    singleLine(profile.full_name) || "[Your name]",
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

  style.textContent = `
    @page {
      size: A4;
      margin: 19mm;
    }

    body {
      margin: 24px auto;
      max-width: 760px;
      padding: 0 24px;
      color: #111;
      background: #fff;
      font: 11pt/1.5 Arial, sans-serif;
    }

    pre {
      margin: 0;
      font: inherit;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
    }

    button {
      margin: 0 0 20px;
      padding: 10px 18px;
      cursor: pointer;
    }

    @media print {
      body {
        margin: 0;
        padding: 0;
        max-width: none;
      }

      button {
        display: none;
      }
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

  const body = doc.createElement("pre");
  body.textContent = content;

  doc.body.replaceChildren(button, body);
}
