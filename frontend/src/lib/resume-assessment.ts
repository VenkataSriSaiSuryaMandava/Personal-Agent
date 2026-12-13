import { isEligibility, isPostingBoilerplate, postingHeading, postingFragments, sectionPosting, isQualitativeRequirement } from "./posting-sections";

const stopWords = new Set(
  ("a an and are as at be by for from in is of on or our the to with you your " +
    "ability able experience knowledge familiarity strong excellent skills " +
    "demonstrated proven proficiency required preferred minimum must have will " +
    "years year using working work equivalent degree at least more than " +
    "professional industry relevant background related field higher should quickly understand identify behind current result candidates reasons").split(" "),
);

function normalize(text: string) {
  return text.normalize("NFKC").replace(/’/g, "'").toLowerCase()
    .replace(/\b(?:b\.?s\.?c\.?|b\.?s\.?|b\.?a\.?)\s+(?=in\b)/g, "bachelor's degree ")
    .replace(/\b(?:m\.?s\.?c\.?|m\.?s\.?|m\.?a\.?)\s+(?=in\b)/g, "master's degree ")
    .replace(/\b(?:postgres|postgresql)\b/g, "postgresql")
    .replace(/\b(?:k8s|kubernetes)\b/g, "kubernetes")
    .replace(/\b(?:js|javascript)\b/g, "javascript")
    .replace(/\b(?:pytorch|torch)\b/g, "pytorch")
    .replace(/\b(?:tensorflow|tf)\b/g, "tensorflow");
}

