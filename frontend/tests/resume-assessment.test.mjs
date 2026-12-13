import assert from "node:assert/strict";
import test from "node:test";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

import { metaPosting } from "./meta-posting-fixture.mjs";

const compiled = process.env.AEGIS_TEST_COMPILED;
const { assessResume, prioritizeResumeEvidence } = await import(
  pathToFileURL(resolve(compiled, "resume-assessment.js")).href
);
const { prepareApplicationContent, printApplicationDocument } = await import(
  pathToFileURL(resolve(compiled, "application-preparation.js")).href
);
const { sectionPosting } = await import(pathToFileURL(resolve(compiled, "posting-sections.js")).href);
const { createApplicationDocx } = await import(
  pathToFileURL(resolve(compiled, "application-docx.js")).href
);

const job = "Required qualifications:\n- Python and SQL\n- 5 years in Python\n- Bachelor's degree\nPreferred qualifications:\n- Kubernetes";
const master = [
  "Synthetic Candidate", "", "Experience:",
  "Engineer | 2021–2024", "",
  ...Array.from({ length: 10 }, (_, index) => "- Archive work item " + index),
  "- Built Python & SQL reporting tools.", "",
  "Education:", "Diploma in Computing",
].join("\n");

test("prioritizes evidence, retaining the master lines and highlighting corroborated skills", () => {
  const draft = prepareApplicationContent({
    kind: "tailored_resume", resumeText: master, role: "Engineer",
    company: "Synthetic", requirements: job, profile: { full_name: "Synthetic Candidate", skills: ["Kubernetes", "Python"] },
  });
  assert.match(draft, /Role-relevant skills\nPython · SQL/);
  assert.deepEqual(draft.replace(/Role-relevant skills\nPython · SQL\n\n/, "").split("\n").sort(), master.split("\n").sort());
  assert.match(draft, /Engineer \| 2021–2024\n\n- Built Python & SQL reporting tools\./);
  assert.match(draft, /Education:\nDiploma in Computing$/);
  assert.ok(!draft.includes("Kubernetes"));
  const original = assessResume(master, job);
  const reassessed = assessResume(draft, job);
  assert.ok(reassessed.estimate > original.estimate);
  assert.equal(reassessed.coverage, original.coverage);
  assert.deepEqual(reassessed.gaps, original.gaps);
  assert.ok(reassessed.estimate < 95);
  assert.deepEqual(
    reassessed.gaps.flatMap(gap => gap.missing),
    ["5 years", "bachelor's degree", "kubernetes"],
  );
  assert.equal(
    assessResume(draft + "\nKubernetes", job).estimate,
    assessResume(draft + "\nKubernetes Kubernetes Kubernetes", job).estimate,
  );
});

test("keeps wrapped bullets and unrelated role blocks intact", () => {
  const wrapped = "Engineer | 2024\n- Archived docs\n- Python\n  with SQL\n\nEngineer | 2022\n- Other work";
  assert.equal(prioritizeResumeEvidence(wrapped, "Python"), wrapped);
  assert.equal(assessResume(wrapped, ""), null);
  assert.equal(assessResume(wrapped, "About us:\nGreat place to work."), null);
  assert.equal(assessResume("SQL", "SQL").estimate, 100);
});

test("accepts explicit skill alternatives and comparable education and experience", () => {
  const requirements = [
    "Description", "Experience with Rust is helpful to the team.",
    "Key job responsibilities", "- Experience with Kubernetes projects.",
    "Basic Qualifications", "- Python, Java, or Perl.",
    "- 3 years in Python", "- Bachelor's degree or higher",
  ].join("\n");
  const evidence = "M.S. in computing\n5 years of Python experience";
  const assessment = assessResume(evidence, requirements);
  assert.equal(assessment.criteriaCount, 3);
  assert.deepEqual(assessment.gaps, []);
  assert.equal(assessment.estimate, 100);
  assert.ok(assessResume("Python\n5 years in sales\nPursuing a master's degree", requirements).estimate < 95);
});

