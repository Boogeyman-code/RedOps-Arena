# RedOps Arena Web VAPT Engine - Phase 0 Decisions

**Status:** Decision record for approval before implementation
**Scope:** Local-first Web VAPT lab engine and its first composite target
**Implementation status:** Documentation only. No code, database, Docker installation, migration, or running application was changed.

## 1. Confirmed architectural decisions

1. Build one reusable Web VAPT Lab Engine for:
   - Individual vulnerability exercises.
   - Complete, connected vulnerable applications.
   - Blind bug bounty simulations.
2. These are content and visibility profiles on the same environment lifecycle, provider contract, target gateway, evidence flow and validation framework. Do not create three separate runtime systems.
3. Keep the existing FastAPI, SQLAlchemy, SQLite, Alembic, HTML, CSS, JavaScript and Jinja2 stack. Local operation must not require a cloud account, paid hosting, remote database or internet connection.
4. Preserve all existing users, labs, sessions, submissions and identifiers. Future schema changes must be additive, migration-reviewed and separately approved. No migration runs against the original database.
5. Published releases are immutable. Changes to target images, scope, objectives, hints or validators create a new release version.
6. Each learner session receives an isolated environment and writable state. Existing historical lab sessions are not automatically provisioned.
7. Use a fake runtime provider before Docker integration. The API request process does not control Docker directly.
8. Use registered, versioned validators with typed configuration. Never execute arbitrary learner-supplied code. Technical correctness and report quality are evaluated separately.
9. Keep hidden objectives, validators, flags and answer keys out of target containers, learner API responses, browser assets and downloadable content.
10. The first complete application is a synthetic e-commerce storefront with connected, realistic workflows. It uses no real payment provider, personal data or production credentials.
11. This phase is architecture and decisions only. No Docker installation, migrations, database changes, runtime implementation, or port 8000 restart is authorized by this document.
12. Scope is Web VAPT only. Learning Academy and platform payment features are excluded; the synthetic target may include only a local simulated checkout/payment. API VAPT and AI VAPT remain Coming Soon.
13. During development, retain student sign-in/registration and administrator authentication; keep the application local and loopback-bound. Do not delete or rewrite the existing authentication implementation.
14. At final release, remove student sign-in/registration from the public interface and allow unauthenticated visitors to browse/start only explicitly approved, published individual vulnerability labs.
15. Anonymous individual-lab sessions use high-entropy, server-verified session capabilities. Session data, evidence and state-changing operations remain protected by the capability, CSRF defenses, expiry, quotas and authorization checks; a session ID alone grants no access.
16. Keep administrator sign-in separate and protected. Admin APIs remain authenticated, role-checked and CSRF-protected. Hidden objectives/validators and all non-approved lab types remain unavailable to anonymous users.
17. Public lab access is an authorization policy, not permission to expose the current development server or Docker target ports. The public deployment topology and internet-facing rollout require a separate security/deployment approval; target services remain private behind the gateway.

## 2. Local deployment model

### Default learner installation

- FastAPI and SQLite run on the learner's Windows computer. The platform binds to loopback only (currently expected at `127.0.0.1:8000`) and is not exposed to the LAN or internet.
- A local worker process owns runtime operations. The initial runtime target is the learner's local Docker Engine, expected to be Docker Desktop with Linux containers/WSL2 on Windows, pending compatibility testing.
- The worker uses Docker's supported local transport. Do not expose the Docker API over TCP, mount a Docker socket into FastAPI, or accept host paths, arbitrary commands, images or ports from browser/API input.
- Vulnerable targets are launched from reviewed, pinned images that can be built from bundled source or loaded from a controlled offline OCI package. Normal lab use must not require an external image registry.
- An isolated Docker VM/host may be considered as an optional runtime placement for stronger separation. It does not change development access controls; any hosted public-release provider/edge is a separate deployment decision.
- SQLite and a single local API/worker instance are the development mode. Any shared, multi-worker or internet-facing deployment requires separate approval and architecture/security review.
- Target containers and session state are disposable. No target may access the learner's arbitrary host filesystem; only provider-owned ephemeral storage is allowed.

### Public-access boundary and release stages

