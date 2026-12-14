## End-of-day consolidation — 2026-12-13

Recorded: 2026-12-14T07:01:28.750977+00:00

- B4 Career and Research services, provider credential
  management, provider dispatch infrastructure and browser
  acceptance tooling are included in this development batch.
- Backend regression, frontend lint, TypeScript and frontend
  functional tests passed during local consolidation.
- Live external inference remains disabled pending verified
  free-only provider eligibility and valid route configuration.
- OmniRoute, FreeLLMAPI and OpenCode activation remain pending.
- Real Career retrieval, global ranking and full Owner
  acceptance remain incomplete.
- Cloud Owner access remains a deferred release blocker.
- Additional authorized spending remains zero.
- Production remains v0.4.0.
- Merge and release acceptance must not be inferred from
  local validation or pull-request creation.
- Continue with provider activation and Career retrieval
  from the next verified checkpoint.


# Aegis master project handover

## Permanent development and browser acceptance policy

Operate in Auto mode with the narrowest sufficient workspace permissions. Carry out routine implementation, approved dependency installation, testing, browser acceptance, local activation, screenshots, GitHub tracking and handover updates independently. Request Owner involvement for essential authentication, secure credential entry, destructive work, spending, production deployment or security-sensitive decisions outside the approved scope. Preserve the existing working tree, authentication, sandbox protections, private records, vault keys, backups, rollback resources and release controls.

After meaningful frontend or functional changes, navigate the running local app with a pinned, reviewed Microsoft Playwright MCP in an Aegis-only browser profile or isolated context. Test the affected controls, navigation, forms, filters and workflows. Inspect sanitized console errors and failed requests. Use structured snapshots for interaction checks and screenshots for visual verification. Check dark and light themes, responsive alignment, overflow and independent scrolling. Fix confirmed defects and rerun targeted acceptance. Add reusable end-to-end coverage where appropriate.

Use synthetic data and a separate synthetic deployment for Owner and Guest credential acceptance. Keep real API keys, passwords, reveal screens, tokens, private resumes and records out of screenshots, logs, browser snapshots and model context. Save sanitized evidence under `~/Downloads/Aegis_Test_Evidence/`. Restrict browser access to authorized Aegis origins and keep browser and host sandboxing enabled. Verify tool discovery, navigation and screenshot capture before recording MCP acceptance. Record any client restart required to reload changed configuration.

## 2026-12-13 · Career recovery local activation

Branch `backend` at `3e2301eb0f1f0f0a619eff333d13085574037d87`, with the existing uncommitted B4 changes preserved. Production remains v0.4.0. See `~/Downloads/Aegis_Career_Recovery_Report.md` for backup names, verification and the combined browser checklist.

- Implemented a shared Career role limit for resume discovery, controlled HTTP 503 responses for worker failures, nullable company refresh outcomes in the workflow contract, and private deployment controls that disable Gemini and grounded search. No provider requests were made.
- Tested with 2,235 backend passes, including synthetic Career and Research Unix socket exchanges. Frontend lint, TypeScript and 14 functional tests passed. Local service probes completed indexed discovery, assessment and company summary. Protected frontend routes denied unauthenticated requests.
- Built private images once and activated locally using the OrbStack connected wrapper. A frontend-only recreation selected the newly built image. All eleven services healthy. Owner schema 16 and gateway user version 0 passed SQLite integrity and foreign key checks before activation on the backup copies and after activation on the live databases. No migrations. Rollback tags use `pre-career-recovery-3e2301e`.
- Owner and Guest authenticated browser acceptance remains pending. The prior browser failure has not been reproduced at the service layer. Local activation is not a merge or a production deployment. Keep issues open through reviewed merge and browser acceptance.
- Next run the combined browser checklist against the activated local images. Capture sanitized route status and visible errors if a workflow fails. Keep external inference disabled until a free-only guarantee can be enforced. The deferred retrieval, ranking, ATS, intelligence, usability and integration scope is listed in the report.

## 2026-12-12 · B3 nine-service activation and acceptance

This checkpoint supersedes earlier service counts, database schema,
scheduler availability and development priorities.

Production remains v0.4.0. Local development targets v0.5.0.
Reviewed base: 89dd5b3f5f41b241a26c022890c4ccfe8b36596e.

### Active architecture

Nine healthy services on OrbStack:

- Next.js frontend.
- Private Owner FastAPI backend.
- Isolated Guest backend.
- AI inference gateway.
- Context/MCP worker.
- Memory ranking worker.
- Assistant planning worker.
- Tasks validation worker.
- Scheduler selection worker.

Assistant, Tasks and Scheduler use dedicated Unix IPC volumes.
Workers are networkless and have no private database mounts.
Owner backend retains persistence, authorization and execution authority.
Separate deployment units do not imply independent database ownership.

