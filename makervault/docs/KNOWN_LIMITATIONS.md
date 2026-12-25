# MakersVault Known Limitations — v5.2

Allow time for the first startup after an upgrade. On slow storage, computing
file hashes and filling in missing metadata can delay sign-in and browsing.
Keep a [matched backup](BACKUP_AND_RECOVERY.md) of the stopped database and
managed storage before upgrading.

Portable imports require a private staging directory that can be renamed.
Copy the verified result into empty, stopped Docker volumes. Importing directly
over the storage mount point is unsupported.

## Identity and access

- Administrators can create and manage persistent local accounts with three fixed
  shared-vault roles, temporary-password reset, and last-Administrator protection.
  Public registration, invitations/email reset, username rename, account deletion,
  custom roles, passwordless login, TOTP, recovery codes, OIDC/SSO, API keys,
  private models, and per-model ACLs remain unavailable. Password-plus-passkey MFA
  is optional by default and requires one stable HTTPS RP/origin configuration. The
  environment credential is one-time bootstrap input, not an online password-change
  or recovery mechanism.
- Required passkey policy is deliberately staged. Every enabled targeted account
  must enroll first; Require Everyone must be lowered to Optional while a new enabled
  account is onboarded. Live Administrator MFA reset applies only to another
  non-required account, revokes its sessions, and does not change its password.
- Browser authentication uses revocable HttpOnly cookies and no tokenized file URLs.
  Production requires HTTPS; non-Secure cookies exist only in explicit development
  and test modes.
- Raw restore and stopped-instance Administrator recovery revoke every browser
  session; raw restore also consumes pending passkey ceremonies. There is no
  online/email/code recovery: emergency recovery requires a stopped instance, an
  exact verified pre-change backup, and an existing account.
- Durable audit is mandatory and Administrator-readable, but this slice has no
  audit deletion or retention setting. Events remain in SQLite and raw backups
  indefinitely; portable `.mvault` archives deliberately exclude them.
- Login/passkey throttling is bounded and process-local for the supported single API
  process.

## Files, previews, and workshop actions

- Users do not upload thumbnails. MakersVault reuses embedded/generated thumbnails
  and shows a stable fallback when bounded preview work is unsafe or unsuccessful.
- Large model cards, including STEP/STP, can use the detail limits once after
  smaller previews finish. The grid must remain open for the browser to process
  queued work. Files beyond those limits may need a local CAD viewer.
- Fabrication previews show one file at a time. Small drill marks and thin lines
  are enlarged for readability. Some Gerber features, including clear polarity,
  incremental coordinates, step-and-repeat and certain aperture macros, can
  prevent previews. Use a CAM viewer to check dimensions and layer alignment.
  Symbol libraries show a sample. Job and settings summaries do not load linked files.
- Complex/malformed 3MF and mesh files may remain paused or unavailable under the
  configured resource policy; an individual retry still has a finite budget.
  Multipart/build-transform regressions have representative automated coverage,
  but the owner's original failing 3MF was not available for qualification.
- Preview processing budgets are smaller than upload limits. Policy version 2
  revisits old failed states once and retains cached thumbnails; repeated reloads
  do not bypass safeguards or force successful previews to regenerate.
- Prepared G-code is hidden behind the prepared summary/handoff contract. MakersVault
  does not slice, validate machine safety, send printer jobs, or control printers.
- Supporting files are grouped with an Artifact; current Project relationships
  follow the accepted bounded vocabulary, not an arbitrary document graph.
- KiCad recognition runs on uploads and new revisions. Older ZIPs are not
  rescanned at startup. Include one modern `.kicad_pro` and a matching board
  or schematic beside it. The limit is 4,096 entries and 512 MiB expanded,
  subject to tighter server limits. Unsupported ZIPs remain ordinary downloads.
- KiCad previews approximate the drawing in 2D. Check layers, fills, symbols
  and fabrication output in KiCad. The bridge opens selected design files
  from a trusted archive in a fresh local directory. External libraries must
  be available locally. Upload a new archive to save edits in the vault.
- FreeCAD/Inkscape file actions are available for matching content, but a general
  CAD preference selector and a qualified Fusion adapter are deferred.

## Organization and history

- Ordinary deletion moves Artifacts to recoverable Trash; permanent deletion remains
  an explicit Administrator action and historical revisions cannot be erased one by
  one.
- “Select every server match” is deferred; bulk actions operate on explicitly loaded
  and selected IDs.
