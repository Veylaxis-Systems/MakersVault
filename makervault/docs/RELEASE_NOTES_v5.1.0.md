# MakersVault v5.1.0

**October 31 home beta:** `v5.1.0-beta.2` / `6f4c61a` (schema 19), with matched
amd64 API/web images, six bridge cross-builds, checksums and SBOMs. The numbered
Docker beta is deployed for owner review; `latest` is unchanged.
See the [current checklist](RELEASE_READINESS_2026-10-28.md)
for evidence, native-platform limits and the owner's time-limited upstream-risk
acceptance. These stable-release notes remain a draft; no stable release is published.

**Local changes after beta.2 (not yet deployed):** Password-change fields now have
individual show/hide controls and live confirmation feedback. Submission stays
disabled until the new passwords match; existing password requirements remain.

MakersVault v5.1.0 is a confidence release: faster library browsing, clearer
organization, safer self-hosting, and richer workshop context without turning the
vault into a slicer, printer controller, or multi-user cloud service.

## Highlights

- Bounded persistent model/LightBurn previews use static thumbnails on repeat visits
  and show durable fallback/retry states instead of freezing the library.
- Startup reconciliation no longer rewrites already-current cached previews,
  avoiding unnecessary database-write contention during login on slower storage.
- Nested folders, breadcrumbs, incremental loading, folder-path search, and visible
  bulk move/tag/download workflows scale to larger libraries.
- Human-readable folder-scoped model names, creator/collection/tags/notes,
  configurable storage templates, supporting documents, and prepared-print summaries
  keep useful context with each model.
- Prepared toolpaths remain hidden behind summary and slicer handoff. MakersVault does
  not slice files or send jobs to a printer.
- Uploads display byte-weighted transfer progress, saved/failed counts and a
  separate finalizing state; large batches do not require extra thumbnail work.
- Windows/Linux printer-preset import supports Bambu Studio, OrcaSlicer and
  PrusaSlicer through the workstation bridge. Explicit connection, matching-code,
  read, selection, preview/send and server-save approvals keep local files and
  account secrets out of the vault. Presets have immutable, reviewable snapshots.
- Project Make Plate places selected STL revisions and quantities on a saved
  printer bed, checks boundaries/exclusions/height, supports manual placement and
  rotation, and saves versioned recipes. Export produces editable, unsliced
  multi-object 3MF with source scale preserved and exact-file slicer handoff.
- Mounted-library scans are deliberate, restartable, observable, and explicit about
  managed-copy versus externally owned index-in-place content.
- Production auth, browser/host boundaries, remote import, archives/uploads/images,
  free-space reserve, mounted paths, and workstation handoff fail safely under
  explicit limits.
- Persistent identities use Argon2id credentials and revocable cookie sessions.
  Three fixed shared-vault roles now map to deny-by-default server permissions;
  Viewer remains read/download/export/handoff-only, Member manages recoverable
  shared content, and Administrator owns settings, durable jobs, and irreversible
  deletion. Administrators can create and manage accounts with temporary-password
  replacement, affected-session revocation, recent password confirmation, and
  last-Administrator protection.
- Mandatory durable audit records cover login outcomes, identity/session
  administration, settings/jobs, content changes and imports, exports, handoff,
  Trash/permanent deletion, and audit reads without storing bodies, query strings,
  passwords, tokens, filenames, notes, URLs, or filesystem paths. Administrators
  can review cursor-paginated outcomes in Settings.
- Optional password-plus-passkey MFA uses origin-bound WebAuthn ceremonies while
  retaining the password as the first factor. Users manage their own credentials;
  Administrators can stage Require Administrators or Require Everyone only after
  targeted accounts enroll, and can explicitly reset another account's MFA without
  changing its password.
- Ordered additive migrations, stopped matched backups, clean recovery, and exact
  rollback are source-owned and tested.
- Remote-import hardening uses strict IDNA2008 hostname validation and one
  canonical destination across DNS, HTTP Host, TLS and redirects. Locked language
  dependencies, Go and stable native packages have been refreshed. Language audits
  report no findings; upstream image residuals remain explicitly recorded and
  time-limited, not hidden by a clean-scan claim.

## Upgrade requirements