Assistant MCP supports registered planning and catalog tools with
hash-pinned skills, bounded sessions and exact response verification.
Tasks mutations use reviewed validation contracts and absolute IPC deadlines.
Scheduler selection receives bounded workflow metadata, not private content.

### Scheduled execution

Owner can create a scheduled local memory workflow, explicitly authorize
it, inspect its status, revoke authorization or cancel execution.

Durable grants bind the selected memory revision, exact workflow input,
capability version, schedule, expiry and settings revision.
A live Owner session is checked within the authorization transaction.
Session tokens are not persisted in grants.

Explicit grants survive normal logout. Claim and result persistence
require transactional grant validation. Revocation, cancellation,
expiration and emergency stop prevent successful unauthorized output.
Manual execution cannot bypass an existing scheduled grant.

The background controller runs in the Owner application lifespan.
The local connected overlay enables a 15-second polling interval,
with at most one execution per cycle and bounded lease recovery.
Only authorized memory.context workflows qualify. No recurring
schedules, external actions or autonomous provider generation.

Memory workflow results contain bounded processing metrics only.

### Database and security

Active Owner SQLite schema: 16.
Migration adds scheduled_execution_grants and its due index.
All 27 existing tables and records were preserved; total tables: 28.
Actual private migration rehearsal and active migration both passed.
Integrity and foreign key checks passed.
No grants were automatically created during migration.

Runtime non-root, zero effective capabilities, seccomp and NoNewPrivs
checks passed. Gemini credentials remain confined to the inference
gateway among the verified containers.

Candidate assessment provider terms gate remains disabled.
Existing consent and AI privacy restrictions remain unchanged.

### Validation

- 1989 backend tests passed.
- 14 frontend unit tests passed.
- Frontend lint, route generation and TypeScript passed.
- Compose validation and both private image builds passed.
- Distributed Tasks IPC, Scheduler selection, Assistant MCP and
  Context MCP execution passed using an isolated synthetic database.
- Logout execution, revoked and unapproved execution denial,
  manual bypass prevention and duplicate prevention passed.
- HTTP anonymous and foreign-origin protections passed.
- Owner browser acceptance: seven of seven checks passed.
- Owner records, Tasks, actual scheduled execution after logout,
  revocation, Guest isolation and visual consistency accepted.
- User reported no browser feedback or defects.

Gateway one-day report recorded zero reservations and reported tokens.
Provider billing remains unverified; legacy backend usage is excluded.

### Resource measurements

Startup snapshot across nine containers: 249.15 MiB RAM.
Sampled aggregate CPU: 1.00 percent.
Image build: 17.6 seconds. Runtime startup: 10.0 seconds.

Docker images: 1.61 GB.
Docker volumes: 100.5 MB.
Build cache: 1.94 GB, with 1.543 GB reported reclaimable.

These are observed snapshots, not peak load or host RAM measurements.
Preserve rollback images and private volumes.

### Recovery

Reports in Downloads:

- Aegis_B3_Migration_Rehearsal_20261213T051616Z.md
- Aegis_B3_Activation_20261213T051930Z.md
- Aegis_B3_Distributed_Acceptance_20261213T052100Z.md

Fresh pre-migration backups in ~/.aegis/backups:

- aegis-owner-activation-20261213T051930Z.sqlite3
- aegis-gateway-activation-20261213T051930Z.sqlite3
- b3-activation-20261213T051930Z.json

Previous six-service rollback resources:

- b3-rollback-20261213T051616Z.json
- compose.pre-b3-20261213T051616Z.yaml
- Six image tags with suffix 20261213t051616z.

Never start schema 15 code against schema 16.
Never overwrite newer private records with an older backup without
a separately reviewed recovery plan.
Preserve gateway replay and accounting state.

### Operations and outstanding limitations

Use DOCKER_CONTEXT=orbstack ./deploy/connected.sh for local operations.
Existing RPC credentials must not be reprovisioned.

Fresh installation requires reviewed RPC setup plus Memory, Assistant,
Tasks and Scheduler IPC provisioning. Comprehensive fresh-install
acceptance of all nine services remains outstanding.

Memory transport absolute deadline hardening remains outstanding.
Immutable original schedule metadata and post-execution schedule
idempotency need further hardening.
Grant status summaries are not substitutes for execution authorization.
Workflow status currently requires manual refresh in the browser.
General autonomous reasoning, recurring workflows and external action
execution are not implemented by this checkpoint.

### Next development priorities

B3 local implementation and acceptance are complete.
GitHub consolidation must finish through the permanent backend branch.

Progressive architecture target remains sixteen services.
Next planned extraction: Career and Research, bringing the total to eleven.

