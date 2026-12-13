# B1 — Trusted inference extraction

> Historical checkpoint. See the [master handover](../MASTER_PROJECT_HANDOVER.md) for the activated local services, replacement provisioning and remaining limitations.


## Contract and migration boundary

The existing authenticated `/api/v1/inference` endpoint, session validation,
server-side prompt registry, persistent runtime controls and shared application
request quota remain authoritative. An explicit `AEGIS_DISTRIBUTED_INFERENCE=1`
selects a remote transport for this endpoint only. When selected, transport failure
never falls back to a local provider. The normal application configuration is unchanged.
The gateway calls the existing provider registry, `GeminiProvider` and `OutboundGateway`;
there is no duplicate Gemini implementation. The request contains only a registered
prompt identifier, authorized model, short-lived service identity claims and nonce.
Free text, conversation history, private records, credentials and candidate consent
are not accepted by this RPC. No other existing AI path is migrated in this batch.

## Deployment design (dormant)

`compose.inference.yaml` is a proposed private Compose overlay, not active by default.
The gateway is independently buildable using the existing backend image recipe;
it has a separate image tag, no published port, no access to the private database
or Guest network, a read-only root filesystem and an independent persistent replay/
quota directory. Only the Owner backend joins the additional internal network.
A separate egress network permits provider access; it is not an outbound firewall.
The fixed Gemini URL and redirect rejection are retained at the application layer.
The inherited non-root image user is UID 10001. Host mount access for this UID must
be verified before activation. The gateway includes only an HTTPS liveness endpoint,
not a claim of provider readiness.

Provisioning is intentionally not automated or enabled yet. The reviewed configuration
must be outside Git and outside the private database volume, with least-privilege file
access and separate client/server directories. Client files: `rpc.key` and `ca.crt`.
Server files: `rpc.key`, `ca.crt`, `server.crt` (SAN DNS:ai-gateway), `server.pem`.
The key is 32 random bytes encoded as hexadecimal, shared only by the two services.
CA signing key must not be mounted. A separate `provider.env` contains the authorized
provider configuration, never the general runtime or gateway session configuration.
The control directory has no `enabled` marker by default; its presence is a second
operator gate, not Owner approval. Service state directory is distinct from Owner
storage, with restrictive permissions. No actual files, credentials or keys are
created by the source installer. No cloud resources are required.

## Threat model and outstanding gates

TLS hostname verification, fixed destination, HMAC signatures, audience/operation
binding, 30-second expiry, persistent single-use nonces, strict request fields and
bounded bodies limit spoofing, replay, prompt injection at the RPC boundary and
unintended disclosure. The service applies an independent hard request cap using
existing quota logic (3/minute, 30/day), even when the application opts out of its
optional quota. Both backend and gateway check local stop controls; the backend checks
its persistent Owner settings immediately before and after remote execution.
The service marker and environment stop are not yet synchronized with the persistent
Owner stop setting; a signed request already in flight can still dispatch. In-flight
provider requests cannot be recalled. This must be addressed/tested before cutover.
A compromised Owner backend or service key can submit valid fixed-prompt requests;
the gateway cap and restricted prompt catalog reduce, but do not eliminate, abuse.
Do not enable live execution until key lifecycle, stop propagation, network isolation,
provider terms, actual container resource limits and rollback are validated. Existing
backend routes still require the Gemini credential until migrated; do not remove it.
No actual provider token accounting is added to this fixed-prompt path. Existing
candidate usage accounting and privacy policy are unchanged. Provider timeouts remain
socket-level, not a guaranteed wall-clock deadline. No new dependency is introduced.

## Acceptance and cleanup

Test authenticated Owner API → HTTPS → actual provider request construction with a
simulated network response; reject invalid sessions, public mode, tampered requests,
wrong audience/key, expired/replayed requests, arbitrary payloads and quota excess.
Verify no provider fallback on transport error. Then independently validate the new
container with non-private fixtures, verify exact source/images, perform Owner browser
acceptance and prepare reviewed local provisioning and rollback. Keep the old path
until cutover, then remove only verified superseded implementation/prototypes.
The previous synthetic task services and tests are retained pending consolidation;
this batch is a bounded extraction, not a complete distributed migration.
