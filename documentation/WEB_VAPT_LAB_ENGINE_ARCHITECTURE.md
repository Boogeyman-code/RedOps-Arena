# RedOps Arena Web VAPT Lab Engine Architecture

**Status:** Proposed architecture only — no runtime or database changes have been made.
**Scope:** Web VAPT labs, composite vulnerable web applications, and blind bug bounty simulations on one reusable runtime substrate.

## 1. Existing architecture assessment

### What exists today

- FastAPI is assembled in [`backend/app.py`](../backend/app.py), which currently registers the authentication and `/api/labs` routers.
- SQLAlchemy is configured through [`backend/database.py`](../backend/database.py) and [`backend/config.py`](../backend/config.py). The configured default is SQLite.
- [`backend/models/lab.py`](../backend/models/lab.py) has three small persistence models:
  - `Lab`: slug, title, description, category, difficulty, publication status, creation time.
  - `LabSession`: user ID, lab ID, a simple status, start and completion times.
  - `LabSubmission`: text content, free-form evidence text, correctness and feedback fields.
- [`backend/lab_engine/services/lab_service.py`](../backend/lab_engine/services/lab_service.py) creates/lists catalogue entries, records a session for a published lab, saves a text submission and marks a session complete. It does not create or control a target.
- [`backend/api/lab_routes.py`](../backend/api/lab_routes.py) exposes catalogue, create/publish, start, submit and complete operations. Start creates a database row only; there are no stop, reset, target, progress-history, objective, hint, finding or evidence-upload endpoints.
- The runtime package at `backend/lab_engine/runtime/` contains no implementation. `labs/web/` exists but contains no lab files. No Dockerfile or Compose configuration was found, and Docker is not installed/configured in this environment.
- Existing tests cover database/service/API records and account authorization. They use an in-memory SQLite fixture in [`tests/conftest.py`](../tests/conftest.py); they do not exercise a runtime provider, container isolation, network policy or cleanup after a runtime failure.
- [`backend/seed.py`](../backend/seed.py) is a sample catalogue seeder, not a lab runtime or a safe content-manifest mechanism. It calls `Base.metadata.create_all()` and performs inserts at module import, so it must not be used as an importable production bootstrap.

### Architectural consequence

The current “lab engine” is a catalogue and session-recording service, not an execution engine. The architecture should preserve the current `Lab`, `LabSession` and `LabSubmission` records and introduce runtime functionality additively. Existing sessions must remain historical records and must never be auto-provisioned as environments.

## 2. Proposed component architecture

Use one **Web VAPT Lab Engine** with multiple content profiles. Individual exercises, full vulnerable applications and blind bounty simulations differ in their scenario manifest, target bundle and learner-visible objectives—not in their container lifecycle or isolation system.

```text
Learner browser / Burp
   |                         |
   | platform UI/API         | local target URL (loopback only)
   v                         v
FastAPI + SQLite        Authenticated Target Gateway
   |                         |
   | operation/outbox        | per-session internal network
   v                         v
Local Lab Worker ------> Local Docker Engine (default)
   |                         |
   +-- RuntimeProvider       +-- per-session target bundle
       (Docker local by default; optional remote provider)
```

### Components and responsibilities

1. **Catalog and release service** — validates versioned manifests; publishes immutable releases identified by digest. A release references an approved target image bundle, resource profile, scope, objectives and validators.
2. **Session service** — authorizes the learner, creates one logical run, tracks attempts and objectives, and returns only the learner’s allowed scope and gateway URL.
3. **Lifecycle orchestrator** — owns `start`, `stop`, `reset`, expiry and cleanup state transitions. It performs no blocking container work in an API request.
4. **Operation queue/outbox** — records provisioning/destruction work in the same database transaction as the state change. A worker claims operations idempotently and retries transient failures.
5. **Runtime provider interface** — provider-neutral operations such as `provision`, `inspect`, `stop`, `reset`, `destroy` and `health_check`. The initial provider controls Docker Engine installed on the learner's own Windows computer. API services must not call the Docker daemon directly. A dedicated remote provider is optional, not required.
6. **Target gateway** — the only browser ingress to targets. In local Docker mode, use a small trusted gateway container per environment, attach it only to that environment's internal network, and publish only its port to a loopback address. It authenticates each request against the session/environment, enforces route/scope rules and proxies to an internal service. It never trusts a client-supplied target URL.
7. **Objective/validation service** — evaluates only registered, versioned validator types. It must not `eval` learner input or dynamically import untrusted Python.
8. **Finding/evidence service** — stores structured reports and evidence metadata; binary evidence is stored outside SQLite and outside the public static directory.
9. **Cleanup/reconciliation worker** — expires leases, removes abandoned runtime resources and reconciles database state with the provider after worker crashes.