- **During development:** keep student sign-in/registration and admin auth functional. The platform and local target gateway bind to loopback; do not bind to a LAN interface, create public DNS, configure a public reverse proxy, forward ports through a router or enable remote access.
- **At final release:** remove the student sign-in/registration controls from the public UI, not the underlying authentication code. Public visitors can browse and start only published individual labs whose release is explicitly marked and approved for public access. Composite applications, blind simulations, drafts and unapproved releases are not anonymously accessible.
- **Anonymous session protection:** starting a public individual lab creates a server-side session and issues a high-entropy capability, stored server-side only as a hash and delivered in a scoped `HttpOnly` cookie. Bind it to one session/release, expire/revoke it, and require it for status, reset, stop, findings and evidence access. Do not put it in URLs, local storage, logs or referrers. Protect mutations with CSRF checks; apply per-session/per-source rate limits, bounded evidence, concurrency limits and automatic cleanup. Session IDs alone are not authorization.
- **Administrator access:** retain a separate protected admin sign-in and require server-side admin role checks and CSRF protection for mutations. Public learner routes must not access admin APIs.
- This public-access decision defines which lab experiences may be used without student accounts; it does not authorize exposing the current development server or target containers. Any internet-facing release needs a separate deployment/threat-model review covering TLS, public gateway design, abuse controls, runtime isolation, quotas, monitoring and data protection. Target services remain private; only a session-capability-protected gateway may provide access to an approved lab.

### Local threat boundary

The local mode places intentionally vulnerable containers on the learner's own computer. Docker/WSL2 isolation reduces risk but is not equivalent to a dedicated machine; a container escape or Docker Desktop/WSL2 vulnerability could affect that computer. The product must explain this limitation and recommend the optional dedicated VM/host to users who require stronger isolation. Never claim that a local container is an absolute security boundary.

## 3. Burp Suite access model

### Target addressing and scope

- During development, learners browse to a local authenticated gateway URL; at public release, an anonymous visitor uses the approved lab's session-capability-protected gateway. In neither mode may a learner browse to a container IP or directly published target port.
- In local development, proposed origins are the platform at `http://127.0.0.1:8000` and a target gateway at `http(s)://127.0.0.2:<allocated-port>/`. The distinct loopback address separates platform cookies from target requests. Validate binding, browser behavior and Burp proxy resolution on supported Windows/Docker Desktop versions before implementation.
- Bind local-development gateway listeners to loopback only. For any separately approved public release, expose no target service port; any public gateway ingress must require the anonymous session capability and reach only its own environment.
- Burp target scope must be limited to the exact local gateway host and allocated port. Do not use broad loopback ranges or configure real external targets as part of lab scope.

### Gateway authentication

- In authenticated development, the platform issues a short-lived, single-use entry capability tied server-side to the authenticated user, session and environment. In public individual-lab mode, it issues a distinct session capability tied to the anonymous session and release. The gateway exchanges the entry capability for an environment-specific `HttpOnly` cookie, then redirects to a clean URL.
- Every gateway request rechecks the environment/session binding and active state. Stop, reset, expiry or cleanup revokes access before destroying the target.
- The gateway removes its own authorization cookie and all platform credentials before forwarding requests to the target. It enforces service/path scope and must not accept a learner-supplied upstream URL.
- Do not log capability values or cookies. Redact token-bearing query strings, set restrictive referrer policy, avoid third-party target-page resources, and avoid returning the one-time token in application/static assets.
- A captured gateway cookie in a Burp project grants access only to that environment and only for its active lifetime. It must not grant access to the platform or another learner/session.

### HTTP, HTTPS and certificate trust

- HTTP through Burp is available for basic local interception. For HTTPS testing, the browser trusts Burp's local CA for the browser-to-Burp connection.
- For Burp-to-gateway TLS, Burp explicitly trusts the local lab CA/certificate. Direct browser-to-gateway HTTPS similarly requires explicit trust of that lab CA. Do not globally disable TLS verification.
- The gateway certificate must identify the chosen gateway host in its SAN. Protect the lab CA private key with Windows user-level filesystem permissions. Never include it in a target image or target container; provide CA revocation/removal instructions.
- Burp must be configured to proxy to the loopback gateway only. Test request interception/modification, response inspection and repeated requests after a reset.
- Exact certificate creation/trust UX, Windows loopback binding, browser behavior and Burp upstream trust are unresolved until demonstrated on the supported Windows configuration.

## 4. First composite target: synthetic e-commerce

Deliver one coherent storefront with shared state and connected flows, including:

1. Registration, login, logout and editable customer profiles.
2. Product catalogue and product details.
3. Product search, category filtering and sorting.
4. Shopping cart, quantity changes, totals and order review.
5. Deterministic simulated checkout/payment and order creation. Never collect real card data or contact a real payment provider.
6. Customer order history and order detail.
7. Product reviews associated with products and accounts.
8. Customer support tickets/messages with optional order references.
9. Administrator dashboard for product, order, review and support-ticket management.