- Artifact history is linear and immutable: restoring an old revision creates a new
  current revision rather than rewriting history. Project relationships use the
  bounded accepted vocabulary and same-active-Project rules, not an arbitrary graph.
- SHA-256 matches are suggestions and integrity evidence; MakersVault never silently
  merges or deletes duplicate content.
- Model-name uniqueness is folder-scoped. External no-copy files cannot be renamed
  because MakersVault does not own their bytes.
- Project removal affects only membership; library Trash affects the shared model.
  The add-existing folder picker pages through candidates rather than loading the
  entire library at once.
- Default Trash retention reclaims space when a managed write needs the configured
  storage reserve, not only after the disk is completely full. `Never` disables
  automatic purging and can cause new writes to be refused when space is low.

## Mounted and imported content

- Mounted scanning is deliberate/restartable, not a continuous NAS watcher. It has
  no live per-file event stream or sophisticated exclusion language.
- Index-in-place bytes are outside MakersVault backups. Restore/remount them at the
  same container-visible paths; absent sources remain unavailable without blocking
  managed files.
- Index-in-place content can be hashed and report available, missing, or changed
  state, but MakersVault does not repair, overwrite, or relocate the external source.
- Remote import supports public HTTP(S) destinations only. Private-network URLs,
  outbound proxy routing, and arbitrary credential forwarding are unsupported.

## Backup and deployment

- The raw recovery archive is an operator backup for the canonical Compose layout;
  portable `.mvault` v2 is a separate secret-free logical export/clean-import format,
  not an in-place disaster-recovery replacement.
- Raw server-backup archives contain `.env` secrets and are not encrypted. Mode
  `600`, off-host access controls, and encryption-at-rest are operator
  responsibilities. `.mvault` is secret-free content interchange, not a public-data
  format; private designs and source paths still require protection.
- SHA-256 inventories detect corruption but are not signatures. The release workflow
  defines separate GitHub/Sigstore attestations; no later local build is certified
  or published merely because the static workflow contract passes.
- Server backup includes keyed session rows and public passkey state but excludes the
  browser's cookie value, preferences, and workstation bridge configuration/cache.
  Restore revokes copied sessions and consumes pending ceremonies before exposure.
- Direct public exposure of the API or web port is unsupported. MakersVault does not
  provision TLS certificates or emit HSTS for mixed LAN/proxy deployments.

## Platform scope

- Printer preset discovery, import and refresh require a Windows or Linux
  workstation. On macOS you can still open supported files locally and use
  Make Plate in your browser with existing presets.
- Release bridge binaries target Linux, Windows, and macOS on amd64/arm64, but actual
  slicer/engraver discovery and protocol registration vary by installed application
  and operating-system policy.
- The bridge is workstation-local and must be upgraded with the server/web release.
- Linux Flatpak discovery covers the known Bambu Studio, OrcaSlicer, PrusaSlicer and KiCad
  IDs after native/configured executable checks. This does not discover or authorize
  printer-profile reads; Flatpak/custom profile paths require explicit local
  folder selection. Bounded tests and installed Bambu discovery were verified;
  no new interactive slicer launch was performed in the December 8 batch.
- Preset geometry completeness is not printer readiness. Portable public-bundle
  qualification does not establish automatic installed-directory discovery for
  every Orca/Prusa version. Unsupported/custom layouts require explicit folder
  selection. Actual printer selection and safe settings remain the user's slicer task.
- Make Plate accepts selected STL revisions, not general STEP/3MF input conversion.
  Packing is conservative, not advanced nesting, automatic supports/orientation or
  multi-plate splitting. A saved preset supports planning without the bridge;
  import/refresh and local-app launch still need the workstation bridge.
- Windows native CLI geometry checks cover Bambu 02.08.02.61, Orca 2.4.2 and Prusa
  2.9.6. Native GUI rendering, physical printing, auto-selection of printer/settings,
  signing/notarization and ARM-native execution were not established by those checks.
- Automated workflows cover Chromium, Firefox and WebKit. The December Project
  feedback checks also cover desktop and mobile viewport sizes; those are not
  physical-device touch or assistive-technology tests. v5.2 does not claim dedicated
  mobile/touch optimization or formal
  assistive-technology certification; the primary workshop experience remains a
  modern desktop-class browser.

See [Upgrade to v5.2](UPGRADE_V5.2.md) and
[Backup and Recovery](BACKUP_AND_RECOVERY.md) before deployment changes.
