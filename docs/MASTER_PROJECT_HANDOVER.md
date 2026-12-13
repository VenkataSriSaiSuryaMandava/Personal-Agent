# Aegis master project handover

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
