# RedOps Arena Phase 5 Web VAPT Labs

This directory contains five first-release deliberately vulnerable lab applications.

## Labs

1. `sql-injection`
2. `reflected-stored-xss`
3. `idor-access-control`
4. `auth-session`
5. `file-upload`

Each lab has:

- A versioned strict `manifest.json`
- A real FastAPI HTTP application
- A Dockerfile
- Beginner/intermediate difficulty metadata
- Learner instructions
- Evidence requirements
- Remediation guidance
- OWASP references
- A server-side session challenge validator

Challenge flags are never stored in images or public manifest data. Session flags are derived server-side only.

## Build model

Build each reviewed image under the approved registry prefix and pin the immutable digest in the manifest:

```text
redops.local/redops-labs/<lab>:<version>@sha256:<digest>
```

Do not use unpinned public images in published releases.

## Isolation

These applications are intentionally vulnerable. Run them only through RedOps Arena's authenticated gateway and session-bound Docker network. Never expose them directly on the platform host or public port.

## Reset

Reset recreates container state from the approved image and deterministic lab seed state. Platform findings and evidence metadata remain retained.