### One engine, three experiences

| Experience | Content configuration | Learner visibility | Runtime behavior |
|---|---|---|---|
| Individual vulnerability exercise | One or a few targets; visible objectives and progressive hints | Instructions and selected objectives visible | One isolated environment, same lifecycle/API |
| Complete vulnerable application | Multi-service target bundle, synthetic data and a larger objective set | App-wide scope and objectives visible as configured | Same environment contract; multiple containers share only that session’s internal network |
| Blind bug bounty simulation | Target bundle, explicit authorized scope, hidden evaluation criteria and report schema | Scope/rules visible; objectives, seeded weaknesses and validators hidden | Same environment/gateway/lifecycle; findings are evaluated against the hidden release data |

`experience_mode` is a content/UX policy in a release, not a separate runtime implementation. A blind mode must never return hidden validator data through API responses, logs exposed to learners, static files or the browser bundle.

### Flagship composite target: synthetic e-commerce

The first complete vulnerable application should be one coherent, usable synthetic storefront—not a menu of disconnected vulnerability pages. Its user journeys and shared data model should connect:

- Account registration/login, logout and editable user profiles.
- Product catalogue, product detail, search, category filtering and sorting.
- Shopping cart with quantity changes, totals and order review.
- Simulated checkout/payment and order creation. Payment is deterministic and local; no real payment processor, real card data or external payment request is used.
- Order history and order detail for the signed-in customer.
- Product reviews associated with products and accounts.
- Customer support tickets, messages and optional order references.
- An administrator dashboard to manage products, orders, reviews and support tickets.

Seed only fictional users/products/orders/reviews. Keep the target's database and writable state inside the per-session environment so reset returns the entire storefront to a deterministic seed state. A local mock payment component may be a second service in the same environment/network; it is not a separate runtime system.

Plan multiple scenario families across these workflows: authentication/session handling; customer/profile/order access control; search and review input handling; output encoding; request integrity; cart, discount, checkout and order-state business logic; support attachment/upload handling; and administrator authorization. Each scenario is a release objective/validator over the same e-commerce target and engine. This is a content plan only; no vulnerable target or exploit instructions are implemented here.

### Registered validation and report evaluation

- Each published objective references a validator type and version from a code-owned registry. A release may configure only typed parameters accepted by that validator schema.
- Validators consume a session/release context and bounded evidence references, then return a structured result (pass/fail/inconclusive, reason code, timestamp and rubric version). Do not execute arbitrary learner-supplied scripts, expressions, SQL or plugins.
- Prefer reproducible signals: controlled target state transitions, server-side audit events, or captured in-scope request/response evidence linked to the session. A learner-provided claim or `is_correct` field is never authoritative.
- Technical correctness and report quality are separate evaluations. A technical validator checks whether the scenario outcome is demonstrated. A report rubric checks scope, reproducibility, impact, remediation and evidence clarity; Level 3 may add human review without changing the technical validator.
- Hidden validators, secrets and bounty answer keys remain in the platform control plane or trusted verifier. They are never placed in the target image, target environment variables, browser assets, learner API responses or downloadable release bundle.

## 3. Database model design

Keep the existing tables and IDs. New structures should be introduced only through reviewed, additive Alembic migrations after approval; no migration is proposed or run in this task.

