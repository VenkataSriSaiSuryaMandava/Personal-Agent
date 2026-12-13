export type PostingSection = "overview" | "responsibilities" | "required" | "preferred" |
  "compensation" | "benefits" | "eligibility" | "other";

const headings: [PostingSection, RegExp][] = [
  ["required", /^(?:(?:minimum|basic|required)\s+)?(?:qualifications|requirements|skills|education|experience)(?:\s+and\s+experience)?$|^what (?:you(?:'ll| will) (?:need|bring)|we(?:'re| are) looking for)$/i],
  ["preferred", /^(?:(?:preferred|desired|additional|bonus)\s+(?:qualifications|requirements|skills|education|experience)|nice to have)$/i],
  ["responsibilities", /^(?:(?:key |job )*responsibilities|duties|what you(?:'ll| will) do)$/i],
  ["overview", /^(?:overview|about the (?:role|job)|job (?:description|summary)|description)$/i],
  ["compensation", /^(?:compensation|salary|pay)(?: range)?$/i],
  ["eligibility", /^(?:eligibility|work authori[sz]ation|visa sponsorship)$/i],
  ["benefits", /^(?:benefits|compensation and benefits|benefits and compensation)$/i],
  ["other", /^(?:equal (?:employment )?opportunity|accommodations?|how to apply|application instructions|about us|what we offer|our culture|legal(?: notices?)?|inclusion|diversity(?: and inclusion)?)\b/i],
];

export function postingHeading(text: string): PostingSection | undefined {
  const label = text.trim().replace(/^#+\s*/, "").replace(/:$/, "").trim();
  if (label.length > 75) return undefined;
  return headings.find(([, pattern]) => pattern.test(label))?.[0];
}

export function isPostingBoilerplate(text: string): boolean {
  return /\b(?:equal (?:employment )?opportunity employer|reasonable accommodations?|protected (?:status|characteristic|by law)|without regard to|affirmative action|background check disclosure|privacy notice|apply (?:online|now|by clicking)|submit your (?:application|resume|résumé)|inclusive (?:culture|workplace|environment)|comprehensive benefits|paid time off|health (?:insurance|benefits)|401\(k\))\b/i.test(text);
}

export function isEligibility(text: string): boolean {
  if (/\b(?:or equivalent|or (?:an? )?(?:\d+\+? years?|equivalent experience))\b/i.test(text)) return false;
  if (/\b(?:return to (?:the |your )?(?:degree|academic|university|school)|(?:enrolled|enrollment) in|(?:must|minimum|required).{0,30}(?:professional licen[cs]e|licen[cs]e to practice)|(?:bachelor|master|doctorate|ph\.?d)\b.{0,45}\b(?:degree|program)|(?:bachelor|master)(?:'s)? degree)\b/i.test(text)) return !/\bpreferred\b/i.test(text);

  return /\b(?:work authori[sz]ation|authori[sz]ed to work|eligib(?:le|ility) to work|right to work|visa sponsorship|sponsorship (?:is|will|available|provided|required)|(?:cannot|do not|unable to|will not) sponsor|citizenship|(?:must be|only) (?:a )?(?:U\.?S\.? |American )?citizens?|security clearance|export control)\b/i.test(text);
}

// Break only at recognizable independent clauses. Conjunctions and explicit
// alternatives stay inside the same criterion.
const inlineHeading = /\b((?:minimum|basic|required|preferred|desired|bonus|additional) (?:qualifications|requirements|skills|education|experience)|(?:key )?responsibilities|how to apply|what we offer|benefits|compensation|about the role|nice to have):\s*/gi;
const clauseStart = /(?<!\band)(?<!\bor)\s+(?=(?:Currently (?:enrolled|has)|Must (?:obtain|have|be)|Intent to return|Intend to return|Experience (?:with|in|conducting|collaborating|developing|building|working)|Demonstrated (?:research|ability|experience|record|software development experience)|Software development experience|Familiarity with|Proven track record|Prior research or project experience|Equal (?:employment )?opportunity employer)\b)/g;

export function isQualitativeRequirement(text: string) {
  return /^(?:(?:Ideal )?Candidates? should|Ability to)\b/i.test(text) &&
    /\b(?:quickly understand|think critically|work independently)\b/i.test(text);
}

export function postingFragments(description: string): string[] {
  return description.replace(inlineHeading, "\n$1:\n")
    .split(/\r?\n+|[•▪●]|;\s+|(?<=[.!?])\s+(?=[A-Z][a-z])/)
    .flatMap(fragment => fragment.split(clauseStart))
    .map(fragment => fragment.trim().replace(/^(?:[-*–]|\d+[.)])\s+/, ""))
    .filter(Boolean);
}

export function sectionPosting(description: string) {
  const sections: Partial<Record<PostingSection, string[]>> = {};
  const seen = new Map<string, PostingSection>();
  let section: PostingSection = "overview";
  for (const content of postingFragments(description)) {
    const heading = postingHeading(content);
    if (heading) {
      section = heading;
      continue;
    }
    if (section === "other" || isPostingBoilerplate(content)) continue;
    const category = section !== "preferred" && isEligibility(content) ? "eligibility" : section;
    const key = content.toLowerCase().replace(/[.!?]+$/, "").replace(/\s+/g, " ");
    const previous = seen.get(key);
    if (previous) {
      if (!(previous === "preferred" && category === "required")) continue;
      sections.preferred = sections.preferred?.filter(item =>
        item.toLowerCase().replace(/[.!?]+$/, "").replace(/\s+/g, " ") !== key);
    }
    seen.set(key, category);
    (sections[category] ??= []).push(content);
  }
  return sections;
}
