import type { JobListing } from "./discovery";

export type RecommendationEvidence = {
  score: number | null;
  coverage: number;
  profileRevision: number;
  resumeRevision: number | null;
  listingLastSeen: number;
  algorithmVersion: string;
};

export type RecommendationPreference = -1 | 1;

export type RecommendationPreferences =
  Partial<Record<string, RecommendationPreference>>;

const TITLE_STOP_WORDS = new Set([
  "a", "an", "the", "of", "for", "and",
  "at", "in", "with",
]);

function titleTokens(title: string): Set<string> {
  return new Set(
    title.toLowerCase()
      .match(/[a-z0-9]+/g)
      ?.filter(token => !TITLE_STOP_WORDS.has(token))
      ?? [],
  );
}

function titleSimilarity(
  left: string,
  right: string,
): number {
  const a = titleTokens(left);
  const b = titleTokens(right);

  const union = new Set([...a, ...b]);

  if (!union.size) return 0;

  const intersection = [...a].filter(
    token => b.has(token),
  ).length;

  return intersection / union.size;
}

function preferenceSignal(
  job: JobListing,
  jobs: JobListing[],
  preferences: RecommendationPreferences,
): number {
  const direct = preferences[String(job.id)];

  if (direct !== undefined) return direct;

  let weighted = 0;
  let total = 0;

  for (const reference of jobs) {
    const preference =
      preferences[String(reference.id)];

    if (!preference) continue;

    const similarity = titleSimilarity(
      job.title,
      reference.title,
    );

    if (similarity < 0.5) continue;

    weighted += preference * similarity;
    total += similarity;
  }

  if (!total) return 0;

  // Inferred feedback is weaker than explicit feedback.
  return Math.max(
    -0.5,
    Math.min(0.5, 0.5 * weighted / total),
  );
}

export function rankLoadedJobs(
  jobs: JobListing[],
  evidence: Record<string, RecommendationEvidence>,
  preferences: RecommendationPreferences = {},
): JobListing[] {
  const signals = new Map(
    jobs.map(job => [
      job.id,
      preferenceSignal(job, jobs, preferences),
    ]),
  );

  return [...jobs].sort((left, right) => {
    const a = evidence[left.id];
    const b = evidence[right.id];

    const tier = (
      value: RecommendationEvidence | undefined,
    ) => {
      if (!value) return 2;
      return value.score === null ? 1 : 0;
    };

    const group = tier(a) - tier(b);

    if (group !== 0) return group;

    // Preference feedback affects order only.
    // It never modifies compatibility or evidence coverage.
    if (a && b) {
      const leftSignal = signals.get(left.id) ?? 0;
      const rightSignal = signals.get(right.id) ?? 0;

      if (a.score !== null && b.score !== null) {
        // Bounded ranking adjustment, not a new
        // compatibility score.
        const adjustedLeft = a.score + 8 * leftSignal;
        const adjustedRight = b.score + 8 * rightSignal;

        const difference = adjustedRight - adjustedLeft;

        if (difference !== 0) return difference;
      } else {
        const difference = rightSignal - leftSignal;

        if (difference !== 0) return difference;
      }
    }

    // Preserve source order for unevaluated listings.
    if (!a || !b) return 0;

    if (a.score !== null && b.score !== null) {
      const difference = b.score - a.score;

      if (difference !== 0) return difference;
    }

    const coverage = b.coverage - a.coverage;

    if (coverage !== 0) return coverage;

    return (
      (right.published_at ?? 0)
      - (left.published_at ?? 0)
    );
  });
}