| Entity | Purpose and important fields | Relationship |
|---|---|---|
| `Lab` (existing) | Stable catalogue identity and current display metadata | One-to-many `LabRelease` |
| `LabRelease` (new) | Immutable version, manifest digest, experience mode, publish state, explicit learner-access policy (`authenticated` or approved `public_anonymous`), validator-set version | Many-to-one `Lab`; referenced by each new session |
| `LabTargetSpec` (new) | Release target service key, approved image digest, internal port, health check, startup order | Many-to-one `LabRelease`; no arbitrary image or host path |
| `LabScopeEntry` (new) | Explicit target/service key, host alias, ports and allowed paths for learner-facing scope | Many-to-one `LabRelease`; gateway policy source |
| `LabObjective` / `LabHint` (new) | Versioned visible/hidden objectives, registered validator type/version and typed config, points/weight, ordered hint tiers | Many-to-one `LabRelease` |
| `LabSession` (existing, additive association) | Canonical attempt; retain existing `user_id`, `lab_id`, status and timestamps; add nullable `release_id` only after migration approval. Anonymous attempts must not fabricate a student account; decide whether to add a capability-backed anonymous principal relation and/or relax `user_id` nullability through a reviewed, data-preserving migration | Existing historical rows remain valid with `release_id=NULL`; public anonymous attempts have a server-verifiable principal |
| `LabEnvironment` (new) | One runtime instance per session; opaque provider ID, lifecycle state, lease expiry, health timestamps and sanitized failure code | Unique one-to-one with `LabSession` |
| `LabOperation` (new) | Durable provision/stop/reset/destroy operation, idempotency key, retry count, lease and sanitized error state | References `LabEnvironment`/`LabSession` |
| `LabObjectiveProgress` (new) | Attempt-level pending/validated state, validation timestamp and score | Unique `(session_id, objective_id, attempt)` |
| `LabFinding` (new) | Learner report title, description, severity, affected in-scope asset, impact, remediation and evaluation state | Belongs to `LabSession` |
| `LabEvidence` (new) | Evidence type, private local storage key, digest, byte size, content type and upload time | Belongs to a finding/submission and session; no arbitrary filesystem path |
| `LabSessionEvent` (new) | Auditable lifecycle and evaluation transitions with actor, timestamp and correlation ID | Belongs to a session/environment |

### Data and migration rules

- Releases are immutable once published; edits create a new version. Archive, do not delete, releases referenced by sessions.
- Existing `LabSession`/`LabSubmission` rows are not backfilled into live environments. They remain legacy history.
- Runtime identifiers and internal IPs are not learner-controlled. Do not persist Docker socket paths, host paths, secrets or raw environment variables in the manifest.
- Use foreign keys and indexes for owner/state/lease queries. Keep evidence bodies out of the relational database; store references and hashes only.
- Validate manifests against a strict schema before publication. Store a canonical manifest snapshot/digest so a historical session can be interpreted against the release it started.
- SQLite is the supported database for the initial local product; no cloud account or external database is required. Keep the local API and operation worker single-instance initially. Evaluate PostgreSQL only if a future shared, multi-worker server deployment is approved.

## 4. API endpoint design

Keep the existing `/api/labs` endpoints compatible for catalogue/session-recording behavior. Introduce a versioned runtime API only after the models, authorization rules and runtime provider are ready. These are proposed endpoints, not implemented routes.

### Public individual-lab API (final-release policy)

These proposed routes are available without student accounts only after a release is explicitly approved for public individual-lab access. They do not replace authenticated routes during development.

| Method and path | Behavior |
|---|---|
| `GET /api/v1/public/web-vapt/labs` | List only published, publicly approved `individual` releases; omit hidden objectives and validator data |
| `GET /api/v1/public/web-vapt/labs/{slug}` | Read only the public instructions, allowed scope and visible objectives for an approved individual release |
| `POST /api/v1/public/web-vapt/labs/{slug}/sessions` | Start an anonymous session only for an approved individual release; issue a high-entropy session capability in a scoped `HttpOnly` cookie |
| `GET /api/v1/public/web-vapt/sessions/{session_id}` | Read the matching capability holder's session only |
| `POST /api/v1/public/web-vapt/sessions/{session_id}/findings` | Submit a finding to that capability-bound session |
| `POST /api/v1/public/web-vapt/sessions/{session_id}/evidence` | Upload bounded evidence to that session, subject to quota and retention policy |
| `POST /api/v1/public/web-vapt/sessions/{session_id}/reset` | Reset only the capability holder's active session, subject to rate/concurrency limits |
| `POST /api/v1/public/web-vapt/sessions/{session_id}/stop` | Stop only the capability holder's environment |

Store only a one-way hash of each capability. Do not put capabilities in URLs, local storage, logs or referrer headers. Require CSRF protection on mutations, generic denial for guessed IDs, expiry/revocation, rate limits and resource quotas. The capability is an anonymous session credential—not a student identity and not proof of access to any other API or lab.

