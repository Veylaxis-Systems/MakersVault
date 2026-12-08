# MakersVault v5.1 release readiness

**Status: `v5.1.0-beta.2` published and deployed; owner home beta review pending.**
The owner accepted the local UI review and authorized a
numbered Docker Hub beta and home-server deployment on October 31. This does
not authorize `latest`, a stable release, a Git push or a GitHub release.
The owner explicitly accepted today's two additional upstream CVEs for the beta
under the November 13 expiry. The home vault runs digest-pinned beta.2 images on
verified cloned data; the original unmigrated volumes are retained. Contributor changes and final release approval
remain with the owner.

This checkpoint supersedes older “next: owner hands-on testing” instructions.
The owner requested automated checks instead and explicitly kept Make Plate
required for v5.1. Stable publication remains with the owner; the October 31 beta
authorization is a separate, limited exception.

## October 31 owner beta review — consolidated fix queue

The owner is still testing and requested that findings be collected, then handled
in one batch after testing is finished. Hold further implementation and deployment
until the owner gives that go-ahead; the existing local password-form changes are
not deployed. This queue does not authorize publication or changes to live data.

- **Password-change usability:** Add individual show/hide controls and live
  confirmation-match feedback. Implemented locally, with 132 web tests,
  typecheck/build and synthetic desktop/mobile Chromium, Firefox and WebKit checks
  passing. Include in the later batch; the deployed beta.2 remains unchanged.
- **STEP/STP previews:** Owner reports all STEP previews paused, followed by
  “Interactive STEP preview is not available in this browser. Download the model
  to inspect it in your CAD or slicer application.” Diagnosis confirmed in the
  deployed source: automatic previews skip STEP/STP and the interactive viewer
  unconditionally rejects them. The card guidance incorrectly promises previews
  in model details. Restore compatible bounded preview support and correct the
  misleading guidance in the consolidated work; no parser fix is implemented yet.
- **3MF previews:** Owner reports “MakersVault could not read this model preview.”
  Logged for investigation in the same batch. Root cause, affected-file scope and
  reproduction are not yet established; do not assume corrupt files, a browser
  limitation or the same cause as STEP. Use representative affected files when
  investigating. No preview-state reset, regeneration or code change performed.
- **Preview-limit review:** Owner requests checking whether valid models are
  paused too aggressively with “This model is too complex for an automatic
  preview.” In the consolidated batch, test representative affected models against
  the actual automatic/detail geometry, memory and time limits; distinguish valid
  policy skips from parser defects or misleading errors. Measure responsiveness
  and resource use before proposing changes, and verify successful previews are
  cached rather than regenerated on every visit. Preserve finite budgets and
  cancellation; this request does not authorize disabling safeguards or raising
  live limits during owner testing. Investigation and any tuning remain pending.
- **Project add-existing picker:** Owner requests browsing the existing library
  hierarchy as expandable folders/subfolders with their items displayed on
  expansion (for example, a drone-fuselage folder), instead of scrolling a flat
  library-wide list. Retain search and bounded loading. Adding an item must keep
  its library folder, files and shared history unchanged. Queued, not implemented.
- **Project card removal safety:** Owner expects removing a mistakenly added item
  to affect only the current Project. Verified against beta.2 source: the card's
  current `Delete` action calls the library-wide asset DELETE endpoint, which
  moves the model to Trash; it is not a Project-membership removal. The separate
  selection-toolbar `Remove from Project` action already unlinks membership and
  preserves library content, with explicit confirmation for relationship cleanup.
  For the batch, make the Project card action explicitly `Remove from Project`
  and wire it to membership removal, not merely relabel the existing Trash action.
  Keep any library-wide Trash action clearly separate and explicitly labelled;
  check the Project bulk controls for the same ambiguity. Regression checks must
  prove library files/history and other Project memberships remain intact. No
  model was removed, trashed or restored during this read-only investigation.
- **Configurable CAD application — review request:** Owner asks whether the
  `Open with FreeCAD` action can target Fusion or another CAD application through
  Settings. Beta.2 has selectable slicer/engraving settings, but no CAD preference;
  general file actions choose FreeCAD or Inkscape from a fixed extension mapping.
  The bridge supports explicitly enabled workstation-local custom adapters, but
  they are not exposed by a general CAD selector, and there is no built-in or
  qualified Fusion adapter. Record a preferred-CAD setting and matching action
  label as a proposed batch enhancement; confirm scope after owner testing.
  Validate each added application's platform/file-open behavior before advertising
  support. Preserve workstation-owned executable configuration and existing handoff
  safeguards; no application configuration or bridge code changed for this review.
- **Linux Flatpak discovery:** The owner's workstation has Bambu Studio
  `2.8.2.61 Public Release` installed per-user as `com.bambulab.BambuStudio`.
  Beta.2's built-in Linux Bambu resolver checks only the `bambu-studio` and
  `BambuStudio` executables on PATH, so bridge diagnostics report it unavailable.
  This is a discovery/launch integration gap, not a missing slicer installation.
  For the batch, evaluate bounded discovery of known Flatpak application IDs in
  user/system installations, fixed-argument launch and exact-file access/forwarding
  tests. Keep profile-reading consent separate and do not grant broad sandbox
  filesystem access. No Flatpak adapter code or launcher workaround added now.
  Preset import is a separate flow with explicit custom-folder selection; pending
  hands-on verification here. Exported unsliced 3MF can be opened manually in Bambu
  while one-click Flatpak handoff remains unsupported.

### Owner security/usability decision rule

Lean toward security over convenience, while using proportionate, evidence-based
controls. The owner's priority is avoiding easy, realistically exploitable targets,
not disabling useful features through indiscriminate hardening. Include a review
of other security-inhibited features in the consolidated assessment, alongside STEP.

For each proposed tradeoff, document the attack entry point, attacker access and
prerequisites, required user interaction, plausibility in the supported deployment,
and potential impact on data, sessions and the browser/server/workstation. Separate
demonstrated behavior from assumptions. Compare narrower isolation or scoped
controls with broader policy relaxation, and state the functionality gained,
verification needed and remaining risk for an explicit owner decision.

The owner's suggestion that the STEP attack vector may be niche and low-impact is
a hypothesis to assess, not an established finding or blanket risk acceptance.
Do not assume that changing an application-wide policy affects only STEP. Existing
security boundaries remain in force unless a specific change is reviewed and
approved; previous time-limited dependency-risk acceptances do not cover new
boundary changes. No security configuration changes are authorized during this
testing/collection phase. Keep the no-manual-thumbnail-upload requirement.

## November 1 Linux workstation — owner-authorized bridge installation

The owner explicitly approved installing the matching beta bridge for Make Plate
testing. This is a workstation-setup exception to the implementation hold above,
not permission to implement the queued findings or update the home deployment.

- Installed the existing Linux amd64 `v5.1.0-beta.2` artifact, source
  `6f4c61a8a00b773d2b4bb5fd74de1b646282182a`, to
  `/home/vinnyc/.local/bin/makersvault-slicer` using its `--install` action.