All records and identities are fictional synthetic data. The target's writable database/state is per environment; reset restores deterministic seed data. A mock payment service may be a second service within that environment but does not create a separate runtime architecture.

Plan scenario families across the actual workflows: authentication/session handling; customer/profile/order access control; search and review input handling; output encoding; request integrity; cart, discount, checkout and order-state business logic; support attachment/upload handling; and administrator authorization. These are planned teaching scenarios, not claims that a feature is already implemented. No scenarios are implemented in Phase 0.

## 5. Runtime security boundaries

- **Platform/control plane:** FastAPI, local SQLite, authentication, releases, session ownership, validator registry, audit metadata and hidden validation configuration.
- **Worker/provider:** Narrow lifecycle operations using trusted release IDs and typed policy. It does not expose a general Docker control API to the platform or learner.
- **Target environment:** Per-session containers, synthetic data and ephemeral writable state. No platform secrets, validator answer keys, unrestricted host mounts, Docker socket, host networking, public ports or outbound route by default.
- **Gateway:** Session-specific ingress; loopback-only in development and capability-protected at any separately approved public edge. Enforce exact service/scope and session authorization on every request, strip credentials before proxying, and never bridge learner networks.
- **Networks:** A distinct internal network per environment; only that environment's gateway can reach its target services. Block egress, cloud metadata, host management interfaces, platform database access and cross-environment traffic. Verify Windows/WSL2 behavior instead of assuming Linux firewall semantics.
- **Resources:** Apply CPU, memory, process/PID, writable storage, container-count and lifetime limits. Enforce queue and concurrency caps. Validate limits at both release publication and runtime provisioning.
- **Images and data:** Reviewed pinned images only; synthetic data only. No arbitrary learner images or builds. Reset destroys writable environment state and re-creates from the same immutable release.
- **Evidence:** Bounded and authorized evidence types/sizes; store private references and hashes, never arbitrary filesystem paths. Keep report/evidence history separate from disposable target state.
- **Validation:** Code-owned registered validator types and versions with schema-checked configuration; no `eval`, dynamic learner plugins or learner scripts. Technical outcome and report-quality rubric remain distinct. Hidden evaluation data stays in the trusted control plane.
- **Local host risk:** Local Docker isolation cannot eliminate host compromise risk. Document it; offer dedicated VM/host mode as an optional stronger boundary.

## 6. Initial resource and concurrency assumptions

These are conservative **starting assumptions for the first local profile**, not measured capacity guarantees:

| Limit | Initial assumption |
|---|---|
| Running environments | One active environment per local installation |
| Provisioning | One provisioning operation at a time; subsequent start requests queue |
| Learners per local instance | One local learner; no multi-tenant hosted use in this profile |
| Public anonymous sessions | Not enabled in development. Before public rollout, set global/per-source concurrency and rate limits; reject/queue starts at capacity. No public traffic capacity is claimed yet. |
| Simple single-service exercise | 1 vCPU, 1 GiB RAM, 1 GiB writable storage, 128 PIDs |
| Composite e-commerce application | 2 vCPU, 2 GiB RAM, 2 GiB writable storage, 256 PIDs total across its services |
| Session lease | 60 minutes, with a bounded extension to be finalized before implementation |
| Startup/readiness | Explicit bounded timeout and cleanup of partial allocations; exact seconds set during provider implementation |
| Network | No outbound traffic by default; exact per-release exceptions require review |

Docker Desktop/WSL2 itself consumes host resources, so container budgets must be validated against modest supported Windows hardware. Do not raise limits silently; benchmark and document recommended host RAM/disk before broad release.

## 7. Phase 1 acceptance criteria

Phase 1 covers typed release manifests and domain/schema validation, not a production Docker runtime. It is acceptable only when:

1. Existing app behavior, SQLite operation, student sign-in/registration and administrator authentication remain available during development; no required cloud service, external DB or mandatory registry is introduced.
2. A fake provider exercises lifecycle contracts before Docker integration.
3. Manifests reject unapproved/unpinned images, arbitrary commands, host paths/mounts, target public port bindings, invalid scope, missing resource limits and malformed validator configuration.
4. Published release content cannot be mutated; revisions create new immutable releases.
5. Public listing/detail/start authorization is limited to published releases explicitly approved for public access and marked `individual`; drafts, composite apps, blind simulations and unapproved releases are denied.
6. Public anonymous sessions use unguessable capabilities stored server-side only as hashes, scoped to one session/release, expiring and revocable. Session/evidence APIs deny ID-only and cross-session access; mutations enforce CSRF, quotas and rate limits.
7. Admin sign-in and APIs remain separate and protected by server-side role authorization and CSRF. Existing student auth code is not deleted or rewritten to produce the final public UI.
8. Hidden objectives and validator configuration are absent from learner-facing API responses, browser bundles, downloadable content, logs visible to learners and target containers.
9. Technical validation is driven only by registered versioned validator types; report-quality evaluation has a separate result and rubric.
10. Reset/stop/expiry semantics and evidence retention are explicit, idempotent and tested against the fake provider.
11. Database changes, if approved for a later implementation, are migration-reviewed and tested on a disposable copy. Tests compare existing user/lab/session/submission records before and after; anonymous sessions do not fabricate student accounts; schema changes required to represent them are decided before migration and preserve all existing rows.
12. The supported Windows development configuration and test plan for Docker Desktop/WSL2, loopback publishing, Burp interception and certificate trust are documented. Demonstrated compatibility is required before claiming local runtime support.
13. Docker integration is not enabled for learners until egress denial, host-access boundaries, resource limits, cross-session isolation and cleanup have dedicated tests on an isolated configuration.
14. Public access behavior is tested independently from public deployment: no internet-facing service is enabled until a separate deployment/threat-model approval; target service ports are never public.

## 8. Remaining technical risks and decisions

| Risk / open decision | Current position | Required resolution |
|---|---|---|
| Windows Docker Desktop networking | Docker internal networks and loopback port publishing are proposed; behavior is unverified | Test loopback binding, gateway routing, egress denial and WSL2 host isolation on supported Windows versions |
| `127.0.0.2` and Burp/browser support | Proposed distinct gateway origin | Verify browser, Burp proxy DNS behavior and Docker Desktop listener bind; select an alternate per-session `.localhost` origin only if needed and tested |
| Local container escape | Local mode shares learner's computer | Communicate residual risk and determine supported Docker Desktop hardening; optional VM mode for stronger isolation |
| Local CA lifecycle | Per-install lab CA and explicit trust model proposed | Design protected key storage, certificate issuance/rotation/revocation and removal UX |
| Gateway implementation/credential leakage | Session-bound one-time exchange and environment cookie proposed | Threat-model redirects, logs, Burp project files, cookie scope, replay, browser caching and reset races |
| Egress enforcement | Default deny required | Prove network-level enforcement on Windows; do not rely only on URL filters or application code |
| Worker trust boundary | Separate local worker process from API request handling | Define supported IPC/permissions and ensure no remote Docker TCP endpoint |
| Resource budgets | Initial values above are estimates | Benchmark target and Docker Desktop overhead on minimum supported hardware |
| SQLite and worker coordination | Single local API/worker instance initially | Define locking, crash recovery and outbox lease behavior; multi-process local mode is not assumed |
| Evidence storage and retention | Metadata in SQLite, evidence outside public static roots | Select local private storage path, size limits, retention and deletion semantics before implementation |
| Reset/progress semantics | Reset recreates clean target and preserves prior reports | Confirm whether objective progress resets per attempt or retains best score |
| Composite target implementation | Functional synthetic store is required | Choose target app framework/data store and define image build/offline distribution; no real payment integration |
| Hidden validator design | Trusted registry and control-plane secrets | Define review process for validator versions and ensure no answer leakage through errors/telemetry |
| Anonymous session data model | Public individual labs need sessions without creating fake student accounts; existing `LabSession.user_id` schema may assume an account | Choose a data-preserving model for anonymous principals/capability hashes; test SQLite migration on a disposable copy before approval |
| Public abuse/capacity | Anonymous lab starts can consume CPU, memory, storage and evidence capacity | Define per-source/global start limits, concurrency, quotas, TTL, rate limiting, evidence limits and abuse response before public rollout |
| Public edge/runtime topology | Public lab access is an authorization requirement, but a public service and gateway topology is not approved by this decision | Separately approve TLS termination, edge protection, runtime placement/network boundaries and operational controls before internet exposure |

## 9. Approval boundary

Approval of this record authorizes planning and subsequent implementation proposals only; it does not itself authorize database migration, Docker installation, runtime exposure, or changes to the currently running application. The public anonymous-lab policy supersedes the earlier local-only final-access policy, while development remains local and authenticated. It does not authorize internet deployment. Before code work, submit a Phase 1 implementation plan and migration design for approval. Before Docker work, validate the Windows network and gateway assumptions on an isolated test configuration.