### Authenticated learner API

| Method and path | Behavior |
|---|---|
| `GET /api/v1/web-vapt/labs` | List published releases available to the authenticated learner; filter hidden fields by mode |
| `GET /api/v1/web-vapt/labs/{slug}` | Read learner-visible description, instructions, visible objectives and authorized scope |
| `POST /api/v1/web-vapt/labs/{slug}/sessions` | Create an attempt and queue environment provisioning; return `202` plus session/operation status |
| `GET /api/v1/web-vapt/sessions/{session_id}` | Read own session, lifecycle state, progress and a short-lived local gateway-entry URL only when ready |
| `POST /api/v1/web-vapt/sessions/{session_id}/stop` | Idempotently stop a running environment |
| `POST /api/v1/web-vapt/sessions/{session_id}/reset` | Queue a clean environment reset; preserve the attempt/evidence history |
| `POST /api/v1/web-vapt/sessions/{session_id}/findings` | Submit a structured vulnerability finding against an in-scope asset |
| `POST /api/v1/web-vapt/sessions/{session_id}/evidence` | Upload bounded evidence or request a short-lived upload ticket |
| `POST /api/v1/web-vapt/sessions/{session_id}/hints/{hint_id}/reveal` | Reveal the next permitted hint and record that it was used |
| `DELETE /api/v1/web-vapt/sessions/{session_id}` | Request cleanup; retain session/report history while removing runtime resources |

### Administrative API

Use a separate protected admin sign-in and admin router for definition/release create, validation, publish and archive operations. Require server-side administrator authorization and CSRF protection on mutations. An admin must publish only an allowlisted, validated manifest; the API must not accept arbitrary Docker arguments, image URLs, Compose documents, host mounts or shell commands.

### API invariants

- In development and authenticated experiences, every session read/mutation is scoped by `current_user.id`; never accept an owner ID from request data. Public individual-lab sessions use the matching server-verified capability instead; a session ID alone never grants access.
- Every operation is idempotent or protected by an idempotency key. Return clear asynchronous states rather than holding an HTTP request open during container startup.
- The gateway URL is generated by trusted server code and is session-bound, expiring and revocable. In local mode it uses a distinct loopback origin from the platform, for example `http://127.0.0.2:<allocated-port>/`. Never return an arbitrary target URL from the learner request.
- Use generic not-found responses where needed to prevent cross-learner session enumeration.
- `stop` is not equivalent to completion. A learner may finish a report while the environment is stopped; a completed report does not imply a successful objective.

## 5. Local deployment, Docker and Burp Suite

The initial supported deployment is on the learner's own Windows computer:

- FastAPI, the local SQLite database, the lab worker and target gateway run locally. The platform binds to loopback only (for example `127.0.0.1:8000`); the initial product is not exposed to the LAN or internet.
- Docker runs intentionally vulnerable targets locally. On Windows, the expected path is Docker Desktop with Linux containers/WSL2, subject to a Phase 1 compatibility check. A compatible local Docker Engine installation is also acceptable.
- A local worker process talks to the local Docker Engine through its supported local transport. Do not give the FastAPI request process direct Docker Engine access or mount a Docker socket into it.
- Lab images must be buildable from bundled, reviewed source or importable from a signed/offline OCI archive. A public registry, cloud account, external database or internet connection must not be required for normal lab operation. Optional image updates may use a registry after explicit user action.
- A dedicated Docker VM/host may be offered as an optional `RuntimeProvider` deployment mode. The local Docker provider remains the development default; remote Docker is never required for local use. A hosted public-release provider and edge are separate deployment decisions.
- Keep target containers on per-environment internal networks. Do not publish target service ports. In local development, only the per-environment gateway container publishes a learner-facing port, bound to loopback; in a separately approved public deployment, only the capability-protected gateway may be reachable through the reviewed public edge. Its own leaf certificate/key must not include the local CA private key.

### Access policy by release stage