- Installed SHA-256 matches the release manifest and source artifact:
  `f43fb7efcaa1a8447b8e6e4d137a3161e4ce65898b75cef19c0351a723dbca57`.
- All three `xdg-mime` queries resolve `makersvault-open`, `makersvault-slicer`
  and `makersvault-engrave` to `makersvault-slicer.desktop`. The existing MIME
  association file changed only by those three entries; its pre-install copy is
  retained in the private workstation directory
  `/home/vinnyc/.local/state/makersvault/bridge-install-backup-20261101-0JvpCQjZ/`.
- `doctor` reports `status=ok`, catalog version 1 and zero trusted origins.
  `list` still reports Bambu unavailable because of the Flatpak gap above.
  These checks establish installation/registration and catalog validity, not
  browser dispatch, successful preset import or native slicer handoff.
- No slicer was launched, profile contents read/changed, origin auto-trusted or
  home-server setting changed. The owner's browser-driven import and review remain
  the next test; no real printer operation is needed.

## October 31 home beta.2 — deployed

The active amd64 API/web beta is built from
`6f4c61a8a00b773d2b4bb5fd74de1b646282182a`. Only numbered Docker Hub tags were
published; beta.1 tags, `latest`, Git remotes and GitHub releases are unchanged.
The [deployment evidence](evidence/gate-13/home-beta2-20261031.json) binds the
source, registry/config digests, tests, security comparison and protected backup.

Home qualification exposed a real restart defect: already-current cached
previews were rewritten into Asset/Revision rows every startup. On the
I/O-constrained HDD-backed server, these unnecessary commits contended with
login and background work. Reconciliation now repairs stale/missing state
without rewriting current cached previews. Seven regression cases failed before
the fix; all 13 new cases pass afterward. No authentication, audit, TLS,
capability, SQLite durability or timeout boundary was weakened.

The clean-source full verification passes with **817 API tests**. A separate
uncached web execution passes **130 tests in 25 files**, typecheck and build.
Exact-image HTTPS smoke, real-backup schema 0→19/restart, full recovery lifecycle,
six bridge cross-builds, SPDX SBOMs and artifact checksums pass. Eight native-home
login/session/logout cycles, including restart, pass on the **unmodified** beta.2
image; an earlier source-overlay prototype is recorded separately.

Initial preview/metadata/hash work was completed sequentially on isolated copies
before promotion. Immediately before switching, a fresh stopped snapshot proved
the original database, catalog and file hashes had not changed since the copy
was qualified. The live beta preserves **601 models, 24 folders and all 629
original stored-file SHA-256 values**, with schema-19 integrity/consistency and
restart checks passing. API UID 1000 and web UID 101 retain empty capability sets
and no-new-privileges. The matched pre-beta archive and private configurations
are retained on-server and off-server; both archive copies verify.

The existing HTTPS proxy passes certificate/hostname, login, secure-cookie,
CSRF/logout and repeat post-cutover checks. Existing credentials work, but the
legacy account must choose a stronger password before catalog access. Its 403
restriction was verified, not bypassed; authenticated catalog browsing/downloads
remain for owner review after that change. Data preservation was checked offline.
No DNS, reverse-proxy, firewall or certificate-trust setting changed.

The new exact-image scan has the **same dependency versions and all the same
169 API / three web advisory matches** as the explicitly accepted October 31
inventory; language audits remain at zero. Container identity changes were
checked separately from dependencies. The November 13 expiry and earlier
fix/reachability/boundary-change conditions still apply.

This qualifies the prepared home upgrade and subsequent restarts, not general
large-library cold-start responsiveness on contended disks. Broader performance
tuning remains deferred. The owner beta review, reserved contributor PR and fresh
final-candidate checks still precede stable/latest approval. Private rollback
instructions restore the original matched pair and retain beta data; they do
**not** merge beta-period uploads or edits into the old library.

## October 31 beta.1 preparation and retained failures

The published beta identity is `v5.1.0-beta.1`, built for the owner's amd64
Compose server from `265237ac55794363037d8eef90aefb07b8cc26a8`. Only the numbered
API/web Docker Hub tags were pushed; `latest` is unchanged. The release builder accepts
strict numbered beta identities without changing the stable package version
or stable-only release workflow. All commits remain local.

The stopped, matched home backup passed recovery-contract-8 verification:
601 models, 24 folders, 629 stored files, schema 0 and SQLite integrity `ok`.
Both original containers were restarted immediately after capture. Protected
configuration snapshots and the verified backup exist on the server and in
private off-server state; no credentials, model filenames or model bytes are
stored in Git.

An isolated copy of that real backup passed the exact beta API's schema 0→19
startup, restart and consistency checks. Every original asset/folder ID and
legacy content field was retained; all 629 original file SHA-256 values matched
before and after restart. Titles are initialized to the canonical model names
as designed. The application ran as UID 1000 with all capability sets empty and
`no_new_privileges`. Startup thumbnail backfill legitimately changes four
derived preview fields; the rehearsal records those separately and compares
every other catalog field exactly. The first two over-strict restart assertions
are retained as failed runs, not counted as successes.

The exact patched API/web images passed production HTTPS smoke checks and
assembled six cross-platform bridge binaries, SPDX SBOMs and verified checksums.
The full clean-source `make -k verify` rerun passed: 804 API tests, 130 web tests
with typecheck/build, bridge tests/build, Compose and runtime containment checks,
virtual passkeys, release contracts and the complete HTTPS recovery lifecycle.
This does not add native ARM/GUI/printer claims to the October 30 qualification.
Private deployment configuration preserves the existing username/password and
ports, uses separate cloned beta volumes, and generates a new random signing
secret because the old one fails production validation. Two attempted cutovers
automatically restored the original images, credentials and original volumes.
The original volumes were never migrated. The first attempt's read-only audit
raced startup writes; a quiesced audit on the second attempt passed all 601 model
IDs, 24 folders and 629 original file hashes, including schema-19 integrity and
consistency. After restart, HTTPS login returned 500, triggering rollback.
An isolated retained beta copy reproduced SQLite locking in login and startup
processing, including after initial backfill. These remain failed deployment
attempts, not successful home qualification. The beta.2 repair and successful
promotion are recorded above.
The configured hostname passed certificate verification through the existing
home reverse proxy when explicitly resolved to the server; server-side public
DNS did not reach that proxy. No DNS, proxy or certificate trust settings changed.

### Refreshed security decision — accepted for beta

The initial October 31 scan found four pyasn1 advisories plus build-only
glob/minimatch findings. Updating pyasn1 0.6.4→0.6.5 and Sucrase 3.35.0→3.35.1
removed those findings; Sucrase's patch removes the affected transitive glob
dependency. Fresh npm, Python dependency and Go audits now report zero findings.
The new lock regression tests require matching runtime/test pins and the patched
ASN.1 decoder floor. This is not a clean OS/interpreter scan claim.

