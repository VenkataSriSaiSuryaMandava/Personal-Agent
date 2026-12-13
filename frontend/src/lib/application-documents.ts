import { workspaceFetch } from "./session-client";

export type DocumentKind =
  | "tailored_resume"
  | "cover_letter"
  | "application_package";

export type ApplicationDocument = {
  id: string;
  application_id: string;
  kind: DocumentKind;
  version: number;
  title: string;
  size_bytes: number;
  sha256: string;
  source_resume_id: string;
  source_resume_revision: number;
  profile_revision: number;
  application_revision: number;
  generation_version: string;
  created_at: number;
};

export type DocumentDetail =
  ApplicationDocument & { content: string };

export type SubmissionReadiness = {
  ready: boolean;
  resume: {
    id: string;
    title: string;
    version: number;
  } | null;
  blockers: string[];
  previous_state: string | null;
};

export type DocumentContext = {
  submission: SubmissionReadiness;
  job: { role: string; company: string; description: string };
  application_id: string;
  application_revision: number;
  profile_revision: number;
  master_resume: {
    id: string;
    title: string;
    revision: number;
  } | null;
  documents: ApplicationDocument[];
};

const BASE = "/api/agent/career/";
const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function id(value: string) {
  if (!UUID.test(value)) {
    throw new Error("Invalid document identifier.");
  }
  return value;
}

async function request<T>(
  endpoint: string,
  options?: RequestInit,
): Promise<T> {
  const response = await workspaceFetch(
    BASE + endpoint,
    {
      ...options,
      signal: AbortSignal.timeout(15000),
    },
  );

  if (!response.ok) {
    const errors: Record<number, string> = {
      401: "Session expired.",
      403: "Document access denied.",
      404: "Application or source resume unavailable.",
      409: "Sources changed or storage limit reached. Refresh before retrying.",
      413: "Document is too large.",
      422: "Invalid document content.",
      429: "Document storage is busy.",
      503: "Document storage unavailable.",
    };

    throw new Error(
      errors[response.status] ??
        "Document operation failed.",
    );
  }

  return response.json() as Promise<T>;
}

export function getDocumentContext(applicationId: string) {
  const query = new URLSearchParams({
    application_id: id(applicationId),
  });

  return request<DocumentContext>(
    "application-documents?" + query,
  );
}

export function getApplicationDocument(
  applicationId: string,
  documentId: string,
) {
  const query = new URLSearchParams({
    application_id: id(applicationId),
    id: id(documentId),
  });

  return request<DocumentDetail>(
    "application-document?" + query,
  );
}

export function saveApplicationDocument(
  context: DocumentContext,
  kind: DocumentKind,
  title: string,
  content: string,
) {
  const resume = context.master_resume;

  if (!resume) {
    throw new Error("Activate a master resume in My Profile first.");
  }

  return request<DocumentDetail>(
    "application-documents",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        application_id: id(context.application_id),
        kind,
        title,
        content,
        source_resume_id: id(resume.id),
        expected_resume_revision: resume.revision,
        expected_profile_revision: context.profile_revision,
        expected_application_revision: context.application_revision,
      }),
    },
  );
}