- **Development:** retain the current student sign-in/registration and administrator authentication/authorization. The development server and local target gateway bind to loopback only; do not expose this instance to the LAN or internet.
- **Final-release learner interface:** remove student sign-in/registration from the public UI, but do not delete or rewrite the authentication implementation. Expose only explicitly approved, published `individual` lab releases to unauthenticated visitors. Public access means no student account is required; it does not mean unrestricted access to session data, target containers, hidden objectives or administrative functions.
- **Anonymous lab sessions:** allow a visitor to start an approved individual lab and issue an unpredictable, high-entropy session capability. Store only a one-way hash server-side. The capability authorizes only its own session and its associated evidence, and is time-limited, revocable and never accepted as a user ID. Keep it out of URLs, browser local storage, logs and referrer headers; use secure, HttpOnly, SameSite cookies and CSRF protection for state-changing requests.
- Public list/detail/start routes must enforce the release's `published`, `publicly approved` and `individual` attributes server-side. Drafts, unapproved releases, composite applications, blind simulations, hidden objective data and admin APIs are not public. Session/evidence routes require the matching session capability; IDs alone grant no access.
- **Administrator access:** retain a separate protected administrator sign-in and server-side role checks. Admin routes remain authenticated and CSRF-protected; hiding the student interface does not change those controls.
- The previous local-only policy applies to the development deployment. It does not by itself settle the final hosting topology. Do not expose the current local server or publish target-container ports. Any internet-facing release needs a separately approved edge/runtime design, TLS, anti-abuse controls, quotas, monitoring and security review. Vulnerable target services remain private behind the gateway in every deployment mode.

### Local origins and authenticated gateway

Use separate origins for the platform and the target gateway so browser cookies for the platform cannot be sent to a vulnerable target. The current platform origin is expected to remain `http://127.0.0.1:8000`; the proposed gateway origin is `http(s)://127.0.0.2:<allocated-port>/`. The distinct loopback address and port allocation must be verified on supported Windows/WSL2 versions before implementation. Do not silently fall back to `localhost` or the platform's host/IP if that would merge cookie origins.

In authenticated development, the gateway issues a short-lived, single-use entry capability bound to the authenticated user, session and environment. In final-release anonymous individual labs, a separate high-entropy session capability authorizes only the visitor's session and its gateway entry. Capabilities are exchanged for appropriately scoped `HttpOnly` cookies and removed from visible URLs. The gateway checks ownership/session state on every request and strips its own authorization cookie and all platform credentials before proxying to the target. Cookie names/paths must not collide across simultaneously open environments; local development initially limits concurrent environments to one per installation. Public-mode concurrency requires separate capacity and abuse controls.

The target URL is the gateway URL—not a Docker IP or direct published container port. For HTTP interception, use the local HTTP gateway URL in the browser configured to use Burp Suite Proxy. For HTTPS interception, use the corresponding local HTTPS gateway URL. Scope the Burp project to the exact loopback target and allocated port; do not include broad IP ranges or external targets.

### Burp Suite and certificate trust

Support both direct local browsing and interception through Burp:

1. **Browser to Burp:** when intercepting HTTPS, the browser must explicitly trust Burp's local CA certificate. This is Burp's normal TLS interception trust relationship.
2. **Burp to target gateway:** the HTTPS gateway uses a per-install local lab CA to sign an environment-specific leaf certificate with a SAN for the gateway address. Burp must trust this lab CA for its upstream TLS connection. Only the leaf certificate/key is made available to the gateway container; the CA private key stays in protected local storage. Do not disable upstream certificate validation globally.
3. **Direct browser to gateway:** if testing without Burp over HTTPS, the browser/OS must explicitly trust the lab CA. HTTP is available for initial local testing where HTTPS is not needed.
4. Protect the lab CA private key with Windows user-level filesystem permissions. Never mount or copy it into a target or gateway container, include it in a lab image, or log it. Provide clear CA removal/revocation instructions.
5. Burp must proxy only to the loopback gateway; verify that Burp is not forwarding local lab requests to an upstream proxy or remote target. Confirm request interception, modification, response inspection and repeated requests after a reset.

The local capability and CA flow is a design constraint; exact certificate generation, trust-store UX, and the `127.0.0.2` listener behavior are Phase 1/Windows compatibility acceptance items, not yet implemented.

### Runtime isolation baseline

Require all of the following before a target is marked ready:

- Pinned, reviewed image digests built locally from approved source or loaded from a controlled offline OCI package; no `latest`, learner-uploaded image or arbitrary build context.
- Non-root UID, read-only root filesystem where practical, no-new-privileges, dropped Linux capabilities, seccomp/AppArmor profile and no privileged mode.
- Explicit CPU, memory, process/PID, ephemeral disk and per-session container-count limits; runtime lease and startup/readiness deadlines.
- No host networking, host PID/IPC namespace, arbitrary bind mount, Docker socket mount or host-path input. Use provider-owned ephemeral volumes/tmpfs only.
- Default-deny outbound networking at the container network and Windows/WSL2 host boundary. Explicitly block cloud metadata, host management interfaces, other learner networks and the platform database.
- Synthetic data and credentials only. No production data, credentials, internal platform secrets or real third-party targets.
- Runtime labels tied to opaque session/environment IDs, to permit ownership verification and safe orphan cleanup.

The gateway must enforce session ownership on every request and allow only the release's target services and scope. Targets have no public listener, no direct platform-cookie access and no outbound route by default. Egress controls must not rely solely on application-level URL filtering.

## 6. Security and isolation strategy

### Tenant boundary

1. Authenticate the learner in the platform and authorize session ownership in every API.
2. Create a distinct environment/network for each session (or learner attempt); never share writable target state between learners.
3. Do not trust a browser-supplied user ID, environment ID, target URL, Docker image or port.
4. Route browser access through a session-specific gateway that resolves a session to a provider-managed target; revoke gateway access when stopped, reset or expired. Bind the learner-facing listener to loopback only.
5. Keep validators, orchestration credentials and hidden bounty objectives in the control plane, never in the vulnerable application image or learner-visible response.

### Runtime and network boundary

- In the default local mode, run targets under the learner's local Docker Engine, but keep the Docker client/provider in a narrowly scoped worker process, separate from FastAPI request handling. The worker must not expose the Docker API over TCP. An optional dedicated Docker VM/host provides a stronger isolation boundary.
- Restrict the provider interface to a small operation set. Do not pass user input to shell commands; use typed Docker APIs and server-owned release metadata.
- Deny outbound by default and deny peer-to-peer learner traffic. Permit only gateway-to-target ingress and target-to-target traffic explicitly required by the release.
- Put each environment's target services and gateway on its own Docker internal network. The gateway is the only container with a loopback-published port; it has no route to other environment networks. Verify the actual Windows/WSL2 networking and firewall behavior rather than assuming Linux host rules apply.
- Apply resource limits at the container/cgroup and, where used, VM level. Also enforce global queue capacity and per-user concurrent-session quotas to resist resource exhaustion.
- Reset by destroying learner-writable state and creating a clean instance from the pinned release. Preserve reports, evidence and audit history separately.
- Cleanup is idempotent and runs after explicit stop, expiry, failure and account/session termination. Reconciliation handles worker crashes and lost acknowledgments.

### Data and evidence boundary

- Use synthetic datasets generated at build time or per environment. Reset must restore a deterministic clean state.
- Accept only bounded evidence types/sizes; validate MIME signatures, use generated object keys, store outside web/static roots and serve through authorization-checked downloads.
- Hash evidence for integrity. Do not use the submitted evidence text as a filesystem path or shell argument.
- Audit publish, start, reset, stop, finding evaluation and cleanup transitions without logging passwords, cookie tokens, evidence contents or hidden validation answers.

## 7. Lab lifecycle sequence

### Definition lifecycle

`draft → schema/content validation → image and policy review → release published → archived`

Published release content is immutable. A change to an image, scope, objective, validator or resource profile creates a new release.

### Learner environment lifecycle

`requested → queued → provisioning → ready/running → stopping → stopped`

Other terminal/recovery states: `resetting`, `failed`, `expired`, `cleaning`, `cleaned`. Transitions are persisted and audited; provider calls are retried idempotently.