test("uses relevant resume examples in cover letters without profile skills", () => {
  const letter = prepareApplicationContent({
    kind: "cover_letter", resumeText: master, role: "Engineer",
    company: "Synthetic", requirements: job, profile: { full_name: "", skills: [] },
  });
  assert.match(letter, /Engineer position at Synthetic/);
  assert.match(letter, /I built Python & SQL reporting tools/);
  assert.doesNotMatch(letter, /Kubernetes/);
});

test("requires one complete degree and experience path with the right field and duration", () => {
  const posting = "Required qualifications:\nBachelor's degree in Computer Science and 5 years in Python or Master's degree in Computer Science and 2 years in Python";
  for (const resume of [
    "B.S. in Computer Science\n5 years in Python",
    "M.S. in Computer Science\n2 years in Python",
  ]) assert.deepEqual(assessResume(resume, posting).gaps, []);
  for (const resume of [
    "B.S. in Computer Science\n2 years in Python",
    "M.S. in History\nComputer Science coursework\n2 years in Python",
    "M.S. in Computer Science\n8 years in sales and 1 year in Python",
    "Pursuing M.S. in Computer Science\n2 years in Python",
  ]) {
    const result = assessResume(resume, posting);
    assert.equal(result.gaps.length, 1);
    assert.ok(result.estimate < 95);
  }
});

test("accepts quantified experience substitution and leaves open equivalency for review", () => {
  const requirements = "Bachelor's degree or 4 years of software engineering experience";
  assert.equal(assessResume("4 years of software engineering experience", requirements).estimate, 100);
  assert.ok(assessResume("10 years of customer support experience", requirements).estimate < 95);
  assert.ok(assessResume("10 years of customer support experience", "Bachelor's degree or equivalent experience").estimate < 95);
});

test("requires the shared skill alongside a grouped alternative and excludes explicit negation", () => {
  const posting = "Required skills:\n(Python or Java) and SQL";
  assert.equal(assessResume("Java and SQL", posting).estimate, 100);
  assert.ok(assessResume("Java", posting).estimate < 95);
  assert.ok(assessResume("SQL\nNo experience with Java", posting).estimate < 95);
});

test("preserves shared minimums and checks separate duration clauses independently", () => {
  const shared = "3 years of experience in Python or Java";
  assert.equal(assessResume("4 years in Java", shared).estimate, 100);
  assert.ok(assessResume("4 years in sales and 1 year in Java", shared).estimate < 95);
  const distinct = "5 years in Python and 2 years in SQL";
  assert.equal(assessResume("6 years in Python and 2 years in SQL", distinct).estimate, 100);
  assert.ok(assessResume("6 years in Python and 1 year in SQL", distinct).estimate < 95);
});

test("exports the reviewed draft text through the existing DOCX and PDF paths", async () => {
  const content = prioritizeResumeEvidence(master, job);
  const docx = new TextDecoder().decode(await createApplicationDocx(content).arrayBuffer());
  assert.ok(docx.startsWith("PK"));
  assert.ok(docx.includes("Built Python &amp; SQL reporting tools."));
  assert.ok(docx.indexOf("Built Python") < docx.indexOf("Archive work item 0"));

  const elements = [];
  let printed = false;
  const preview = {
    print: () => { printed = true; },
    document: {
      createElement: tag => ({ tag, append(...children) { this.children = children; }, addEventListener: (_, fn) => { preview.onPrint = fn; } }),
      head: { appendChild() {} },
      body: { replaceChildren: (...nodes) => elements.push(...nodes) },
    },
  };
  globalThis.window = { open: () => preview };
  try {
    printApplicationDocument("Tailored", content);
    assert.equal(preview.opener, null);
    assert.equal(elements[1].tag, "main");
    assert.equal(elements[1].children.map(line => line.textContent).join("\n"), content.replace(/^[-*] /gm, "• "));
    preview.onPrint();
    assert.equal(printed, true);
  } finally {
    delete globalThis.window;
  }
});

