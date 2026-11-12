# ADR-0007: No-config identity detection from OpenAPI securitySchemes

**Status:** Accepted  
**Date:** 2026-11-11  
**Deciders:** Pawan, Rafi  
**Task:** S2-B-02 (FR-11)

## Context

In S1-B-04, `writeskew` required an explicit `[auth]` block in `writeskew.toml` (`header` template and `users` SQL query) whenever a target application needed authenticated request copies. Requiring manual configuration for common FastAPI authentication setups conflicts with the PRD's zero-config goal.

Many FastAPI services publish their authentication contract directly in `/openapi.json` via `components.securitySchemes`. However, automatically fetching credentials or generating users introduces sharp safety risks: a tool must not read real developer secrets, leak tokens to third-party OAuth providers, dump real user password hashes, or silently run unauthenticated bursts that misreport race bugs as safe.

## Decision

We will infer request identities automatically when `[auth]` is omitted in `writeskew.toml` by inspecting the app's OpenAPI specification and bounded local metadata, while keeping explicit `[auth]` as an authoritative override and raising `MissingAuthConfigError` with `[auth]` setup instructions for anything unsupported.

### Precedence and supported cases

1. **Explicit `[auth]` configured (unchanged):** Whenever `writeskew.toml` (or the driver `Handoff`) provides both `header` and `users`, existing SQL-based user querying and `clone_users` behavior runs unchanged with zero OpenAPI auth requests.
2. **No security scheme referenced by any operation:** If no operation effectively references a security scheme (including unused `securitySchemes` entries or operations overriding global `security` with `[]`), `identities()` logs at `INFO` level and returns empty headers `[{} ...]` without warning.
3. **OAuth2 password flow (`type: "oauth2"`, `flows.password.tokenUrl`):**
   - `tokenUrl` must be relative or match the sandbox `base_url` scheme and host. External hosts are rejected before any HTTP request is issued.
   - User creation happens strictly in the `seed()` phase (up to `plan.users` deterministic synthetic users `writeskew-user-<n>@example.com`), before `snapshot()`, so synthetic accounts survive per-burst `restore()` cycles.
   - Provisioning uses a discoverable sign-up route first (`POST /signup`, `/register`, `/users`, or suffix thereof such as `/api/v1/users`, accepting JSON `email` + `password` and no unknown required fields).
   - If no usable sign-up route exists, direct `public.users` insertion runs only when the table has a simple insertable shape (no composite PK or unsupported `NOT NULL` columns without defaults) and the existing password hash format is detectable from a single 16-character prefix (`SELECT left(<col>, 16) FROM "public"."users" WHERE <col> IS NOT NULL LIMIT 1`) as Django `pbkdf2_sha256$` or Passlib `$pbkdf2-sha256$`. Otherwise DB seeding is skipped cleanly.
   - `identities()` performs login only (`same-user` reuses user 0's token across all `n` copies; `many-users` obtains `n` distinct tokens) and emits `Authorization: Bearer <token>`.
4. **Header API key (`type: "apiKey"`, `in: "header"`):**
   - Resolves a non-placeholder value exclusively from `<app_dir>/.env.example` (forwarded to the driver via the optional `Handoff.env_keys` field).
   - Reuses that fixed key across all copies; in `many-users` mode, emits a warning that distinct users are not possible with a static key.
5. **OpenAPI unreachable or invalid JSON:** Preserves prior S1-B-04 fallback behavior (`MissingAuthConfigError` when `needs_auth=True`; warning containing `[auth]` instructions and a note that detection failed, with `{}` headers, otherwise).

### Unsupported schemes (fail loudly)

Any scheme outside the supported set raises `MissingAuthConfigError` containing both the exact `[auth]` snippet from `missing_auth_error_message()` and a single line naming what was detected and why it cannot be automated:

- HTTP schemes (`bearer`, `basic`) without a `tokenUrl`
- Other OAuth2 flows (`authorizationCode`, `implicit`, `clientCredentials`)
- `openIdConnect`
- `apiKey` in `query` or `cookie`, or header `apiKey` whose `.env.example` value is missing or a placeholder
- Multiple/conflicting referenced security schemes
- External `tokenUrl` pointing outside `base_url`
- OAuth2 password flow with no usable sign-up route and an empty `users` table, non-simple schema, or non-PBKDF2 hash (`bcrypt`, `argon2`, `scrypt`, plaintext, or unknown)

### Why we never read real credentials

- **Never read `.env`:** `.env` holds real local developer tokens, database passwords, or staging/cloud secrets. Reading only `.env.example` ensures only intentionally shareable template/dev values can ever be picked up.
- **Never contact external `tokenUrl` hosts:** An OpenAPI spec from an arbitrary app might reference an external OAuth issuer (`https://auth.example.com/...`). Rejecting cross-host `tokenUrl` values before any network call prevents accidental requests or credential transmission outside the sandbox network (defense-in-depth alongside Docker's `internal: true` network).
- **Never read full password hashes or real user records:** DB fallback inspects schema metadata plus at most one 16-character prefix (`SELECT left(<col>, 16) ... LIMIT 1`) purely to identify PBKDF2-SHA256 syntax, never loading full hashes, emails, or PII.
- **No secret leakage in diagnostics:** Derived throwaway passwords, `.env.example` values, and bearer tokens are excluded from exceptions, warnings, and logs.

## Options considered

| Option | Outcome | Reason |
|---|---|---|
| Keep manual `[auth]` required for all apps | Rejected | Forces boilerplate configuration even on standard FastAPI `OAuth2PasswordBearer` apps. |
| Inspect OpenAPI + `.env.example` + 16-char hash prefix fallback | Accepted | Covers zero-config OAuth2 and static dev API keys while enforcing strict host, `.env`, and hash-prefix boundaries. |
| Read `.env` or import app password-hashing modules / clone existing bcrypt hashes | Rejected | Risk of reading real secrets from `.env`, executing untrusted app code, or reusing real users' credentials across copies. |

## Consequences

- Standard FastAPI apps using `OAuth2PasswordBearer` + `/signup` (or `/register`, `/users`, or PBKDF2 `users` rows) or `.env.example` API keys obtain request identities without `[auth]` in `writeskew.toml`.
- Host-side `DockerSandbox` runs OpenAPI and `/token` HTTP requests inside the `driver` container over the internal Docker network, while `DriverSandbox` executes `urllib` directly inside the container; all HTTP calls remain injectable via `http_requester` for deterministic unit testing without Docker.
- In `pipeline.py`, per-target scanning runs `seed -> snapshot -> identities -> restore`, keeping seeded OAuth2 users across restores; `discovery.dry_run` still calls `identities(1, same-user)` earlier before any `seed()` call, so apps starting with zero pre-existing users require pre-seeding user 0 before `dry_run` if full unseeded `writeskew scan` is used in a future pipeline update.