1. **Start:** authenticate and check eligibility/quota; select the current published release; create `LabSession`, `LabEnvironment` and outbox operation in one DB transaction; return `202`.
2. **Provision:** worker validates release digest/policy again, creates the isolated network and target bundle with limits, runs readiness checks, then publishes a gateway route. Mark `running` only after health checks pass.
3. **Use:** gateway authenticates the session owner and limits the request to approved service/scope. Objective checks are server-side and version-pinned.
4. **Submit:** store finding and evidence metadata; run only the release’s registered validators. Record outcome per attempt; never trust a client-supplied `is_correct` value.
5. **Stop:** revoke the gateway first, stop target containers, preserve session/report records, mark environment `stopped`.
6. **Reset:** revoke ingress, destroy the current writable environment/volumes, provision a clean instance of the same release, increment attempt/reset history. Preserve earlier findings/evidence. This is the recommended default; final reset/progress semantics require approval.
7. **Expire/cleanup:** lease sweeper queues cleanup; worker revokes gateway, removes containers/network/ephemeral volumes, records completion, and retries/alerts on orphaned resources.
8. **Failure:** mark a sanitized failure state, revoke any partial route and clean partially created resources. Never return provider secrets or host error output to a learner.

## 8. Testing strategy

No runtime tests can be meaningful until a provider contract exists. Build tests in increasing risk order:

1. **Manifest/schema unit tests:** reject unpinned/unapproved images, arbitrary commands, host mounts, public ports, invalid scope, missing resource limits and hidden-objective leakage.
2. **Service tests:** state-transition rules, idempotency, quotas, release immutability, retry handling, reset attempt behavior and expiry.
3. **API tests:** authenticated owner access, cross-user denial, admin-only publish, CSRF, safe errors, objective visibility by mode, upload limits and gateway URL policy. Public routes must permit only approved published individual releases; test draft/composite/blind denial, anonymous capability scoping, expiry/revocation, CSRF, rate limits, evidence isolation and ID-guessing denial.
4. **Provider contract tests:** use a fake provider to simulate success, timeout, partial provision, stop failure, duplicate request and worker restart. No Docker required.
5. **Database/migration tests:** run each additive migration against a disposable SQLite copy with pre-existing users/labs/sessions/submissions; compare row snapshots and foreign keys. Never use the active or production database as a test target.
6. **Dedicated Docker integration tests:** on an isolated test daemon only, verify per-session networks, no public port binding, no host mounts, resource limits, blocked egress/metadata/peer traffic, gateway ownership checks, reset cleanliness and orphan cleanup.
7. **Content acceptance tests:** a single vulnerability exercise, a multi-container synthetic web application, and a blind-report scenario all run through the same provider/lifecycle contract. Assert that blind validators/objectives are absent from every learner-facing API and asset.
8. **Operational tests:** load/queue saturation, TTL cleanup, disk exhaustion, worker loss, daemon restart and backup/restore drills.

Do not run vulnerable target images or Docker/network tests on the platform’s production host.

## 9. Implementation phases

### Phase 0 — Decisions and threat model

Record and approve local-first operation, Windows/Docker Desktop compatibility gates, loopback gateway and Burp trust model, initial resource/concurrency assumptions, e-commerce target scope, lifecycle semantics, evidence retention, reset behavior and blind-simulation disclosure rules. No code or migration is part of Phase 0.

### Phase 1 — Domain model and manifest validation

Define typed versioned release manifests, target/scope/objective/hint schemas and validation. Add focused SQLAlchemy models and additive migrations only after approval. Keep the existing database untouched until a reviewed migration plan exists.

**Phase 1 acceptance criteria:** the local application remains usable with SQLite and no cloud service; existing student sign-in/registration and administrator auth remain available in development; a fake provider can create/start/stop/reset/cleanup a session without Docker; release publication is immutable; manifests reject public target ports, host mounts, unapproved images, arbitrary commands and missing limits; hidden validators are absent from learner API/assets; only explicitly approved published `individual` releases can use the proposed public API; public-session capabilities protect sessions and evidence, and guessed IDs, cross-session access, draft/composite/blind lab access and admin APIs are denied; administrator routes require authentication/role checks; public API authorization, quotas, rate limits and cleanup are tested; the data model for anonymous sessions preserves existing records and creates no fake student accounts; Windows/Docker Desktop support and local loopback/Burp HTTPS flows are documented and gated on verification; migration tests use only a disposable copy and verify legacy rows unchanged. This defines access behavior; it does not authorize exposing the current development server or deploying an internet-facing service.

### Phase 2 — Engine services with fake provider

Implement lifecycle state machine, operation/outbox processing, authorization, idempotency, objective progress and cleanup against a fake provider. Add API tests and database snapshot migration tests.

### Phase 3 — Isolated Docker provider and gateway