Secure persistent cloud Owner access remains a mandatory v0.5.0 release
blocker. Evaluate it before expanding the remaining release scope.
No new infrastructure or paid service without explicit approval.

RAG, semantic memory, embeddings and major UI redesign remain deferred.
Maintain six synchronized development branches and independent deployment.
Do not force push, bypass CI or delete permanent branches.
Production promotion requires separate explicit approval.


## 2026-12-12 · Six-service Memory and inference gateway checkpoint

This checkpoint supersedes historical service counts, inference routing,
credential configuration and development priorities below.

Production remains v0.4.0. Local development continues toward v0.5.0.
Base reviewed commit: d63ed8c2d870494e494a3b5d48172ce3a250a601.

### Activated runtime

OrbStack context orbstack. Six healthy containers:

- Next.js frontend.
- Private Owner FastAPI backend.
- Isolated Guest backend.
- Independent AI Gateway.
- Independent Context/MCP worker.
- Independent Memory ranking worker.

Owner SQLite schema remains 15. No migration or new dependency.

### Memory and MCP

- Explicit memory selection pins record revision.
- Memory workflows persist bounded processing metrics.
- Automatic internal indexing projects existing workspace,
  conversation and workflow information.
- Conversation retention policy governs eligible conversation context.
- Local deterministic keyword recall uses bounded candidates.
- Independent Memory worker has no network or database mount.
- Dedicated Unix socket, peer identity and exact response verification.
- Owner and Guest visual browser acceptance completed.
- Company intelligence workflows automatically prepare relevant
  local memory and persist processing metrics only.
- Automatic preparation is not memory-aware reasoning.
- Semantic memory, embeddings and RAG remain deferred.
- Existing MCP context tools and hash-pinned skills are operational.
- General reusable MCP tool contracts for the remaining services
  will be implemented progressively. External MCP access is not enabled.

### AI Gateway

All four existing inference paths have distributed implementations:
registered prompts, reviewed conversation, public job analysis and
exact-consent candidate assessment.

Signed purpose and classification contracts bind the exact payload.
Pinned TLS, persistent nonce replay protection, quotas and live
request-bound dispatch authorization remain enforced.

Structured schemas are server-controlled. Distributed requests do not
automatically retry or fall back to legacy provider execution.

Candidate assessment preserves exact document review, single-use consent,
session binding, revision checks and evidence validation. The provider
terms gate remains disabled. Do not enable it without separate review.

Gemini credentials are present only in the AI Gateway environment
among the six verified runtime containers. Complete network-level
egress enforcement remains pending.

Accounting rejects missing or duplicate finalization and invalid token
counts. Interrupted requests retain quota and uncertain outcomes.
Unknown usage must remain unknown. Local ledger reports do not establish
provider billing and exclude historical legacy backend usage.

### Verification

- 1775 backend tests passed.
- 140 gateway regression tests passed, included in backend coverage.
- 14 frontend unit tests passed.
- Frontend lint, route generation and TypeScript checks passed.
- Synthetic TLS and consent callback tests passed.
- Six healthy containers after image rebuild.
- Non-root, zero effective capabilities, seccomp and NoNewPrivs verified.
- Memory and Context network isolation verified.
- Gateway and worker storage boundaries verified.
- Active database integrity and foreign keys verified.
- HTTP origin and anonymous session security verified.
- Separate comprehensive architecture regression remains outstanding.
- No intentional live Gemini request during validation.
- Authenticated candidate execution remains terms-gated.

### Recovery and resource measurements

Report:
~/Downloads/Aegis_Gateway_Checkpoint_20261213T035048Z.md

Verified backups:
~/.aegis/backups/aegis-owner-checkpoint-20261213T035048Z.sqlite3
~/.aegis/backups/aegis-gateway-checkpoint-20261213T035048Z.sqlite3

Rollback manifest:
~/.aegis/backups/rollback-20261213T035048Z.json

Previous inference overlay:
~/.aegis/backups/compose.pre-gateway-20261213T035048Z.yaml

Preserve both persistent databases, RPC credentials, replay storage,
older Desktop volumes and rollback images. Never restore an older
database over newer records without a separately reviewed recovery plan.

Measured combined container RAM: 204.75 MiB.
Docker images: 1.515 GB.
Docker volumes: 82.49 MB.
Build cache: 1.736 GB.

Gateway seven-day report recorded zero reservations.
Actual historical provider charges remain unverified.

### Operations

Always use DOCKER_CONTEXT=orbstack ./deploy/connected.sh.
Existing deployments must not rerun original RPC provisioning.

New installations require both reviewed RPC provisioning and
dedicated memory-ipc provisioning before activation. Full fresh-install
validation of the new six-service configuration remains pending.

### Agreed development direction