Current local Docker hardening enables no-new-privileges and explicit capability
allowlists. The API drops all capability sets before serving requests; web runs
without capabilities. Startup ownership and trusted offline recovery remain
supported, without new upload/library or container resource limits. Custom
deployments must retain equivalent controls; native findings are not waived.

Upgrade API, web, and bridge as one matched release. Do not use `latest`. Before
pulling images, follow the tested
[v5.1 upgrade procedure](https://github.com/GhostLabs-ent/MakersVault/blob/v5.1.0/makervault/docs/UPGRADE_V5.1.md)
and create an off-host verified archive using
[Backup and Recovery](https://github.com/GhostLabs-ent/MakersVault/blob/v5.1.0/makervault/docs/BACKUP_AND_RECOVERY.md).

The candidate schema is version 19. Existing model bytes are not rewritten merely by
applying its additive migrations. Production deployments must provide a unique
administrator password and a distinct random signing secret. Changing the signing
secret invalidates old browser sessions and pending authentication ceremonies but
does not remove vault data. Passkey use additionally requires one stable HTTPS RP ID
and exact origin as documented in the secure-deployment guide.

Unusual internationalized import hostnames that require Unicode case/compatibility
mapping or contain malformed labels are now rejected. Valid canonical Unicode and
punycode hosts remain supported; stored URLs and original model bytes are unchanged.

## Artifacts and verification

- API image: `shotgunwilly555/makersvault-api:v5.1.0`
- Web image: `shotgunwilly555/makersvault-web:v5.1.0`
- Bridge binaries: Linux, Windows, and macOS on amd64 and arm64
- `SHA256SUMS`, per-artifact SPDX JSON SBOMs, and `release-manifest.json`
- GitHub/Sigstore provenance for checksummed files and image digest/SBOM attestations

These are the intended published artifacts; local assembly does not create remote
attestations or registry tags. Publishing follows owner review and GitHub setup.

Verify downloaded files with `sha256sum --check SHA256SUMS`. Image and file
attestations can be verified with the GitHub CLI against this repository.

## Recorded release-candidate performance

The historical Gate 5 repeatable 20-file preview corpus totals 66,037,534 bytes and covers small,
medium, large, multipart, multiplate, image-heavy, malformed, STL, OBJ, 3MF, and
STEP inputs. In the headless Chromium release-image run, cold cards appeared in
361 ms and settled in 5.16 s with at most one original-file request active. The warm
run showed cards in 135 ms, issued 14 static-thumbnail requests and zero original
model requests, and recorded zero long tasks. An explicit detail preview completed
in 269 ms; the LightBurn preview also made zero warm source requests.

The 600-asset/104-folder organization workflow passed in Chromium 151, Firefox 153,
and WebKit 26.5. Chromium enforced the deterministic performance budgets (347 ms to
first cards, 139 ms to load the next page, 99 ms exact search, and 102 ms folder
open); Firefox and WebKit ran the same functional assertions and recorded their
timings without treating headless software/container startup as an end-user hardware
benchmark. See [Gate 5 evidence](evidence/gate-5/RESULTS.md) for the full matrix.

## Intentional boundaries

New macOS workstation printer-preset discovery, import and refresh are deferred
from v5.1 by [owner decision](evidence/gate-13/MAKE_PLATE_MACOS_DEFERRAL.md). Existing
Mac model-file opening remains unchanged. Browser Make Plate and Windows/Linux
preset import are implemented. Native Windows CLI round trips preserve geometry
in installed Bambu 02.08.02.61, portable Orca 2.4.2 and Prusa 2.9.6; Linux consumer
checks are separately recorded. This does not certify native GUI rendering,
automatic printer selection, ARM-native execution or every slicer version.

v5.1 does not add manual thumbnail uploads, account self-registration, private
libraries or per-object ACLs, passwordless/TOTP authentication, recovery codes, API
keys or OIDC/SSO, slicing or printer control, automatic STEP card previews,
continuous NAS watching, or server-wide “select every match.” See the complete
[Known Limitations](https://github.com/GhostLabs-ent/MakersVault/blob/v5.1.0/makervault/docs/KNOWN_LIMITATIONS.md).

The full change inventory is in
[CHANGELOG.md](https://github.com/GhostLabs-ent/MakersVault/blob/v5.1.0/CHANGELOG.md).