Start with the learner's local Docker Engine and an isolated test configuration; implement allowlisted image execution, per-environment internal networks and loopback-only gateway publishing. Verify Windows/WSL2 resource limits, egress denial, certificate behavior and cross-session isolation before exposing any target route. A dedicated VM/host provider remains optional.

### Phase 4 — Individual vulnerability exercises

Package one small synthetic Web VAPT target and one deterministic validator. Validate start, scope, objective/hint, evidence, reset, stop, expiry and cleanup end-to-end.

### Phase 5 — Complete vulnerable web applications

Add a multi-service synthetic application (for example e-commerce) as a release bundle on the same runtime provider. Add data reset, service health dependencies and aggregate resource caps.

### Phase 6 — Blind bug bounty simulation

Use the same runtime, gateway and session system. Add release-specific disclosed scope, hidden evaluator configuration, structured findings, evidence handling and report quality feedback.

### Phase 7 — Hardening and operations

Load testing, isolation review, container-image review, backup/restore, retention, alerting, cleanup reconciliation and disaster recovery. Any future internet-facing deployment requires a separate approval and a dedicated public-access security review.

## 10. Risks and unresolved decisions

| Decision/risk | Recommended starting point | Approval/validation needed |
|---|---|---|
| Docker host placement | Learner-local Docker Engine by default; optional dedicated VM/host; no Docker API in FastAPI | Verify local worker boundary and supported Windows configuration |
| Runtime concurrency | One running environment per local installation initially; one queued provisioning operation; no concurrent learners in the local profile | Benchmark on supported local hardware |
| Per-environment resources | Initial simple lab budget: 1 vCPU, 1 GiB RAM, 1 GiB writable storage, 128 PIDs. Composite target budget: 2 vCPU, 2 GiB RAM, 2 GiB writable storage, 256 PIDs | Benchmark on supported Windows hardware; target plus Docker Desktop overhead must fit comfortably |
| Session lifetime | 60-minute lease with an explicit bounded extension | Choose extension policy and maximum lifetime |
| Reset policy | Reset target state, increment attempt, preserve old findings/evidence | Confirm whether objective progress resets per attempt |
| Evidence retention | Store metadata in SQLite and binaries in private local storage | Choose local storage path, per-file quota and retention |
| Scope model | Exact release-owned service/path/port allowlist; gateway only | Define handling for redirects, WebSockets and browser features |
| Blind simulation | Show authorized scope/rules; keep objectives, flags and evaluator private | Approve evaluation and scoring/report rubric |
| Validation | Registered declarative validator types first; no arbitrary plug-in execution | Decide future validator authoring workflow |
| SQLite concurrency | Keep local development single-worker; evaluate PostgreSQL before multiple workers | Set migration and operational ownership |
| Docker availability | No Docker binary/configuration or lab content is present now | Validate Docker Desktop/WSL2 only after approval; do not make installation a Phase 0 prerequisite |
| Local container threat boundary | A container escape or Docker Desktop/WSL2 vulnerability could affect the learner's own computer | Prominently warn users; consider optional dedicated VM mode for users needing stronger isolation; do not claim containers are a security boundary equivalent to a separate host |
| Burp and loopback behavior | Proposed separate loopback origin, single-use capability and local CA | Validate browser/Burp/Docker Desktop port binding, upstream TLS trust and CA lifecycle on supported Windows versions |
| Public access and deployment | Development stays loopback-only and authenticated; final UI offers anonymous access to approved individual labs through capability-protected sessions | Implement public-access authorization only after approval; internet-facing edge/runtime topology needs a separate deployment/threat-model review |
| Anonymous session persistence | Existing sessions may require an account `user_id`; public labs must not invent student identities | Design capability-backed anonymous principal storage and a data-preserving migration; verify on a disposable SQLite copy |
| Public resource abuse | Anonymous visitors can create costly environments and evidence | Set global/per-source concurrency, rate, evidence, storage and retention limits before any public rollout |
| Existing `backend/seed.py` | Do not use it as runtime/content bootstrap; its import has DB side effects | Refactor only in an approved implementation phase |

## Current-state guarantee

This document is an architecture proposal only. No source code, database schema/data, Docker installation, lab target, migration, or running application was changed or restarted. Implementation should begin only after approval of the phases and unresolved decisions above.