Progressive target: sixteen independently deployable services.

Next: AI Assistant, Tasks and Scheduler, bringing the local total to nine.
Then Career and Research, followed by Email, Calendar and Integration
Gateway. Coding and Browser follow according to release priorities.

Reusable MCP contracts and registered skills accompany applicable
service extraction. No generic external Owner permission.

Secure persistent cloud Owner access remains mandatory for v0.5.0.
Do not introduce unapproved infrastructure or paid services.
Major UI redesign is deferred until after v0.5.0.
RAG and semantic memory remain deferred.

Synchronize the six development branches through reviewed changes.
Keep deployment independent. Production promotion requires explicit
approval. No force pushes, bypassed checks or permanent branch deletion.


## 2026-12-12 · v0.5.0 consolidation and verified local activation

Production remains v0.4.0. This section supersedes historical branch, command and startup notes below. Development integration starts at 52a233b9b5dd831de2add55624ff7cf5f82a0296 after dependency PRs #71 and #79. Use [PR #80](https://github.com/VenkataSriSaiSuryaMandava/Personal-Agent/pull/80) for integration/v050-connected and the local Aegis_GitHub_Consolidation_Report.md for final checks, exact refs and tree comparison. Keep deployment independent.

- All five services were stopped on arrival. Restarted existing volumes and then rebuilt both private images. Five healthy after local activation. HTTP 200 on localhost:3000, protected workflows 401, unsigned gateway request 403. Both synthetic MCP skills passed. Guest isolation and non-root runtime, zero capabilities, seccomp and NoNewPrivs verified. Owner schema 15 and both active databases passed integrity and foreign key checks. Frozen OrbStack backups below independently rechecked. No new migration on this installation.
- Run every connected command through `DOCKER_CONTEXT=orbstack ./deploy/connected.sh`. Use `ps` to inspect, `build backend frontend` for upgrades, then `up -d --no-build --pull never --wait --wait-timeout 100`. Keep original Desktop volumes offline. Retained prior OrbStack tags pre-consolidation-ce7e785df093 and pre-consolidation-2047956302a5. Restore matching images and Compose together after freezing and backing up newer writes.
- Only on a new reviewed installation, build first and run the wrapper with `run --rm --no-deps provision` before starting services. Named mounts disable copy-up. Offline setup starts with CHOWN, SETUID and SETGID only. It initializes empty root-owned mounts, accepts existing private 10001:10001 directories at 0700 and drops privileges before creating exclusive key files. Never repair private trees recursively. Leave the operator marker absent until verification. Context replaces only a refused, same-owner socket and sets 0600. Gateway listens on the internal network alias.
- For rotation, stop writers and preserve state. Use a reviewed Compose override with new unique volume names for rpc-server and rpc-client together, retaining the same project and other volume names. Pass the same override to every wrapper command. Provision once. Verify pinned HTTPS, replay storage and dispatch before enabling access. Restore both previous names together if validation fails. Synthetic fresh setup, overwrite refusal, restart, second pair, mismatched trust rejection and original pair recovery passed. Live keys unchanged.
- The single gateway writer marks interrupted pending rows uncertain after binding. Preserve quota, reported token counts and replay protection. Missing counts remain unknown. Never auto-resubmit or infer a refund. Stop and session checks cannot recall an open request. Dynamic payload routes stay behind existing local gates. MCP host verification and worker computation serve separate trust roles. The packaged skill is authoritative.
- Review corrections in PR #80 include an explicit TLS 1.2 minimum in the isolated A2 server test and a strict schema 15 assertion in the public demo smoke test. Its former schema 11 expectation predates the accumulated migrations. CodeQL passed after the TLS correction.
- Local regression passed 1,556 backend, 14 frontend and 46 synthetic architecture tests. Frontend lint, TypeScript, private production build and Bandit passed. No provider generation, live job retrieval or authenticated browser acceptance. Next verify Owner login, local synthetic workflow, stop, logout and Guest separation. Before B3, resolve remaining usage uncertainty, review provider terms and add revision-aware local memory selection. No release, RAG or provider expansion.

## 2026-12-12 active checkpoint · v0.5.0 B1/B2 on OrbStack

Production stays at v0.4.0. This section supersedes the Desktop deployment and rollback notes below. Local branch backend, HEAD 09f051936871be2b0e1c6a6b286eef1eed4d3d8f. Preserve the dirty tree. See ~/Downloads/Aegis_OrbStack_Migration_Report.md for measurements, source inventory, validation and Owner acceptance.