test("scores repeated qualifications once and excludes boilerplate and eligibility", () => {
  const result = assessResume("Built PostgreSQL tools.\nNo experience with Kubernetes.", [
    "Required qualifications:",
    "Experience with Postgres.",
    "Proficiency in PostgreSQL",
    "Must be authorized to work in the U.S.",
    "We offer comprehensive benefits including health insurance.",
    "Preferred qualifications:",
    "Kubernetes",
    "Equal opportunity employer",
    "Submit your application with references.",
  ].join("\n"));

  assert.equal(result.criteriaCount, 2);
  assert.equal(result.coverage, 67);
  assert.equal(result.gaps[0].importance, "preferred");
  assert.deepEqual(result.strengths[0].evidence, ["Built PostgreSQL tools."]);
});

test("separates flattened Meta eligibility from individual technical requirements", () => {
  const sections = sectionPosting(metaPosting);
  assert.equal(sections.eligibility.length, 3);
  assert.ok(sections.required.some(line => line.startsWith("Experience with Python,")));
  assert.ok(sections.required.some(line => line.includes("PyTorch or TensorFlow")));
  assert.ok(!sections.eligibility.some(line => /PyTorch/.test(line)));
  const result = assessResume("PhD candidate in Computer Science\nBuilt audio models using Python and PyTorch.", metaPosting);
  assert.ok(result.technicalCriteriaCount >= 7);
  assert.ok(result.coverage > 0);
  assert.ok(result.strengths.some(item => item.requirement.startsWith("Experience with Python,")));
  assert.ok(!result.gaps.some(item => /quickly understand/.test(item.requirement)));
  assert.deepEqual(result.eligibility.map(item => item.status), ["matched", "not assessable", "not assessable"]);
});

test("distinguishes a negative statement, partial evidence and silence", () => {
  const result = assessResume("No experience with Kubernetes\nBuilt Python tooling", "Required qualifications:\nKubernetes\nPython and SQL\nRust");
  assert.deepEqual(result.gaps.map(item => item.status), ["confirmed incompatibility", "partially matched", "missing evidence"]);
  assert.equal(assessResume("Python", "This is an exceptional opportunity to make an impact."), null);
});

test("cover letters select distinct supported examples from repeated resume entries", () => {
  const repeated = "Synthetic Candidate\n- Built Python and SQL tools.\n- Built Python and SQL tools.\n- Implemented a PyTorch testing baseline.";
  const letter = prepareApplicationContent({
    kind: "cover_letter", resumeText: repeated, role: "Engineer", company: "Synthetic",
    requirements: "Required qualifications:\nPython and SQL\nPyTorch",
    profile: { full_name: "", skills: [] },
  });
  assert.equal(letter.match(/I built Python/g).length, 1);
  assert.match(letter, /I implemented a PyTorch testing baseline/);
  assert.match(letter, /Sincerely,\nSynthetic Candidate$/);
});

test("cover letters mention a specific responsibility and fail clearly without relevant evidence", () => {
  const job = { kind: "cover_letter", role: "Data Engineer", company: "Synthetic Labs",
    requirements: "Responsibilities:\nBuild reporting infrastructure.\nRequired qualifications:\nPython",
    profile: {full_name: "Synthetic Candidate", skills: ["Python"]} };
  assert.match(prepareApplicationContent({...job, resumeText: "Built tools in Python."}), /opportunity to build reporting infrastructure/);
  assert.throws(() => prepareApplicationContent({...job, resumeText: "No experience with Python."}), /No role-specific example/);
  assert.throws(() => prepareApplicationContent({...job, resumeText: "Python", requirements: ""}), /Add the job description/);
});
