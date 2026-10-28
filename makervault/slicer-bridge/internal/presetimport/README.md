# Scoped printer-preset transfer

Inactive production foundation for ADR 0020. No file reader, session-cookie access,
configuration writes, default browser launch, slicer invocation or main dispatch.

`Parse` accepts only the version-1 `makersvault-open://import-presets` action with
one canonical HTTPS `/api/preset-imports/<uuid>` endpoint, one known adapter and
one bounded capability. No arbitrary path, callback, fragment or duplicate fields.
The immutable request's private fields cannot be serialized into public JSON.

`New` generates a fresh verifier/challenge and operation matching code without
network activity. The owner must obtain explicit consent before `Claim`. `Status`
is limited to the same operation; `Submit` rechecks approved state and wraps only
the exact reviewed candidate-array bytes. Identical retries are permitted after
an attempted submission; changed bytes fail. This client has no commit authority.

Transport uses system-verified TLS 1.2 or newer, no ambient proxies, redirects,
cookies or compression, bounded dial/header/body time and size, and a five-minute
operation context. Responses must match request ID, adapter, origin, matching code
and the original expiry. Duplicate/unknown/case-aliased JSON fields, invalid UTF-8,
deep objects and oversized responses fail closed. Errors are fixed reason codes,
never remote bodies or capability-bearing URLs. `Close` interrupts active HTTP
before clearing retained submission/verifier references; no secure erasure claim.

Tests use disposable loopback TLS servers and all three shared candidate goldens.
The test binary's private `--preset-api-fixture` mode accepts a disposable test CA
through stdin for the isolated Go/Python HTTPS drill. This hook and CA override
do not exist in the production package API or executable. Browser/local consent,
API authorization, native platform behavior and final activation remain separate
qualification obligations; passing this package alone does not deliver Make Plate.