- OrbStack 2.2.5, engine 29.8.2, context orbstack. Docker Desktop stopped with original volumes and rollback images preserved. Check `docker context show` before `deploy/connected.sh ps`. Use `deploy/connected.sh up -d --no-build --pull never --wait` on this installation. Use the same wrapper to build backend on source upgrades. Do not reprovision keys or start both deployments.
- Only the two required runtime images were transferred. OrbStack manifest prefixes ce7e785df093 and 2047956302a5 correspond to source config IDs 032c89a1934f and 378ec52280ce. Compared full config digests and ordered rootfs layers. Frozen Owner data, gateway ledger, control and RPC volumes matched by recursive content and ownership checks. Unix sockets are ephemeral. Ensure dispatch and context-ipc are private directories owned by UID/GID 10001, mode 0700. Desktop dispatch had root ownership. On first deployment verify backend write access and gateway read-only access before relying on inference. Never change ownership recursively on populated private storage.
- Verified frozen backups in ~/.aegis/backups/aegis-orb-frozen-20261213T004634Z-aegis.sqlite3 and aegis-orb-frozen-20261213T004635Z-replay.sqlite3. Owner schema 15, integrity and FK checks passed. Rollback requires freezing OrbStack and preserving any newer records and replay state before switching back. Use the connected wrapper in desktop-linux with the matching source, config and images. Pre-batch backend tag aegis-private-backend:pre-orb-7d76464657dc. See report before rollback.
- All five healthy. Only 127.0.0.1:3000 published. HTTP 200, unauthenticated workflows 401, sign-in screen verified. All drop ALL capabilities, seccomp 2, NoNewPrivs 1. Worker init handles termination. Python checks every 30s, frontend HTTP every 60s. Pinned TLS, unsigned RPC denial, synthetic cross-container dispatch proof, both skill paths and Guest isolation verified. Backend 1,553 passed, frontend 14 passed, lint and typecheck clean. No live generation or authenticated browser journey.
- Rechecks now run immediately before opening Gemini transport on legacy routes. Conversation revalidates the Owner and settings revision, public analysis rechecks permissions and revision, candidate checks the exact claim again, local fixed prompts check revision. This narrows the race without recalling requests. Independent gateway still accepts only fixed prompts. MCP rejects noninteger byte counts. Keep both Unix channels co-located with their callers on a trusted Linux host or pod with dedicated volumes and peer checks.
- Current snapshot 215.09 MiB across five containers vs Desktop 180.92 MiB. High host swap persisted. Avoid attributing host pressure solely to Aegis. Next prioritize authenticated Owner acceptance, dispatch and accounting recovery, repeatable volume bootstrap and a measured frontend memory comparison.

## Previous checkpoint · v0.5.0 B1/B2 connected services on Docker Desktop

Production remains v0.4.0. This checkpoint supersedes the activation sections of the [B1](architecture/B1_DISTRIBUTED_INFERENCE.md) and [B2](architecture/B2_CONTEXT_MCP.md) notes. The prior checkpoint had a stdio context worker, dormant TLS overlay, 1,491 reported tests and schema 15. Work continues on the existing dirty backend branch at 09f051936871be2b0e1c6a6b286eef1eed4d3d8f. Preserve all uncommitted source and untracked service files.

## Running locally

Open http://localhost:3000. Use `deploy/connected.sh ps` and `deploy/connected.sh up -d --no-build --wait` for the existing installation. The wrapper includes both private Compose files. Running only the base file would drop distributed routing and explicit seccomp settings. Never print resolved environment or config. Build once with `deploy/connected.sh build backend frontend` before a future validated upgrade. All Python services share the backend image and are separate processes and containers. Only frontend publishes a loopback port.

| Service | Verified boundary |
| --- | --- |
| Next.js frontend | Owner and Guest entry screen, HTTP 200 |
| FastAPI backend | Owner-only session, settings, SQLite, MCP host, workflow and quota authority |
| Guest backend | Public mode, separate network, no private mount, Gemini key or service DNS |
| context | No network or database. Dedicated Unix socket, peer UID verification, pinned MCP handshake and exact transcript validation |
| ai-gateway | Internal HTTPS, pinned certificate, HMAC claims, durable replay and independent quota, separate egress and usage volume |

The gateway serves only the three registered public or synthetic prompts through POST /api/v1/inference. Explicit boolean approval is mandatory. After reserving quota it requires a one-use callback to the waiting backend over a dedicated socket. The backend rechecks the same session, permission and settings revision. A lost callback or changed revision denies dispatch. A stop after final permission cannot recall a network request. The gateway retains metadata for 30 days with cleanup on reservation. Absent usage stays unknown. Pending and uncertain outcomes need reconciliation, never automatic retry. Conversation generation, candidate review and public job analysis still use the backend provider. Do not remove its credentials or relax candidate consent and provider terms gates.

## Memory and tools

