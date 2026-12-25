# MakersVault v5.2.0

MakersVault v5.2.0 improves library browsing, organization and self-hosted workshop
workflows. It adds richer model context and plate planning while leaving slicing
and printer operation to your local tools.

**Before upgrading**, [back up the database and managed storage together](https://github.com/Veylaxis-Systems/MakersVault/blob/v5.2.0/makervault/docs/BACKUP_AND_RECOVERY.md).
Use the [v5.2.0 release assets](https://github.com/Veylaxis-Systems/MakersVault/releases/tag/v5.2.0) for the matching workstation bridge.

## Highlights

- Solid parts keep their surfaces in generated STL, OBJ and 3MF thumbnails.
  Older generated images refresh as you browse in **Automatic** mode or
  when you select **Refresh preview** in **On demand** mode.
- Drag a folder onto another folder to move its entire branch. Drop it on
  **All files** to return it to the root. **Move folder…** in the folder menu
  also lets you search for a destination.
- Archive one KiCad project folder or keep its ZIP intact. Preview PCB sides
  and schematic sheets, then open a fresh local copy with the updated bridge.
  Upload an edited archive through **Version history** to save another revision.
- The library and project grids load the next page automatically near the last
  row. Selection persists, and a failed request offers **Retry**.
- Bounded persistent model/LightBurn previews use static thumbnails on repeat visits
  and show durable fallback/retry states instead of freezing the library.
- Startup reconciliation no longer rewrites already-current cached previews,
  avoiding unnecessary database-write contention during login on slower storage.
- Nested folders, breadcrumbs, incremental loading, folder-path search, and visible
  bulk move/tag/download workflows scale to larger libraries.
- Project **Add existing items** browses expandable folders with bounded pages and
  cross-library search. **Remove from Project** unlinks membership only; the library
  action is explicitly **Move to library Trash**.
- STEP/STP cards generate cached thumbnails in Automatic mode. Interactive
  conversion still runs on demand without enabling JavaScript `unsafe-eval`.
- Smaller queued models render first. Cards paused by first-pass resource
  limits can now generate thumbnails after the regular queue clears, including
  existing library files. Operators can disable this with `PREVIEW_DEFERRED_MODELS=false`.
- Standalone Gerber layers, drill files, KiCad footprints and symbol libraries
  have visual previews. Gerber jobs and KiCad settings have summary cards.
- The 3MF reader handles object-local indices, multipart
  assemblies, units and transforms. Complex or unsupported files can still
  require a local viewer.
- Preview deadlines include downloads, cancellation releases stalled jobs, and
  in-memory snapshots distinguish revisions. Policy version 2 reconsiders old failed
  previews once while keeping successful cached thumbnails.
- Password-change fields have individual show/hide controls and live confirmation
  feedback. Submission remains disabled until the new passwords match.
- Linux bridge discovery supports known Bambu Studio, OrcaSlicer and PrusaSlicer
  Flatpak installations, with native/configured executables taking precedence and
  scoped document-portal file handoff. Preset reading remains separately approved.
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
  dependencies, Go and native packages have been refreshed.

## Security review

The bridge now builds with Go 1.26.12. Source developers should reinstall
web dependencies with `npm ci` to pick up the Vite and CSS parser fixes.
Vite development and preview servers default to localhost. Set
`VITE_ALLOWED_HOSTS` for any additional development hostnames you control.
The Docker web image serves static assets through Nginx.

Review security findings against the exact image digests you deploy.
Keep authentication enabled and use the restricted runtime settings in
the supplied Compose files.

## Upgrade requirements

Current local Docker hardening enables no-new-privileges and explicit capability
allowlists. The API drops all capability sets before serving requests; web runs
without capabilities. Startup ownership and trusted offline recovery remain
supported, without new upload/library or container resource limits. Custom
deployments must retain equivalent controls; native findings are not waived.

Upgrade API, web, and bridge as one matched release. Do not use `latest`. Before
pulling images, follow the tested
[v5.2 upgrade procedure](https://github.com/Veylaxis-Systems/MakersVault/blob/v5.2.0/makervault/docs/UPGRADE_V5.2.md)
and create an off-host verified archive using
[Backup and Recovery](https://github.com/Veylaxis-Systems/MakersVault/blob/v5.2.0/makervault/docs/BACKUP_AND_RECOVERY.md).

MakersVault v5.2.0 uses schema 19. Its additive migrations preserve existing
model bytes. Production deployments must provide a unique
administrator password and a distinct random signing secret. Changing the signing
secret invalidates old browser sessions and pending authentication ceremonies but
does not remove vault data. Passkey use additionally requires one stable HTTPS RP ID
and exact origin as documented in the secure-deployment guide.

Keep `PREVIEW_POLICY_VERSION=2` when upgrading to v5.2.0. If an older
`.env` explicitly sets `1`, update that override so old failed preview states can
be reconsidered once. Eligible older mesh thumbnails refresh as you browse
in **Automatic** mode. Embedded previews stay intact.

Unusual internationalized import hostnames that require Unicode case/compatibility
mapping or contain malformed labels are now rejected. Valid canonical Unicode and
punycode hosts remain supported; stored URLs and original model bytes are unchanged.

## Artifacts and verification

- API image: `shotgunwilly555/makersvault-api:v5.2.0`
- Web image: `shotgunwilly555/makersvault-web:v5.2.0`
- Bridge binaries: Linux, Windows, and macOS on amd64 and arm64
- `SHA256SUMS`, per-artifact SPDX JSON SBOMs, and `release-manifest.json`
- GitHub/Sigstore provenance for checksummed files and image digest/SBOM attestations

Verify downloaded files with `sha256sum --check SHA256SUMS`. Image and file
attestations can be verified with the GitHub CLI against
[Veylaxis-Systems/MakersVault](https://github.com/Veylaxis-Systems/MakersVault).

## Platform support

Import and refresh printer presets on Windows and Linux. On macOS, use the
bridge to open supported files or plan plates in the browser with saved presets.
Verify the layout, printer and print settings in your slicer before printing.

v5.2 does not add manual thumbnail uploads, account self-registration, private
libraries or per-object ACLs, passwordless/TOTP authentication, recovery codes, API
keys or OIDC/SSO, slicing or printer control,
continuous NAS watching, or server-wide “select every match.” See the complete
[Known Limitations](https://github.com/Veylaxis-Systems/MakersVault/blob/v5.2.0/makervault/docs/KNOWN_LIMITATIONS.md).

The full change inventory is in
[CHANGELOG.md](https://github.com/Veylaxis-Systems/MakersVault/blob/v5.2.0/CHANGELOG.md).
