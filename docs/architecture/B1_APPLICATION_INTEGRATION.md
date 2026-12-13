# B1 — Application integration checkpoint

## Implemented
Existing FastAPI application exposes private POST `/api/v1/career/candidate-ai/preview` and `/execute`. Preview uses selected active resume and open saved job description, and returns exact prompt, instructions, schema, model, digest, expiry and a single-use challenge. Execute requires the same authenticated session and explicit `approved: true`; payloads cannot contain arbitrary private text. The existing outbound gateway, provider registry, Gemini provider and rate limiter remain authoritative. Claim and quota reservation share one SQLite write transaction. Provider-returned token counts and completion/failure metadata are recorded, not prompts or model responses. A failed or uncertain execution cannot be retried using the same challenge. AI evidence is provisional and quote-checked, not a hiring probability or employer ATS score.

## Activation boundary
The new schema 15 migration is additive and tested against synthetic schema 14 data only. Do not rebuild or start a new runtime against the private database until an isolated migration test and fresh verified private backup have been completed. The source installer does not read, back up, change, or migrate the live database. It does not start Docker. Candidate transmission additionally fails closed unless provider terms have been reviewed for the actual configured account/tier and a deployment-side gate has been explicitly authorized. No installer sets that gate. No real resume or job content was sent to Gemini. The existing public-only and reviewed conversation policies are unchanged.

## Remaining acceptance gates
- Review actual Gemini terms/retention for the configured account and obtain Owner acceptance; no live private activation yet.
- Integrate the browser review screen and the existing distributed transport. This batch executes within the existing backend, not a separate microservice.
- Establish hard end-to-end deadline/cancellation (existing provider socket timeout is not a hard wall-clock deadline); complete security review including race window between final authorization and outbound request and secret detection limitations.
- Validate live synthetic provider quality, complete regression/CI and secure cloud Owner architecture.
- Remove obsolete A1–A3 runtime prototypes and superseded code only after tested cutover and dependency review. No removal yet.
- Docker seccomp warning remains unresolved. No paid services, new dependencies or deployment approvals introduced.