Grype 0.118.0 with its valid October 31 database reports **169 API matches**
(57 high, 54 medium, 11 low, 47 negligible) and **three medium web matches**,
with no critical matches. The prior accepted package/advisory pairs are all
still present. Exactly three pairs, representing two CVEs, are added:

- **CVE-2026-84243** — high, glibc in `libc6` and `libc-bin`. Exploitation needs
  attacker-controlled locale environment and a readable malicious translation
  catalog. The canonical app does not accept request-controlled process locale
  settings, and the runtime remains non-root/no-capability; this is a boundary,
  not a universal unreachability claim. Debian still lists the pinned version as
  vulnerable. [Debian advisory](https://security-tracker.debian.org/tracker/CVE-2026-84243).
- **CVE-2026-103995** — low, CPython 3.11.18 HTTP response framing. MakersVault's
  URL import uses `http.client`, so relevance cannot be dismissed. Authentication,
  destination checks, timeouts and file limits do not repair the parser. An
  upstream 3.11 backport exists as a linked PR, but a fixed installed base image
  has not been established. [Upstream issue](https://github.com/python/cpython/issues/150751).

**Owner decision, October 31:** “Accept the two additional residuals for the beta.”
This uses the same November 13, 2026, 00:00 America/New_York expiry and
authenticated, non-root/no-capability deployment restrictions. This is an explicit
beta-only decision, not an automatic extension of the earlier acceptance or
approval of stable publication. See
[beta evidence](evidence/gate-13/beta-preparation-20261031.json).

Artifact rechecks, numbered publication, digest-pinned pulls and fresh matched
snapshots preceded the later qualified beta.2 promotion. A matched pre-upgrade
rollback is retained. Never run an old image on a migrated
database. Home beta acceptance, the reserved contributor PR and final-candidate
checks precede any `latest`/stable release action.

## October 30 continuation

Preset import is now wired into the local bridge candidate for Windows/Linux,
separate from file-open authority. The complete production owner/file-worker/HTML
consent/HTTPS API/save drill passes for Bambu, Orca and Prusa; browser launch alone
is substituted by a private test pipe. No profile is preselected, transmitted or
saved before its corresponding explicit approval. Inputs are unchanged and local
listeners close after cancellation.

Under the owner's expanded isolated-slicer permission, Windows native CLI
import/re-export also passes for installed Bambu 02.08.02.61 and official portable
Orca 2.4.2 / Prusa 2.9.6. Four independent objects and all world-space geometry are
preserved within the stated 0.0001-mm consumer tolerance. No G-code, printer
connection, installation or existing-profile changes were requested. Limited
desktop execution and cleanup are observed; native GUI rendering, handler
registration and printer selection are not inferred from a CLI round trip.

Final candidate checks use `a96e9282efc92897c0191cc483bb9d9d98a039d5`.
No public release, tag, push, registry upload or workflow dispatch has occurred.

[Source/artifact/checkpoint manifest](evidence/gate-13/release-closeout-20261030.json)
and [complete unsuppressed residual inventory](evidence/gate-13/release-security-residuals-20261030.json)
bind the results, retained failures, image IDs and all six bridge hashes.

| Final automated check | Result and scope |
| --- | --- |
| `make -k verify` | Passed at unchanged committed candidate: 802 API tests, bridge tests/build, Compose/smoke/containment/virtual passkeys, release contract, 42 Python and 28 Node harness tests, complete HTTPS lifecycle. |
| Uncached web verification | 130 tests in 25 files, typecheck and production build passed. |
| Tagged Linux bridge race/vet | 267 top-level tests and 16 seeded fuzz targets passed, no skips; permission and same-device bind-mount negatives enabled. Six cross-builds passed; this is not ARM-native execution. |
| Local import/browser integration | 103 consent scenarios and 624 real HTTP stage assertions across three engines/two widths; synthetic dependencies clearly separated from the actual owner/file-worker/HTTPS/API save drill for all three adapters. |
| Actual plate editor/API | Six browser/worker/database workflows passed across three engines/two widths; original bytes and portable recipe history preserved. |
| Exact candidate image browser matrix | Nine ordering/folder-picker/mount workflows passed across Chromium/Firefox/WebKit; no forced-click or browser exclusion. |
| Native Windows | Limited desktop CLI import/re-export preserved four independent meshes and geometry for all three slicers. Temporary desktop task removed and owned processes exited. Exact shipping Windows bridge version/private-worker execution passed. Orca 48 and Prusa 217 public preset projections exactly matched Linux results. |
| Exact candidate image recovery | Schema 4→19, contract-8 raw restore and revocation, portable-v2 preset/plate history, fresh identity, byte-exact stopped schema-4 rollback, secure cookies/CSRF/logout, preview persistence and privilege boundaries passed. |
| Assembly | Clean detached source produced matched amd64 API/web images, six bridge binaries, SPDX SBOMs, manifest and verified SHA256SUMS. No remote attestations were generated. |

The retained failed runs are not successes: initial root API execution masked a
mode-000 refusal; unprivileged execution fixed the harness. A stale schema-18
smoke expectation was changed to exact schema 19 with a regression test. A stale
test-image reference, diagnostic dependency assumption and portable asset-name
selection were corrected without changing application behavior. The first local
review configuration correctly failed production's localhost WebAuthn guard;
the separate localhost review now leaves optional MFA unconfigured. No production
guard, TLS verification or OS trust policy was weakened.

### October 30 residual security decision — owner accepted

Fresh language audits report zero npm, Python dependency or Go findings. This
does **not** cover the OS packages or CPython interpreter. Grype 0.118.0 with its
valid October 30 database reports **166 API-image package/advisory matches**
(55 high, 54 medium, 10 low, 47 negligible; 74 distinct CVEs) and **three medium
web-image matches** (one BusyBox CVE). There are no critical matches. No findings
were suppressed. Counts are not counts of demonstrated exploitable app bugs.
The exact final `a96e928` images were rescanned independently and returned the
same counts and package/advisory inventory as the earlier `867fc35` scan.

| Finding family | Observed boundary and remaining uncertainty |
| --- | --- |
| util-linux mount/nsenter; ACL/attr; privileged loader/account tools | The API application and Nginx master/workers run non-root with **all capability sets empty** and `no_new_privileges`. Startup account/volume initialization is a distinct privileged phase; do not expose writable startup scripts, hostile host mounts, Docker socket or host credentials. These mitigations do not make the libraries universally safe. |
| ncurses `infocmp`, Perl POD/Archive::Tar/regex, diff/coreutils tools, systemd services, PAM authentication | These are not the HTTP/model-processing pipeline. The application uses Python archive readers, Argon2/browser sessions and a bounded Python geometry worker, not shell commands chosen by uploads. Package presence alone does not establish invocation; no blanket false-positive suppression is justified. |
| glibc, libstdc++, SQLite and zlib | Some affected functions require specific inputs/APIs not found in direct application code. SQLite session and load-extension support are compiled in; the application does not expose those APIs. A limited dependency-load probe did not load libstdc++, **not proof that every transitive path is unreachable**. Memory-corruption/availability risk remains unproven rather than cleared. |
| CPython 3.11.18 | Seven records remain. Passkey/recovery base64 parsing requires canonical validated encodings; the permissive audit cursor is authorized pagination, not authentication. No direct IMAP/POP or inline-cookie-JavaScript feature exists. `TemporaryDirectory` cleanup is used and remains a relevant local race risk: mode-0700 owned roots, bounded regular-file-only archive extraction and Linux symlink-resistant deletion reduce exposure but do not constitute a fix. |
| BusyBox wget | The web image serves/proxies through Nginx; it does not pass user URLs to wget. The vulnerable outbound request-target handling remains in the installed package. |

Trusted offline raw restore is separate: it does invoke GNU tar after archive
auditing and opens SQLite bytes. Use only protected operator-controlled backups,
not archives or databases from untrusted parties; checksums do not authenticate
their author. See [Backup and Recovery](BACKUP_AND_RECOVERY.md).

Primary vendor evidence was captured for all 75 distinct CVEs. Examples:
[CPython cleanup race](https://security-tracker.debian.org/tracker/CVE-2026-12345),
[libstdc++ priority-queue use-after-free](https://security-tracker.debian.org/tracker/CVE-2026-102010),
[glibc monetary formatting](https://security-tracker.debian.org/tracker/CVE-2026-19499),
[SQLite changesets](https://security-tracker.debian.org/tracker/CVE-2026-50812), and
[BusyBox wget](https://security.alpinelinux.org/vuln/CVE-2025-60876).
Debian's current stable records retain unfixed/postponed/wont-fix entries; CPython
records listing a fix on another maintained branch do not imply an available
3.11 patch. The zlib version-range discrepancy is retained, not silently excluded.

**Owner decision, October 30:** “Accept the documented time-limited residual risk.”
This explicitly accepts the documented residuals for the v5.1 release review.
The acceptance expires November 13, 2026, 00:00 America/New_York, or sooner
on a relevant fix, reachable exploit evidence, changed runtime/security boundary,
or changed package inventory. It is limited to the authenticated canonical
Compose deployment and its non-root/no-capability runtime. It does not approve
running untrusted host code, hostile shared writable volumes, privileged runtime,
anonymous Internet exposure, arbitrary extensions, or publication by the agent.
Re-scan the actual publishing candidate after the contributor PR; changes require
fresh comparison, not automatic waiver transfer. This is risk acceptance, not a
clean-scan claim, warranty of non-exploitability or permission for the agent to publish.

### GitHub publishing configuration — owner action

Read-only inspection found no repository environments and no repository-level
Actions secrets. Organization-secret availability was not established. The owner
confirmed on October 30: **“I’ll configure them in GitHub before publishing.”**
Create/protect the `release` environment and configure `DOCKERHUB_USERNAME` and
`DOCKERHUB_TOKEN` for the release job. Recheck access and release/tag controls
before publishing. Never paste secret values into evidence or chat. No remote
settings were changed by the agent.

## Owner handoff and what remains

| Work | Current disposition |
| --- | --- |
| MP-1 through MP-4 | Implementation and automated evidence complete for documented Windows/Linux and version-specific support boundaries; local owner UI review accepted October 31, home beta review pending. |
| Security | October 31 dependency fixes and exact-image scans complete; beta.2 preserves the explicitly accepted inventory and November 13 expiry. |
| WebKit interaction repair | Passed again in the exact candidate's three-engine matrix. |
| Local UI review | Accepted by the owner October 31. Separate loopback-only HTTPS stack used fresh volumes and generated samples; no existing vault or installed slicer profiles changed. Private access/stop details remain outside Git. |
| Friend's PR | [Folder-search keyboard/clear task](CONTRIBUTOR_STARTER_TASK.md) remains reserved and untouched. |
| Final publishing candidate | After UI feedback and the contributor PR, rebuild/recheck the actual source revision, compare image inventory to the accepted residuals, and refresh checksums/SBOMs. Do not relabel today's local artifacts as built from later code. |
| Home beta | Digest-pinned beta.2 is deployed on verified cloned data; original volumes and verified on/off-server rollback backup retained. Owner review pending; existing login requires password replacement before catalog access. |
| GitHub and publication | Owner configures release environment/secrets and approves final stable publication. Numbered API/web beta.2 tags are published; beta.1 and latest are unchanged. No Git push, stable/latest update or GitHub release occurred. |

The accepted design remains [ADR 0020](adr/0020-printer-presets-and-plate-recipes.md)
and the [Make Plate runbook](MAKE_PLATE_RUNBOOK.md). Native GUI rendering,
automatic printer/settings selection, signing/notarization and physical-key prompts
remain unobserved, not extra mandatory owner chores or inferred passes. Support
is bounded by [Known Limitations](KNOWN_LIMITATIONS.md). New Mac preset import, desktop Gate 12 and CNC remain
deferred. The owner's G13-01 performance-tuning deferral is unchanged.

## Initial audit checks

All captures used `f7a5360a8fb46a38d1032adc6ce1a957055e136a`, with unchanged,
clean verification inputs at each capture's start and end. Owner documentation
edits were present; this is not a claim of a wholly clean worktree. During the
audit, the branch moved from `1e7b3d9` to this merge revision; their only source
diff is one README line. The agent did not merge or push it.

| Automated check | Result |
| --- | --- |
| `make -k verify` | Passed: 424 API tests, ordinary bridge tests/build, Compose checks, smoke, containment, virtual passkeys, release contract, 25 Python and 28 Node harness tests, and HTTPS lifecycle/recovery. |
| Web verification reexecuted outside Docker build cache | Passed: 84 tests in 19 files, TypeScript and production build. |
| Tagged bridge race tests and vet | Passed: 211 unit tests and 14 seeded fuzz targets; four mount-related tests skipped in the unprivileged container. No mutation fuzzing or native Windows/macOS execution in this run. |
| Current browser image | Four workflows passed: Chromium ordering, Chromium/Firefox folder picker and Chromium mounted import. WebKit folder picker failed. Mounted source bytes were preserved. |
| Language and exact-image audits | Completed with findings; not security clearance. See below. |

The lifecycle drill exercised schema 4 → 17, raw backup/restore, exact stopped
rollback, portable v1 import/startup and fresh install. The API and Nginx processes
retained empty capability sets and no-new-privileges. These images are labelled
`development-gate13b`; they are not a selected public release candidate.

The bridge skips are `TestAccountsRejectSameDeviceBind`,
`TestDiscoveryNestedMountAndPermissions`, `TestLocationRejectsSameDeviceDirectoryBind`
and `TestSameDeviceBindMountRejected`. Re-run those on an appropriately isolated
Linux fixture with the required mount privileges; do not count them as passes.

### Browser failure and retained attempts

The first five browser cases failed before workflow execution because the reused
local test image expected `/fixture/server.crt`, while the current harness mounts
`/fixture/ca.crt`. Rebuilding the browser image from the current source fixed this
fixture mismatch without changing application code or bypassing TLS verification.

The rerun's WebKit failure is separate. After the first two sidebar-menu checks
passed, clicking the `Menu parent B` action summary timed out after 10 seconds:
another folder's `sidebar-menu-item` intercepted pointer events. The failing step
is in [sidebar-menu-regression.mjs](../benchmarks/organization/sidebar-menu-regression.mjs)
after opening parent A's menu and renaming A through the fixture API. Whether the
remaining fault is application behavior, fixture ordering or layout is not yet
established. It is an open interaction failure, not the deferred latency work.

Both failed attempts and the successful checks are retained. Do not hide this
failure with a forced click, a larger timeout or a blanket browser exclusion.

## Initial security findings

The September E4/R57/F26/H0 accounting applied only to its exact old development
images. The [owner acceptance](evidence/gate-13/security-remaining-owner-acceptance-2026-09-12.json)
expired no later than October 12, 2026 at 00:00 America/New_York and never authorized
public release. It is not renewed or transferred to today's images.

Fresh October 28 findings:

- Production npm, organization benchmark and preview benchmark audits: zero reported
  findings. Web development tooling: six affected packages, three high and three
  moderate.
- Python runtime: 54 advisory records across Pillow and PyJWT, including aliases.
  The development audit repeats those records; the build audit adds one setuptools
  advisory. These are not 109 independent vulnerabilities.
- Go 1.26.6: 14 advisory IDs across 596 repeated finding records; 12 IDs have
  symbol-level traces. This requires review, not a claim of demonstrated exploitation.
- Grype 0.118.0 with an October 28 database: 271 API-image matches (7 critical,
  99 high) and 39 web-image matches (3 critical, 11 high). These are raw
  package/advisory matches, not distinct exploitable application vulnerabilities.

The follow-up below verifies fixes against primary vendor advisories, updates
locked dependencies/toolchains/base images and reruns regression and exact-image
scans. Remaining matches still need disposition; no records were suppressed to
obtain a clean total.
An audit process exiting zero means it captured results, not that its findings
passed a release policy.

## Release identity fix and final artifacts

The initial audit found that origin was `GhostLabs-ent/MakersVault`, but
[release.yml](../../.github/workflows/release.yml) gated publishing on the old
`VincentCinque/MakersVault` identity. The initial static release check missed it.
The implementation follow-up corrects the publishing guard, OCI source labels,
release metadata validation, Settings download links and current-facing repository
links. Eight new tests cover identity/guard drift, old-owner image rejection and
matching Go test/build/audit toolchains. Historical evidence is unchanged.

The Docker Hub namespace stays `shotgunwilly555`; no registry migration occurred.
Release-environment protection and secrets still need verification without exposing
their values or triggering a release. Local contract checks do not inspect the
repository's remote settings.

After the feature and fixes are complete, select a new matched candidate and
rerun its automation. September's schema-5 Gate 5 candidate remains historical;
today's schema-17 development images do not replace it. Update release notes,
support limitations, operator recovery instructions and artifact manifests to the
actual candidate. No tag, push, deployment or workflow dispatch occurs in this audit.

## Automated acceptance instead of owner test chores

No mandatory Dell tablet, Mac or physical YubiKey checklist is assigned to the
owner. Use browser automation, virtual authenticators, native-OS tests, versioned
slicer fixtures and recovery drills for the properties they can establish.
Native device/UI access still requires explicit scoped consent; this direction
does not authorize unattended GUI actions or renewed use of old SSH credentials.

Record unobserved physical credential prompts, actual OS handler behavior and
real-slicer round trips as unobserved, not passed. Add automated target-platform
coverage where needed; a Linux test or cross-build alone cannot qualify Windows
or macOS. If a required property cannot be automated, identify the precise gap
and obtain a support-scope decision instead of silently removing the check or
marking a gate accepted. Keep existing fail-closed behavior while integration is
unfinished.

## Contributor task and next implementation slice

The [folder-search keyboard task](CONTRIBUTOR_STARTER_TASK.md) is reserved for the
maintainer's friend. It includes source pointers, acceptance criteria and a first
PR workflow. The agent must leave it unimplemented; it does not block release.

The initial security/repository-identity implementation is local. Review the
remaining native-image findings and complete MP-1's consented preset import and
persistence/recovery slice.
Continue through MP-2–MP-4 using the existing gates rather than adding another
planning hierarchy. Retain the automated evidence and report only decisions that
actually need owner input.

The [sanitized audit manifest](evidence/gate-13/release-readiness-20261028.json)
records image IDs, lock hashes, capture times, exit codes and log hashes. Full logs
remain in private verification storage under the capture basenames in that file.
Disposable test stacks were removed; unrelated services and owner files were
untouched. That initial audit changed documentation only; the subsequent authorized
implementation is recorded separately below.

## Local implementation follow-up

The owner authorized the next implementation with “alright lets do it”. The work
remains uncommitted on top of `f7a5360`; no push, tag, deployment or remote workflow
dispatch is authorized or performed. Make Plate and the contributor task are not
implemented by this security/release-configuration slice.

The refresh uses Pillow 13.0.0, PyJWT 2.15.1, setuptools 84.1.0, Go 1.26.10,
Vite 8.2.4, Vitest 4.1.12, brace-expansion 2.1.7, postcss-selector-parser 6.1.5 and
source-map-js 1.2.2. Python 3.11 and Nginx 1.30 stay on their existing release lines
with refreshed digest-pinned images; Node build/test tooling moves from EOL 20 to
22 LTS. PCRE2 advances to Debian `10.46-1~deb13u3`. The web runtime additionally
pins Alpine `musl`/`musl-utils` `1.2.6-r3` and `zlib` `1.3.2-r1`, retaining signed
repository verification and avoiding a broad package upgrade.

Primary references: [Pillow release notes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html),
[PyJWT changelog](https://pyjwt.readthedocs.io/en/stable/changelog.html),
[setuptools advisory](https://github.com/pypa/setuptools/security/advisories/GHSA-xmj3-9gf7-h52w),
[Go security release](https://groups.google.com/g/golang-announce/c/66pojueaQek),
[Python security release](https://www.python.org/downloads/release/python-31118/),
[Vite advisory](https://github.com/vitejs/vite/security/advisories/GHSA-9jrq-w75r-8gcw),
[Vitest release](https://github.com/vitest-dev/vitest/releases/tag/v4.1.12),
[Node release status](https://nodejs.org/en/about/previous-releases),
[Debian PCRE2 update](https://security-tracker.debian.org/tracker/DSA-6530-1) and
[Alpine security release](https://www.alpinelinux.org/posts/Alpine-3.21.9-3.22.7-3.23.7-3.24.3-released.html).

The bundled npm 10.9.9 failed twice during lockfile generation with a null
`edgesOut` error, including in an isolated manifest-only container. Pinned npm
11.21.1 generated the targeted lock updates successfully without `--force` or
`--legacy-peer-deps`. No host Node/npm installation or local `node_modules` was
changed. The normal Docker `npm ci` and web verification then passed.

### Verification after the updates

The final `make -k verify` passed on October 28, 13:53:41–13:58:31 UTC:
424 API tests, 84 web tests in 19 files, 33 Python harness tests (including eight
new release-contract tests), 28 Node harness tests, ordinary bridge tests/build,
Compose checks, smoke, containment, virtual passkeys and HTTPS lifecycle/recovery.
The web test layer executed again rather than relying on a cached test result.
Schema 4 → 17 upgrade, raw restore contract 6, portable recovery, exact stopped
rollback and generated-preview persistence passed; API/web capabilities remained
empty with no-new-privileges.

The separate Go 1.26.10 run passed 211 unit tests and 14 seeded fuzz targets under
the race detector, tagged vet and six Linux/Windows/macOS amd64/arm64 cross-builds.
The same four mount-dependent tests listed above skipped explicitly. This is not
mutation fuzzing, native Windows/macOS execution, physical-key testing or slicer
qualification. No remote devices or native UI were accessed.

The final audit finished at 14:02:19 UTC against the exact development images
used by the final lifecycle drill:

| Audit | Initial audit | After updates |
| --- | --- | --- |
| Python runtime / development / build advisory records | 54 / 54 / 1 | 0 / 0 / 0; no skipped dependencies |
| npm web / production / organization / preview affected packages | 6 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| Go advisory IDs / repeated finding records | 14 / 596 | 0 / 0 |
| API image raw matches | 271 (7 critical, 99 high) | 166 (0 critical, 55 high, 54 medium, 10 low, 47 negligible) |
| Web image raw matches | 39 (3 critical, 11 high) | 3 (all medium) |

Grype 0.118.0 used the valid database built October 28 at 06:23:30 UTC. The first
refreshed web image still had six matches; the subsequent three-package Alpine
update removed the fixable musl/zlib matches, and the full suite and final scan
ran again. The three remaining web matches share one BusyBox advisory,
[CVE-2025-60876](https://security.alpinelinux.org/vuln/CVE-2025-60876), across
`busybox`, `busybox-binsh` and `ssl_client`; they are not three independent flaws.

The API's 166 records cover 74 advisory IDs. The scanner reports 159 Debian
matches as not-fixed or wont-fix and seven CPython matches with fixes on other
Python release lines. Neither classification establishes application
applicability. In particular, the newer
[CPython temporary-directory cleanup advisory](https://cveawg.mitre.org/api/cve/CVE-2026-12345)
needs a fresh caller/permissions review; it is not automatically excluded because
the Python 3.11 base was refreshed. Native findings remain open, with no renewed
exception, suppression or release clearance.

The three-engine folder-picker matrix was not rerun on this dirty source: its
qualification collector intentionally requires committed verification inputs.
That guard remains unchanged. The prior WebKit interception failure is still
open; passing unit tests and virtual-passkey automation do not close it.

The [implementation evidence manifest](evidence/gate-13/release-fixes-20261028.json)
records exact image IDs, lock hashes, ten capture results/log hashes and the
402-file core source/configuration fingerprint, which stayed unchanged from the
final full verification through the final audit. That fingerprint covers the
application, bridge, scripts, benchmarks, Makefile, GitHub configuration and
canonical Compose manifests, not documentation or every worktree file. The
images explicitly carry `development-gate13b-dirty`; the base HEAD is not a claim
that the implementation is committed or qualified for release. Disposable test
stacks were cleaned up; unrelated services and owner files were untouched.

Next: reconcile the remaining native-image risks and complete the required
Make Plate MP-1 integration, then MP-2–MP-4, the WebKit fix and final matched
artifact qualification. The friend's reserved keyboard task is still untouched.

## Continued implementation — October 28

This section supersedes the earlier follow-up's uncommitted/next-step wording.
Security/dependency/repository fixes were checkpointed locally as `c453b2d`;
sidebar flyout repair and an explicit no-overlap regression assertion as
`6445ac6095105a8f9f55066982335f601c4ff2e4`. Nothing was pushed or published.
The strict browser collector passed Chromium, Firefox and WebKit at that revision
with clean verification inputs, October 28 14:57:27–14:58:47 UTC. Owner documents
remained dirty and untouched; this is not a wholly clean-worktree claim.

MP-1c implementation now contains schema-18 immutable printer presets, separate
five-minute claim/verifier authority, browser matching-code approval, bounded
staging and session/CSRF-protected atomic commit. Refresh creates a new immutable
snapshot; portable v2 includes preset content but no authority, while raw recovery
contract 7 explicitly destroys copied import state. Verification is in progress;
this is not MP-1 acceptance or an activated user-facing import feature.

The owner authorized isolated native Windows automation only: no UI, slicer launch,
installation or real-profile access. Key-authenticated SSH ran authored synthetic
fixtures in a dedicated temporary directory. The first native run exposed an
unsupported `ReOpenFile` flag combination. Reopening the validated NTFS file by
identity using native no-reparse/no-recall options passed all five package suites
in the next run, including symlink/hard-link/replacement refusal. Further regression
checks and source-bound final captures follow; neither `--inspect` nor these tests
qualify native dialogs, installed profile versions or actual slicer behavior.
PowerShell script execution was blocked by device policy; no policy was changed.
The permitted native test executables ran directly through the ordinary SSH shell.
The final five-package rerun passed 164 top-level entries (including seeded fuzz
targets) on Windows build `10.0.26200.0`, x64. Its SSH token was administrator-enabled;
it does not qualify ordinary non-admin behavior. Local/remote SHA-256 checks matched
all five test executables. The separate `--inspect` runner is only an environment
inspection and must not be counted as a native UI test.

The schema-18 API suite passes 470 tests. An injected interrupted migration exposed
SQLite legacy transaction behavior: DDL could survive without its migration record.
Each migration now explicitly starts its transaction before schema changes, and
the rollback regression passes. Fresh `make -k verify` passes, including schema
4→18, raw recovery contract 7 and portable v2/schema-18 restoration, copied import
authority destruction, preserved snapshots and exact pre-upgrade rollback. The
[new evidence manifest](evidence/gate-13/make-plate-persistence-20261028.json)
records the matched development image IDs; earlier schema-17 images do not
qualify this persistence slice. The web test layer was unchanged/cached in this run.

The owner explicitly reaffirmed **all three** preset-import adapters (Bambu Studio,
OrcaSlicer and PrusaSlicer) as required for v5.1. No Bambu-only scope reduction was
accepted. MP-2–MP-4 and final security/artifact qualification remain open. The
reserved contributor task remains untouched; start the separate local UI-review
container only after the requested implementation is complete.

### Power-loss recovery

After the reported outage, `HEAD` was unreadable because 52 loose Git objects
were zero bytes: 36 blobs, 15 trees and the newest commit. A private archive of
`.git`, indexed files and nonignored working files was created and read-verified
before repair. The intact working files and index reconstructed all 52 objects
with their **original hashes**, including `df10cde0e0d063f5b85a17f361760b8ed6b0fdec`.
Only those empty object files were replaced; their originals remain quarantined
beside the backup. No branch reset, index change, history rewrite, source overwrite,
fetch or push occurred. `git fsck --full --no-dangling` passes. The owner's ROADMAP
edit and untracked Desktop Architecture document remain unchanged. This restores
the persistence checkpoint; it does not close any remaining release gate.

### Independent preset adapters

The continuation adds Orca JSON and separate Prusa INI projections, explicit-vendor
read-only discovery and bounded private-worker operations. Shared API goldens and
51 focused API tests pass for all three adapters; Go race/vet and six-platform
builds pass. The updated five-package Windows fixture run passes 179 top-level
entries, with matching local/remote executable hashes. No native UI, real profiles
or slicer launch occurred; the administrator-enabled token limitation remains.
SHA-bound public vendor profile projections pass independently for Bambu, Orca and
Prusa. This does not qualify installed applications or activate user-facing import.
See [adapter evidence](evidence/gate-13/make-plate-adapters-20261028.json).

The next local-consent slice binds the chosen adapter throughout selection, adds
explicit Orca/Prusa vendor choices and keeps saved-user inclusion optional. It
passes 240 Linux race-tested top-level entries (including the previously skipped
bind/permission checks), 184 native Windows synthetic entries and 67 actual-HTTP
browser scenarios across Chromium/Firefox/WebKit at desktop and tablet widths.
See [consent evidence](evidence/gate-13/make-plate-consent-adapters-20261028.json).
These remain inactive foundations; authenticated metadata transfer and the finished
Make Plate feature are not delivered by this checkpoint.

### Scoped transfer and preset review

The next continuation implements a separate capability-bound HTTPS client and
connect/matching-code/read/review/send consent sequence, with a Machine-scoped
web panel for stored presets, explicit import/refresh, immutable-version conflict
handling, separately confirmed overrides and archive/restore. Viewer access stays
read-only. Capabilities are not placed in DOM links, browser storage or logs.

The real Go client and Python scoped routes pass isolated CA-verified HTTPS
claim, browser approval, staging and commit for all three adapters. A disposable
vault retains all three snapshots; current viewer permissions deny new imports.
The final Go race/vet run passes 251 top-level entries with no skips, including
unprivileged bind/permission negatives. Six platform builds pass. Native Windows
passes 195 synthetic entries across six packages with matched executable hashes;
one expected untrusted-certificate negative logs a loopback TLS rejection. No
native UI, installed profiles, slicer launch, installation or policy change occurs.
The administrator-enabled-token limitation remains; this is not non-admin proof.

Three-engine desktop/tablet checks pass 103 local HTTP consent scenarios and 30
actual React-panel workflows. Those browser fixtures use synthetic dependencies;
they do not claim native dialogs or installed-slicer conformance. The web passes
91 unit tests, typecheck and production build. A ten-second protocol fuzz smoke
passes 149,677 executions, not exhaustive fuzzing. Four failed attempts remain
recorded: a TypeScript library-method mismatch, two integration-fixture setup
errors and ambiguous implicit select labels; corrected reruns pass without
loosening compiler settings, TLS or authority checks.

The [source-bound transfer manifest](evidence/gate-13/make-plate-transfer-20261028.json)
records all captures. Production bridge main and installed-handler dispatch remain
unchanged pending matched/native qualification; MP-1 is still open. Continue safe
plate-planning foundations without claiming later work closes that gap. The
friend's task remains reserved, owner documents untouched, and no release/push or
final UI-review container is implied by this checkpoint.

### Plate geometry/worker entry slice

MP-2 now has full streaming binary/ASCII STL analysis, exact source-byte hashing,
explicit mm/inch conversion primitives, deterministic conservative bounding-box
placement, manual Z-rotation validation and actual bed/exclusion/height/spacing
checks. No source bytes are rewritten and no dimensions come from thumbnails.
The private Linux worker enforces CPU/memory/pipe budgets, cancellation and bounded
concurrency without inheriting app secrets or arbitrary file descriptors. These
are planning-operation limits, not new library upload limits or a full OS sandbox.

All 533 API tests pass, including 58 new cases; no skips. Evidence and initial
budgets are recorded in the [geometry manifest](evidence/gate-13/make-plate-geometry-20261028.json)
and [MP-2 entry checkpoint](MAKE_PLATE_RUNBOOK.md#mp-2-entry-full-geometry-and-bounded-computation).
This slice does not add routes, database tables, an interactive editor, unit
confirmation UI, saved recipes or 3MF output. Next implement recipes with the
complete schema-19/portable/raw-recovery/Project-export counterpart before enabling
persistence. MP-1's native qualification and production-dispatch gaps stay open.

### Recipe persistence/recovery continuation

Schema 19 now persists immutable Project recipe versions, exact embedded source
and preset snapshots and nullable live links/tombstones. Portable v2's required
`plate-recipes-v1` feature, Project export format 3 and raw contract 8 ship together;
older portable/raw contracts remain supported. Detached source closure does not
re-add Project membership; deleted sources are not kept through a hidden cache.
Referenced bytes written to a Project ZIP must match the saved identity.

All 597 API tests pass (64 new recipe cases, zero skips), plus 35 Python/28 Node
harness tests and the release contract. The disposable HTTPS lifecycle passes
schema 4→19, two-version recipe preservation through raw and portable recovery,
authority destruction, fresh identity startup and exact stopped schema-4 rollback.
The container fixture exposed and now covers a real multi-version instance-key
collision in portable import. The [recipe evidence](evidence/gate-13/make-plate-recipes-20261028.json)
records the corrected pass and all failed attempts. Development images, not a
release candidate, were used; no live vault or workstation UI/profile was touched.

Next connect bounded source selection/analysis, explicit units/dimensions review,
recipe API/lifecycle and the tablet layout editor. MP-1's native/matched activation
checks, MP-3 export/consumer qualification, security disposition and final release
assembly remain required. The friend's task and final UI-review container are
still reserved for their agreed points in the workflow.

## Latest continuation — bounded 3MF export and download

MP-3 now exports the selected saved recipe version as deterministic, unsliced
multi-object 3MF from its full exact STL bytes. The browser requires saved valid
placement, displays no automatic printer-selection claim, and downloads only a
bounded generated file. The API rechecks session/role, lifecycle, source hashes,
immutable target/source links and exact version identity; missing content is not
replaced by cached geometry. Two anonymous output slots include active downloads
and close on errors, cancellation, late completion and response termination.

Checks and retained failures are in
[make-plate-export-20261028.json](evidence/gate-13/make-plate-export-20261028.json).
143 focused export/authorization/cleanup tests, all 749 API tests (zero skips), 111 web tests,
typecheck/build and six actual browser/API download workflows pass. Portable
recovery retains the browser-created two-version recipes; source bytes remain
unchanged. Fast switching between instances now resets that instance's numeric
editor state, preventing the first position edit from being overwritten.

Export limits count repeated copies: 256 MiB output and four million triangles,
within the existing worker deadline/memory boundaries. Closed, consistently wound,
positive-volume shells are required; negative cavity shells are unsupported, not
repaired. This does not alter upload limits or certify printability. No slicing,
G-code, profile/settings embedding or printer control is added.

Next: actual Bambu/Orca/Prusa consumer round trips and generated-artifact bridge
handoff, then remaining native/matched activation and final release/security
checks. The final UI-review container is not running yet, and the friend task
remains reserved. Nothing has been pushed or published.

### Follow-up: all three Linux consumer CLI round trips

Bambu Studio 2.8.2.61, OrcaSlicer 2.4.2 and PrusaSlicer 2.9.6+flathub.org now
import/re-export a four-object mixed-unit/rotated fixture successfully. Independent
world-space geometry checks verify winding, counts, placement and separate mesh
resources, with maximum serialization error below 0.000011 mm. The consumer check
uses an explicit 0.0001-mm tolerance; exact producer coordinates and the tighter
planner tolerance are unchanged. Forty Python harness tests pass.

[Consumer evidence](evidence/gate-13/make-plate-consumers-20261028.json) retains exact
binary/archive/runtime identities, commands, outputs and failed attempts. CLI
rearrangement was explicitly disabled. This does not qualify desktop handler/UI,
printer selection, owner Bambu 2.8.0.6, Windows/macOS or native preset activation.
No workstation was modified. Generated-artifact handoff and those remaining checks
still precede a release-ready claim or the final owner UI-review container.

### Latest checkpoint: exact generated-plate bridge handoff

The second outage left Git intact: full integrity verification passed without a
new repair. The resumed work now connects saved valid plates to an explicit
Bambu/Orca/Prusa choice and a user-initiated, short-lived **Open in…** link.
Generated plates use separate download-only authority, not a stored-asset grant
or preset-import capability. Revocation, lifecycle and full source bytes are
rechecked on redemption. The bridge verifies size/identity/SHA-256, refuses
redirects and removes partial downloads without overwriting existing files.
No slicing, settings embedding, printer selection or control is added.

All 802 API tests, 130 web tests/typecheck/build, six real browser/API workflows,
three-adapter CA-verified HTTPS wire checks, full Go race/vet and six platform
cross-builds pass. Native Windows passes the three new download/protocol entrypoints
and their subcases using an exact hash-matched test executable; `cmd ver` reports
`10.0.26200.9711`. This is synthetic no-UI qualification under the existing
administrator-enabled SSH token, not ordinary non-admin or native slicer proof.
The [source-bound manifest](evidence/gate-13/make-plate-handoff-20261028.json)
retains successful captures, output hashes, browser recovery and failed attempts.

**Release remains open:** native preset UI/profile/version checks and matched
production import dispatch; native desktop slicer behavior; final MP-4/security
and artifact qualification. Scoped native UI/profile-read permission was requested
separately and is not assumed. No manual-test chores are assigned in its place.
The final UI-review container is not started, nothing is pushed/published, and the
friend's folder-search task remains untouched.

### October 30: Tailscale reconnection and installed-profile regression

The owner explicitly approved scoped browser/dialog and read-only installed
version/printer-preset checks, retaining the prohibition on slicer launch,
installation, profile/settings changes and security-policy changes. SSH works over
the owner-supplied Tailscale endpoint. It remains an administrator-enabled service
session, separate from the active user desktop; this is not non-admin/UI evidence.
A temporary non-elevated interactive test task was requested separately and has
not been created. The existing synthetic UI runner and production import dispatch
remain unchanged.

Read-only version-resource inspection of Bambu Studio's standard executable reports
`02.08.02.61` (not an observed About dialog). Orca/Prusa executables and system data
were unavailable at the narrowly inspected standard locations; this is not a claim
that no portable/custom installation exists. No installation or broad scan followed.

The separately tagged installed-system diagnostic reproduced
`invalid_machine_identity` on the actual Bambu system data. The same error was
reproduced using the complete public 2.8.2.61 AppImage machine bundle, independently
of the tablet. Its machine index includes the known
[`wrapping_detection_gcode` template](https://raw.githubusercontent.com/bambulab/BambuStudio/926a7192574bcb9b3a732e1ec59a46d79cb45466/resources/profiles/BBL.json),
which was missing from the existing script-exclusion list. The one-name fix
excludes that script before reading, just like the other known templates; it does
not relax machine headers, allow arbitrary includes or obtain geometry from scripts.

Both synthetic regression tests and the complete public-bundle test failed before
the fix and pass afterward. The public bundle produces 56 selectable presets,
three hidden machine templates and 89 excluded scripts; 20 candidates have complete
supported geometry and 36 require review. No geometry or support is invented for
the latter. Existing normalized golden projections remain unchanged. Full tagged
Go race/vet and all six bridge cross-builds pass (275 top-level pass entries,
including seeded fuzz targets, zero skips). Nine native Windows regression tests
also pass. The hash-matched installed-tablet rerun successfully projects 56 Bambu
system presets: 20 geometry-complete and 36 review-required. It does not read user
presets or prove UI behavior. The
[source-bound evidence](evidence/gate-13/make-plate-installed-windows-20261030.json)
retains both reader refusals, the failing pre-fix reproduction and the successful
reruns. Orca/Prusa installed-profile qualification remains open.

This remains a local development checkpoint, not MP-1 closeout or release clearance.
Desktop qualification, matched import activation, final integration/security and
release artifacts remain open. The final UI-review container and the friend's task
remain untouched; nothing is pushed or published.

### October 30: approved non-elevated desktop smoke

The owner subsequently approved a temporary desktop test task, explicitly retaining
all no-slicer/no-installation/no-profile-write/no-policy-change boundaries. A
separate tagged diagnostic ran successfully in the tablet's logged-in session 4,
with a non-elevated token and an input-receiving desktop. It used the production
native helpers and unchanged consent handler/HTML/CSP with synthetic metadata.
The browser fetched the page and a matching window title was observed. Native
folder-dialog close and owning-context cancellation both returned `ui_cancelled`,
with no owned helper left. These are smoke observations, not full paint, focus,
layout, selection/approval, native timeout or production-host lifecycle proof.

Both demand-only tasks (preflight and desktop smoke) were removed. A separate
readback confirms their absence and zero owned test processes. No shared browser
was killed or manipulated; a synthetic test tab may remain after its server closes.
The diagnostic preserves the original manual runner's confirmation/terminal guard;
production import dispatch is still inactive. Targeted Linux race tests pass with
67 top-level entries and zero skips, diagnostic vet passes for Linux/Windows,
and three native Windows contract tests pass. An initial PowerShell test-argument
quoting failure occurred before any UI task and is retained in the
[source-bound evidence](evidence/gate-13/make-plate-desktop-windows-20261030.json).

This resolves the service-session obstacle for bounded desktop checks, not MP-1
closeout. Full native import/consumer behavior, Orca/Prusa installed conformance,
matched activation and final integration/security/release checks remain open.
The final UI-review container is not started; the friend's task is untouched.
No push, tag, release or deployment occurred.
