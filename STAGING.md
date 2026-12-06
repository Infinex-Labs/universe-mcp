# Private Universe MCP staging entrypoint

This is a **local, authenticated staging candidate**, not a deployed service or hosted Claude verification. The normal `server.py` stdio command is unchanged and only its local loopback HTTP option should be used without an authorization layer.

## What the staging server enforces

- Only a configured HTTPS resource URL ending in `/mcp` and its canonical host are accepted. Set TLS at the private ingress, preserve the canonical Host, and do not trust client-supplied forwarding headers. Keep the storage instance and unauthenticated route inaccessible from the internet.
- An external authorization server issues RS256 JWT access tokens with the `at+jwt` header type, a pinned public `kid`, the exact `iss`, the exact string `aud` equal to the MCP endpoint, a finite allowlisted `sub`, the `universe:read` scope and integer lifetime claims (15 minutes maximum). No dynamic key fetch, registration, sign-in UI, or issuer inside this app.
- The [MCP protected resource metadata](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) route publishes the configured authorization server. Missing or invalid credentials return 401; an otherwise accepted token with insufficient scope returns 403. Authentication is checked on each request; bearer headers are not passed to tools or upstream providers.
- Records and generated artifacts use directories partitioned by verified issuer and subject. Dated public catalogue caches may be shared; protected data and local FIRMS/CDO credentials are disabled for staging. Responses are not publicly cached. Rate budget is per signed identity, within one worker process.
- Do not use this app for public or multi-replica hosting yet. Process-local rate limits, filesystem partitions, per-artifact expiry, and a closed subject list are staging controls, not distributed quota, tenant deletion, operational monitoring, audit retention, or provider data-rights clearance.

## Local operator launch

Create a trusted configuration file outside the source tree. Its JSON keys are:

| Key | Meaning |
|---|---|
| issuer | Canonical HTTPS issuer URI, exactly as used in signed access tokens |
| resource | Canonical HTTPS URI ending in `/mcp`, exactly as used in `aud` |
| allowed_subjects | One to 100 identity-provider `sub` strings authorized for this staging service |
| public_keys | Object mapping trusted `kid` values to PEM-encoded RSA **public** keys (2048+ bits) |
| requests_per_minute | Optional integer per-subject budget, 10–240, default 45 |

Supply only public signing keys here, never private keys or provider credentials. Rotate them by updating the trusted file and restarting; allow old and new *public* keys during a planned rotation. Use a dedicated writable directory and a single worker; a reverse proxy is outside this project.

    UNIVERSE_STAGE_CONFIG=/trusted/path/to/staging.json \
    UNIVERSE_DATA_DIR=/private/path/to/universe-data \
    python -m uvicorn stage_app:from_env --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers

Check locally with `python tests/smoke_staging.py` and `python -m unittest discover -s tests -v`. The smoke test uses a throwaway signer and actual MCP tool and resource calls over the ASGI transport. It proves neither a real issuer nor public TLS/client compatibility.

## Before a hosted Claude smoke test

An authorized staging host and OAuth issuer still need to be chosen. Configure the issuer's metadata, compatible client registration and Authorization Code flow with PKCE, agreed redirect URI, resource-audience binding, and the required scope. Verify from the approved HTTPS endpoint that Claude discovers metadata, authorizes with a real test principal, refreshes/re-authenticates correctly, discovers tools and reads one derived artifact. Repeat with a second allowed identity and verify isolation. Record client/version and endpoint in release evidence without saving tokens. Do not mark the remote release test passed based on a local SDK request.

The staged Gaia DR3 and Gaia VizieR routes are link-only, even when a
client explicitly requests noncommercial use. An ESA archive account
does not grant a hosted redistribution or commercial license. The local
noncommercial catalogue tools do not change this policy.