POST /api/v1/workspaces/memory/context accepts only memory_id and expected_revision through the authenticated private API. Select one active Owner record. Only title, detail and notes enter the networkless worker. The compact projection must fit 4,000 characters and the existing 16,000 byte input budget. The preview is local. The memory_context workflow uses the existing create and execute APIs, pins revision at creation and persists only metrics as output. No automatic memory insertion or cloud disclosure. No new UI for this capability. Executable skill selections are hash pinned in backend/aegis/distributed/skills.py with packaged SKILL.md files. Update the digest only after reviewing changes. Both skills use the one allowlisted context.assemble contract. No model-selected commands, embeddings, vector store or RAG.

## Evidence and operations

- 1,546 backend tests passed with one Starlette deprecation warning. Frontend lint, typecheck, 14 Node tests, Docker builds and the remaining A1 contract test passed. Isolated Docker verified TLS with simulated Gemini, stop denial, accounting and MCP. Live services verified unsigned request denial, TLS, both MCP skill paths with fixtures and Guest separation. No live Gemini request, real private data review or live job retrieval.
- No Owner migration. Schema 15, integrity and foreign keys passed before and after activation. Verified backup in ~/.aegis/backups/aegis-connected-20261213T002550Z.sqlite3 and inside the Owner volume under backups/ with the same filename.
- Docker daemon default remained unconfined. The overlay explicitly loads the [Moby v27.5.1 profile](https://github.com/moby/moby/blob/v27.5.1/profiles/seccomp/default.json) under deploy/ with its license. Seccomp mode 2 and NoNewPrivs 1 verified in all five containers. Revalidate the profile on Engine upgrades.
- Provisioning is one-time only. New deployments need reviewed local runtime configuration and fresh named volumes. Run `deploy/connected.sh run --rm --no-deps provision` once. The separate operator gate is the presence of /rpc-control/enabled. Keep it absent until isolation and authorization tests pass. For emergency shutdown use Owner stop and `deploy/connected.sh stop ai-gateway`. Do not recreate keys in place. Rotate client/server volumes together before the 180-day certificate expires in June 2027. Preserve rpc-state and Owner volumes.
- Rollback images are aegis-private-backend:b12-rollback-51d9e8126fea and aegis-private-frontend:b12-rollback-378ec52280ce. These older tags predate the current connected deployment. Follow the active checkpoint rollback procedure above. No database downgrade. Never prune volumes or rollback tags.
- A1 gateway and context stubs retired to docs/architecture/archive/a1. Other service contracts still lack full replacements. Existing A2/A3 probes are not active.

## Next checkpoint

Prioritize revocation and cancellation around in-flight provider requests, provider terms review and per-route parity before migrating any additional provider traffic. Add a revision-aware Owner memory selector, workflow presentation, isolated session browser coverage and certificate rotation testing. Keep production, private provider access and RAG unchanged pending separate review.

## 2026-12-13 · Multi-provider and Career implementation checkpoint

The local `backend` branch remains at `3e2301eb0f1f0f0a619eff333d13085574037d87`. The earlier uncommitted Career, Research, and retrieval implementation remains in place. Production remains v0.4.0. Cloud Owner access remains a required release blocker.

- GitHub Project #5 gained issues #139–#151 under #121, #107 and #127. Reuse #128–#131 for the compact workspace scope, #103 for global ranking, #90 for release-wide spending enforcement, and #115 for general secure credential management.
- Career's primary resume action now searches the local index. Board refresh remains in the source controls. Existing candidate paging is preserved and ranks the evaluated candidate page. The details pane uses the local assessment contract to show Overall Match, Estimated ATS Alignment and Evidence Coverage. The ATS estimate uses explicit required and preferred skills, assigns weights of 2 and 1 respectively, and requires three identified criteria. Company summaries use indexed board evidence. Eligibility retains its separate review.
- AI Providers diagnostics now list Gemini, Groq Cloud, OpenRouter, OmniRoute and FreeLLMAPI. The four new connections are unavailable for dispatch. The running Owner and gateway deployments retain disabled AI and grounding flags. The existing Gemini secret is supplied to the gateway by the local runtime configuration and remains in place. There is no new credential-entry or reveal workflow.
- Verified current online SQLite snapshots in the existing mounted volumes with basename suffixes `career-recovery-20261214T004115Z-aegis.sqlite3` and `career-recovery-20261214T004115Z-replay.sqlite3`. Both passed integrity and foreign-key checks. Owner schema 16 and gateway user version 0. This batch makes no schema change.
- The upstream screening found MIT license files and an additional personal-experimentation notice on the FreeLLMAPI repository. Resolve its applicability and upstream terms before application use. Verify the pinned gateways' egress, authentication, telemetry and dependency closure before connecting credentials. Keep OpenCode and any gateway outside the existing eleven-service runtime until validation.
- Preserve the retrieval roadmap in #89–#106, including Crawlee, Apify and MCP, enterprise ATS platforms, independent employer sources, permitted search and rendering, fallback, employer classification, FTS5, global ranking and incremental deduplication.

### Local activation and verification

Both private images built and the consolidated activation returned all eleven OrbStack services healthy. The Owner and gateway AI and grounding switches are disabled. Read-only indexed discovery, assessment and Research summary completed after activation. The unauthenticated Career and workflow API checks returned 401. Database integrity and foreign keys passed after activation. Rollback tags are `aegis-private-backend:pre-multiprovider-career-3e2301e` and `aegis-private-frontend:pre-multiprovider-career-3e2301e`. Observed container memory was 322.42 MiB before and 292.56 MiB immediately after activation, excluding optional gateways because none were installed.

The consolidated suite passed 2,235 backend tests and the targeted run with the newly added ATS weighting test passed 94. Frontend lint, TypeScript, the fourteen functional tests and the private production build passed. Authenticated Chrome Owner overview rendered. Career actions, responsive layout and Guest still require browser acceptance. Issues #147–#149 are in Acceptance Testing, #139, #143 and #150 are in Progress, and #140 is Blocked. Remaining new issues are in Backlog.

Next checkpoint is Owner and Guest Career acceptance and an isolated provider eligibility and credential-management batch. Keep live inference disabled pending free-only enforcement. The implementation report and backlog export contain the complete issue inventory and combined acceptance checklist.

## 2026-12-13 · Secure AI credential vault activated locally

`backend` remains at `3e2301eb0f1f0f0a619eff333d13085574037d87` with prior changes intact. No production deployment. See ~/Downloads/Aegis_AI_Integration_Completion_Report.md for verified backup paths, local credential-entry instructions, issue statuses and audit details.

- All eleven OrbStack services are healthy after a single local activation. Owner schema 16 and gateway replay schema 0 passed integrity and foreign-key checks before and after. Durable database snapshots were copied to ~/.aegis/backups and independently verified. Isolated rehearsal used copies and a synthetic Gemini key before activation.
- Gateway-only AES-256-GCM vault is operational. Confirmed encrypted import exactly matches the legacy Gemini runtime value, which is retained for rollback. A separate private key recovery copy is under ~/.aegis/key-recovery, outside the encrypted vault database backup directory. Rollback images are tagged `pre-ai-vault-3e2301e` for backend and frontend. Preserve both gateway volumes.
- Owner Settings can manage credentials for five independent entries. Reveal requires a fresh Owner password, an uncached response and one-use gateway authorization bound to the exact credential revision. Authenticated interactive browser acceptance remains pending. Never paste provider secrets in chat.
- 118 targeted backend tests, frontend lint, TypeScript and the private production images passed. A prior fixture run required loopback bind approval. No live provider calls or spend. New OpenAI-compatible adapters and same-account fallback tests use fixtures. Provider dispatch wiring and persistent shared quotas remain open, and the live eligibility list is empty.
- Reviewed pinned source and lockfiles for OmniRoute and FreeLLMAPI. Their production-scope npm audit counts were one moderate and 27 total respectively, including two critical for FreeLLMAPI. Gateway installs and OpenCode remain blocked on remediation and isolated authenticated operation. Keep FreeLLMAPI out of public builds while intended use and upstream terms are unresolved. Existing issues #90, #115 and #139–#146 retain live tracking. Career and crawler scope are preserved.

## 2026-12-13 · Browser acceptance and provider settings recovery

- The local frontend now presents five provider cards with credential, eligibility and availability status, one fallback status, and native dialogs for credential and connection actions. An explicit loopback-only origin setting supports isolated test deployment while enforcing matching Host and Origin headers. Fixed the Career desktop scroll regression so the results and detail panels scroll independently. The mobile layout keeps its dedicated detail view.
- Microsoft Playwright MCP `0.0.87` is pinned and configured as `aegis-playwright`. Fresh Codex CLI `0.177.4` verified tool discovery, public Aegis navigation and screenshot capture. Sandboxed Chrome uses an isolated context with access constrained to the two authorized loopback origins. Existing CLI processes should exit and reopen the thread with `codex resume` to load the added MCP server.
- The isolated browser fixture verified credential entry, replacement, masking, incorrect password rejection, authenticated reveal, timed masking, restart persistence, removal, expired-session behavior, logout and Guest denial. Signed one-use authorization is supported by its backend fixture. Synthetic Career checks verified resume upload and activation, indexed matching and ranking, score and qualification details, job detail tabs, search and filters, independent desktop detail scrolling, application saving and narrow layout. Review the sanitized captures and acceptance report in `~/Downloads/Aegis_Test_Evidence/`. Actual Owner acceptance remains open.
- Tested with 123 targeted and 2,246 consolidated backend passes, 14 frontend functional passes, frontend lint and TypeScript, and the final production frontend build. Activated the verified frontend locally. All eleven private services reported healthy and the other ten container IDs matched their pre-change values. Public entry returned 200 and anonymous credential access returned 401. Verified read-only Owner, gateway and encrypted vault backups. Owner schema 16. Preserve the prior rollback resources and the frontend tags `pre-provider-settings-20261214t023130z` and `pre-career-scroll-fix-3e2301e`. After activation the observed aggregate was 302.75 MiB and 0.97% sampled CPU.
- Vault-backed Gemini dispatch and durable shared account reservations passed synthetic TLS tests. This backend change remains local source work. Runtime AI and grounding are disabled and the approval list is empty. Alternate adapters remain fixture-only. OmniRoute `release/v3.8.56` moves protobufjs to 7.6.6 and audited clean as a lockfile, while the published latest tag remained v3.8.55. Installs of OmniRoute and FreeLLMAPI remain blocked on the outstanding controls and, for FreeLLMAPI, dependency remediation and usage terms. OpenCode remains unconfigured.
- Project #5 and milestone #1 retain the existing issue inventory. Added #152 under #127 with links to #88 and #136. Moved #115 to In Progress. Recorded the Provider Settings defect under #146 and #152 and the scrolling defect under #129. Preserve the universal retrieval roadmap. Continue from Owner browser review, published OmniRoute remediation and isolation checks, and the remaining signed multi-provider dispatch and reporting work. No commit, push, merge or production deployment. Production remains v0.4.0. See `~/Downloads/Aegis_Browser_Provider_Integration_Report.md` and `~/Downloads/Aegis_v0.5.0_Project_Backlog.json`.

## 2026-12-13 · Local signed provider activation

- Signed reviewed-conversation dispatch now accepts up to three explicit provider/model choices. Gemini, Groq Cloud, OpenRouter, OmniRoute and FreeLLMAPI passed synthetic TLS fixtures. The gateway checks the exact reviewed credential revision, staged model, data classification, runtime gates and live Owner dispatch proof. Only quota rejection can advance to another explicitly authorized upstream. An uncertain request stops fallback. Specialty workflow contracts retain their existing scope.
- The gateway ledger now records the connection, underlying upstream and shared quota group. A definitive quota rejection applies a persistent 60-second cooldown. Read-only reports attribute reservations, outcomes and known or unknown token counts. Rehearsal on a verified copy preserved the historical ledger summary. Owner schema remains 16. The vault and gateway user versions remain 0. Fresh integrity-checked backups share the timestamp `20261214T053816Z`.
- Locally activated the backend, gateway and frontend after backup and rollback checks. All eleven private services are healthy, and the other eight container IDs were unchanged. Local entry returned HTTP 200. The seven-day gateway report had one historical reservation already present before activation. Rollback tags are `pre-signed-providers-20261214t054150z` for both backend and frontend and `pre-signed-gateway-20261214t054150z` for the prior gateway image. Production remains v0.4.0.
- Provider Settings has a compact heading, aligned cards and one credential action per connection. Model and requested enablement editing moved into Connection Details. Pinned Playwright MCP verified the revised UI and empty credential dialog on the synthetic deployment at 1440 and 390 px. No stored credential was changed. Final targeted backend validation passed 166 tests. The preceding consolidated run had 2,250 passes and one Context fixture error, which the targeted retest resolved. Lint, TypeScript and both runtime image builds passed.
- Live availability is zero for all five connections. Gemini alone has a stored credential and staged enablement. Verify the exact Gemini Cloud Project billing linkage, model eligibility and synthetic-only disclosure conditions before a minimal request. Groq and OpenRouter lack stored credentials. Their eligibility reviews can proceed independently of the gateways. Keep all runtime inference switches disabled until there is a reviewed eligible route.
- OmniRoute's published latest release was mutable v3.8.55, with no v3.8.56 tag. FreeLLMAPI's disposable production lockfile audit reached zero with compatible updates plus exact Undici 6.29.1 and Zod 4.6.7 pins. The Zod major upgrade still needs source and runtime compatibility work, and usage and isolation review remain open. Both gateways remain uninstalled and OpenCode remains unconfigured.
- Updated existing issues #90, #115, #139–#146 and #152 in Project #5 and milestone #1. Continue from direct-provider eligibility review and immutable gateway remediation. Preserve the Career retrieval roadmap and release controls. No commits, pushes or merges. See `~/Downloads/Aegis_Provider_Activation_Report.md`, the exported backlog and `~/Downloads/Aegis_Test_Evidence/`.