function terms(text: string) {
  return [...new Set(
    (normalize(text).match(/[\p{L}\p{N}]+(?:[.’'+#/-][\p{L}\p{N}]+|[+#])*/gu) ?? [])
      .filter(term => !stopWords.has(term) && !/^\d+$/.test(term)),
  )];
}

type Criterion = {
  text: string;
  terms: string[];
  qualifications: string[];
  options: string[];
  companionSkills: string[];
  paths: string[][];
  weight: number;
};

const qualificationPattern = /\b(?:\d+\s*\+?\s*years?|(?:bachelor|master)(?:['’]s)?(?:\s+degree)?|ph\.?d\.?|doctorate|security clearance|work authori[sz]ation)\b/gu;
const degreeStart = /^(?:bachelor|master|ph\.?d|doctorate)/;

function qualificationPaths(text: string): string[][] {
  const normalized = normalize(text).replace(/\(\s*(\d+\s*\+?\s*years?[^)]*)\)/g, " $1");
  const sharedMinimum = /^(\d+\s*\+?\s*years?\s+(?:(?:of experience)\s+)?(?:in|with)\s+)([a-z0-9+#.-]+(?:\s+or\s+[a-z0-9+#.-]+)+)[.!]?$/.exec(normalized);
  if (sharedMinimum) {
    return sharedMinimum[2].split(/\s+or\s+/).map(skill => [sharedMinimum[1] + skill]);
  }
  const paths = normalized.split(/\s*[,;]?\s+or\s+(?=(?:an?\s+)?(?:bachelor|master|ph\.?d|doctorate|\d+\s*\+?\s*years?\b)|equivalent\b)/);
  const clauses = paths.map(path => path.split(/\s+(?:and|plus|with)\s+(?=\d+\s*\+?\s*years?\b)/));
  const structured = paths.length > 1 || clauses[0].length > 1;
  return structured && paths.some(path => path.match(qualificationPattern)) ? clauses : [];
}

function criteria(posting: string): Criterion[] {
  let section: "required" | "preferred" | "other" | null = null;
  const lines: Criterion[] = [];
  const fallback: Criterion[] = [];
  let hasPostingSections = false;
  const seen = new Map<string, Criterion>();

  for (const fragment of postingFragments(posting)) {
    const text = fragment.trim().replace(/^(?:[-*–]|\d+[.)])\s+/, "");
    if (!text) continue;

    const heading = postingHeading(text);
    if (heading) {
      section = heading === "required" || heading === "preferred" ? heading : "other";
      hasPostingSections = true;
      continue;
    }
    if (section === "other" || isPostingBoilerplate(text) ||
        (isEligibility(text) && !/\b(?:bachelor|master|doctorate|ph\.?d)\b/i.test(text)) ||
        isQualitativeRequirement(text)) continue;

    const preferred = section === "preferred" || /\b(?:preferred|desirable|nice to have|a plus)\b/i.test(text);
    const explicit = section !== null ||
      /\b(?:must|minimum|required|experience (?:with|in)|proficien(?:t|cy)|degree|certification)\b/i.test(text) ||
      /\b\d+\s*\+?\s*years?\b/i.test(text) || preferred;
    const qualifications = [...normalize(text).matchAll(qualificationPattern)]
      .map(match => match[0]);
    const words = terms(normalize(text).replace(qualificationPattern, " ")).slice(0, 35);
    const key = normalize(text).replace(/^(?:must have|experience with|knowledge of|proficiency in)\s+/, "").replace(/[.!?]+$/, "");
    if ((!words.length && !qualifications.length) || text.length > 600) continue;

    // Treat compact skill lists as alternatives. Keep compound requirements
    // with conjunctions in manual review to avoid crediting only half a clause.
    const skillPhrase = normalize(text)
      .replace(/^(?:knowledge of|proficiency in|experience (?:with|in))\s+/, "")
      .replace(/^(?:programming languages?|(?:deep learning|machine learning) frameworks?) such as\s+/, "")
      .replace(/[.!?]+$/, "");
    const grouped = /^\(([^()]+)\)\s+and\s+([^()]+)$/.exec(skillPhrase);
    const branches = (grouped?.[1] ?? skillPhrase)
      .split(/\s*,\s*(?:or\s+)?|\s+or\s+/).filter(branch => branch && !/^other (?:related |similar )?(?:language|framework)s?$/.test(branch));
    const options = !qualifications.length && /\bor\b/i.test(text) &&
      branches.every(branch => /^[\p{L}\p{N}+#./-]+$/u.test(branch))
      ? branches.flatMap(branch => branch.includes("/") ? [branch, ...branch.split("/")] : [branch])
      : [];
    const criterion = {
      text, terms: words, qualifications, options,
      companionSkills: options.length && grouped ? terms(grouped[2]) : [],
      paths: qualificationPaths(text), weight: preferred ? 1 : 2,
    };
    const previous = seen.get(key);
    if (previous) {
      if (criterion.weight > previous.weight) Object.assign(previous, criterion);
      continue;
    }
    seen.set(key, criterion);
    (explicit ? lines : fallback).push(criterion);
  }

  const standalone = fallback.filter(item => item.terms.length === 1 && item.text.trim().length <= 30);
  return (lines.length || hasPostingSections ? lines : standalone).slice(0, 40);
}

function qualificationKey(value: string) {
  return normalize(value).replace(/['’]s\b|\s+degree$|[\s.+]/g, "");
}

function supportsQualification(value: string, words: string[], resumeLines: string[], higherDegree = false) {
  const minimum = /^(\d+)\s*\+?\s*years?/.exec(value);
  return resumeLines.some(line => {
    // Dates alone do not establish how long a skill was used.
    if (minimum) {
      return line.split(/,?\s+and\s+(?=\d+\s*\+?\s*years?\b)|,\s*(?=\d+\s*\+?\s*years?\b)/)
        .some(clause => {
          const duration = /\b(\d+)\s*\+?\s*years?\b/.exec(clause);
          const evidence = new Set(terms(clause));
          return duration !== null && Number(duration[1]) >= Number(minimum[1]) &&
            words.every(word => evidence.has(word));
        });
    }
    return [...line.matchAll(qualificationPattern)].some(match => {
      const actual = qualificationKey(match[0]);
      const requested = qualificationKey(value);
      const levels = ["bachelor", "master", "phd"];
      const level = (degree: string) => levels.indexOf(degree === "doctorate" ? "phd" : degree);
      const equivalent = actual === requested ||
        (higherDegree && level(requested) >= 0 && level(actual) >= level(requested));
      return equivalent && (!degreeStart.test(value) || words.every(word => terms(line).includes(word)));
    });
  });
}

function supportsPath(clauses: string[], resumeLines: string[]) {
  return clauses.every(clause => {
    const requirements = [...clause.matchAll(qualificationPattern)].map(match => match[0]);
    // Unspecified equivalency needs a reviewer rather than a guessed threshold.
    if (!requirements.length) return false;
    const words = terms(clause.replace(qualificationPattern, " ")
      .replace(/\b(?:or higher|or (?:a )?related field|of experience|experience|minimum)\b/g, " "));
    return requirements.every(value =>
      supportsQualification(value, words, resumeLines, /\bor higher\b/.test(clause)));
  });
}

export type ResumeAssessment = {
  estimate: number;
  coverage: number;
  criteriaCount: number;
  technicalCriteriaCount: number;
  gaps: { requirement: string; missing: string[]; importance: "required" | "preferred"; status: "partially matched" | "missing evidence" | "confirmed incompatibility" }[];
  strengths: { requirement: string; evidence: string[] }[];
  eligibility: EligibilityResult[];
};

export type EligibilityResult = {
  requirement: string;
  status: "matched" | "missing evidence" | "confirmed incompatibility" | "not assessable";
  evidence?: string;
};

export function assessEligibility(resume: string, posting: string): EligibilityResult[] {
  const evidence = resume.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  return (sectionPosting(posting).eligibility ?? []).map(requirement => {
    if (/work authori[sz]ation|authori[sz]ed to work|sponsorship/i.test(requirement)) {
      const conflict = evidence.find(line => /^(?:not authori[sz]ed to work|no (?:current )?work authori[sz]ation)\b/i.test(line));
      if (conflict && !/obtain|by (?:the )?start|eligible to obtain/i.test(requirement)) {
        return { requirement, status: "confirmed incompatibility", evidence: conflict };
      }
      return { requirement, status: "not assessable" };
    }
    const enrolled = /enrolled|enrollment|in the process of obtaining/i.test(requirement);
    const permitsCompleted = /currently has or/i.test(requirement);
    const degree = /ph\.?d|doctorate/i.test(requirement) ? /ph\.?d|doctorate/i :
      /master/i.test(requirement) ? /master/i : /bachelor/i.test(requirement) ? /bachelor/i : null;
    if (!degree || /return to/i.test(requirement)) return { requirement, status: "not assessable" };
    const match = evidence.find(line => degree.test(line) && !/\b(?:not|no longer)\b/i.test(line) && (enrolled && !permitsCompleted
      ? /candidate|enrolled|pursuing|in progress/i.test(line) && !/\b(?:not|no longer)\b/i.test(line)
      : permitsCompleted && /candidate|enrolled|pursuing/i.test(line) || !/candidate|pursuing|expected|in progress|\bnot\b/i.test(line)));
    return match ? { requirement, status: "matched", evidence: match } :
      { requirement, status: "missing evidence" };
  });
}

export function assessResume(resume: string, posting: string): ResumeAssessment | null {
  const requirements = criteria(posting);
  const eligibility = assessEligibility(resume, posting);
  if (!requirements.length || !resume.trim()) return null;

  const resumeFragments = normalize(resume).split(/\r?\n|[;•]/);
  const negative = /\b(?:no|without)\s+(?:(?:prior|professional)\s+)?(?:experience|knowledge|proficiency)\b|\bnot (?:familiar|proficient)\b/;
  const evidenceLines = resumeFragments.filter(line => !negative.test(line));
  const all = new Set(terms(evidenceLines.join("\n")));
  const early = new Set(terms(evidenceLines.filter(line => line.trim()).slice(0, 12).join("\n")));
  const resumeLines = evidenceLines
    .filter(line => !/\b(?:no|without|pursuing|candidate for|in progress|expected)\b/.test(line));

  let coverage = 0;
  let supportedCriteria = 0;
  let technicalWeight = 0;
  let prominence = 0;
  let total = 0;
  let requiredGap = false;
  const gaps: ResumeAssessment["gaps"] = [];
  const strengths: ResumeAssessment["strengths"] = [];
  const originalLines = resume.split(/\r?\n|[;•]/);
  function noteStrength(requirement: string, matches: (line: string) => boolean) {
    const evidence = originalLines.filter(line => resumeLines.includes(normalize(line)) && matches(normalize(line)))
      .map(line => line.trim()).filter(Boolean).slice(0, 3);
    if (evidence.length) strengths.push({ requirement, evidence });
  }

  for (const { text, terms: words, qualifications, options, companionSkills, paths, weight } of requirements) {
    const importance = weight === 2 ? "required" : "preferred";
    const technical = !eligibility.some(item => item.requirement === text);
    if (technical) technicalWeight += weight;
    if (paths.length) {
      total += weight;
      if (paths.some(path => supportsPath(path, resumeLines))) {
        coverage += weight;
        if (technical) supportedCriteria += weight;
        prominence += weight;
        noteStrength(text, line => paths.some(path => path.some(clause => supportsPath([clause], [line]))));
      } else {
        gaps.push({ requirement: text, importance, status: "missing evidence", missing: [
          paths.length > 1 ? "Evidence for one complete qualification path" : "Evidence for all parts of the qualification",
        ] });
        requiredGap ||= weight === 2;
      }
      continue;
    }
    const qualificationGaps = qualifications.filter(value =>
      !supportsQualification(value, words, resumeLines, /\bor higher\b/i.test(text)));
    const termGaps = options.length
      ? [...(options.some(option => all.has(option)) ? [] : [options.join(" or ")]),
          ...companionSkills.filter(word => !all.has(word))]
      : words.filter(word => !all.has(word));
    const missing = [
      ...termGaps,
      ...qualificationGaps,
    ];
    const count = (options.length ? 1 + companionSkills.length : words.length) + qualifications.length;
    total += weight * count;
    coverage += weight * (count - missing.length);
    prominence += weight * (options.length
      ? Number(options.some(option => early.has(option))) + companionSkills.filter(word => early.has(word)).length
      : words.filter(word => early.has(word)).length);
    prominence += weight * (qualifications.length - qualificationGaps.length);
    if (missing.length) {
      const conflicts = !options.length && !qualifications.length && words.length === 1 &&
        resumeFragments.some(line => negative.test(line) && terms(line).includes(words[0]));
      gaps.push({
        requirement: text, importance, missing,
        status: conflicts ? "confirmed incompatibility" : missing.length < count ? "partially matched" : "missing evidence",
      });
      requiredGap ||= weight === 2;
    } else {
      if (technical) supportedCriteria += weight;
      noteStrength(text, line => options.length
        ? [...options, ...companionSkills].some(word => terms(line).includes(word))
        : words.some(word => terms(line).includes(word)) ||
          qualifications.some(value => supportsQualification(value, words, [line], /\bor higher\b/i.test(text))));
    }
  }

  return {
    estimate: Math.min(requiredGap ? 94 : 100, Math.round(100 * (0.85 * coverage + 0.15 * prominence) / total)),
    coverage: technicalWeight ? Math.round(100 * supportedCriteria / technicalWeight) : 0,
    criteriaCount: requirements.length,
    technicalCriteriaCount: requirements.filter(item => !eligibility.some(entry => entry.requirement === item.text)).length,
    gaps,
    strengths,
    eligibility,
  };
}

export function prioritizeResumeEvidence(resume: string, posting: string): string {
  const weights = new Map<string, number>();
  for (const requirement of criteria(posting)) {
    for (const term of requirement.terms) {
      weights.set(term, Math.max(weights.get(term) ?? 0, requirement.weight));
    }
  }

  const bullet = /^(\s*)[-*•▪◦‣–]\s+\S/u;
  const lines = resume.split(/\r?\n/);
  if (!weights.size) return resume;
  const score = (line: string) =>
    terms(line).reduce((sum, term) => sum + (weights.get(term) ?? 0), 0);

  for (let start = 0; start < lines.length;) {
    const marker = bullet.exec(lines[start]);
    if (!marker) {
      start++;
      continue;
    }

    let end = start + 1;
    while (end < lines.length && bullet.exec(lines[end])?.[1] === marker[1]) end++;

    // Leave runs followed by possible wrapped text or nested bullets intact.
    if (end - start > 1 && (!lines[end]?.trim() || /^\S[^:]{0,60}:\s*$/.test(lines[end]))) {
      const ranked = lines.slice(start, end)
        .map(line => ({ line, relevance: score(line) }))
        .sort((a, b) => b.relevance - a.relevance);
      for (let index = 0; index < ranked.length; index++) {
        lines[start + index] = ranked[index].line;
      }
    }

    start = end;
  }

  return lines.join(resume.includes("\r\n") ? "\r\n" : "\n");
}

export function selectResumeExamples(resume: string, posting: string): string[] {
  const relevant = new Set(criteria(posting).flatMap(requirement => requirement.terms));
  const distinctLines = [...new Set(resume.split(/\r?\n/)
    .map(line => line.trim().replace(/^[-*•▪◦‣–]\s+/, "")))];
  return distinctLines
    .filter(line => line.length <= 280 &&
      /^(?:built|created|developed|designed|implemented|led|managed|maintained|delivered|improved|launched|analyzed|supported|automated|tested|deployed|wrote)\s/i.test(line))
    .map(line => ({
      line,
      score: terms(line).filter(term => relevant.has(term)).length,
    }))
    .filter(example => example.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 2)
    .map(example => example.line);
}
