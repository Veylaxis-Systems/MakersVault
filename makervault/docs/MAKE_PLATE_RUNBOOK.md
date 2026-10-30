# Upload progress and Make Plate — release-scope amendment

**2026-10-30 local implementation/automation closeout:** candidate `a96e928`
implements MP-1 through MP-4, including all three required Bambu/Orca/Prusa
adapters. The production preset-import URI owner is active on Windows/Linux,
separate from file-open authority; explicit consent and server save remain required.
The [current readiness evidence](RELEASE_READINESS_2026-10-28.md) records the
complete API suite, consent/browser/real-API drills, native Windows and Linux
consumer checks, exact release-image recovery, six binary builds and image scans.
The owner accepted documented upstream residuals until November 13; this is not
a clean security scan or permission for the agent to publish.

MP-1: real owner→workers→consent→HTTPS→save passes for all three adapters; Windows
and Linux public vendor projections match. MP-2: planning/editor/source-integrity
checks pass. MP-3: unsliced geometry/placement and exact-file grants pass; Windows
CLI consumers include Bambu 02.08.02.61, Orca 2.4.2 and Prusa 2.9.6. MP-4: schema
4→19, contract-8 raw restore, portable-v2 preset/plate history, authority revocation,
new identity, fresh startup and exact stopped rollback pass on the selected images.
Final owner UI review and publication remain pending. Native GUI appearance,
automatic printer selection, physical keys/printers, ARM-native execution and new
Mac import are not inferred from this automation. See Known Limitations.

### Historical execution checkpoints

The dated slices below retain their original incomplete/inactive statuses as
history; the October 30 closeout above supersedes their next-step instructions.

**Implementation continuation, October 28:** the owner reaffirmed that Bambu,
Orca and Prusa preset-import adapters all remain required. MP-1c now has the
schema-18 storage/claim/approval/commit implementation, portable v2 content and
raw recovery contract 7. The API suite passes 470 tests; `make -k verify` and the
fresh schema-18 container lifecycle run pass. The additive migration runner now explicitly
begins a SQLite transaction before DDL, with an interrupted-upgrade rollback test.
Normalized import/override batches also have a cumulative one-million polygon
pair-check budget before quadratic validation; this limits metadata validation
work, not model uploads, file sizes or library size. Users can narrow a preset
selection and retry. Existing 100-preset/2-MiB submission caps remain unchanged.

Isolated Windows x64 execution passes all five synthetic preset package suites
(164 top-level pass entries, including seeded fuzz targets), including native
identity reopening and offline-file refusal. The SSH token is administrator-enabled;
this is **not non-admin qualification**. No UI, real profiles, slicer launch,
installation or policy changes occurred. Native UI/application/version properties
remain unobserved. MP-1 stays open and production import dispatch stays inactive.

**Three-adapter continuation, October 28:** independent Orca JSON and Prusa INI
projections, explicit-vendor read-only discovery and private-worker operations now
join Bambu. All three have shared API/bridge golden fixtures and persistence tests.
Race/vet, six-target cross-builds and 179 native Windows synthetic top-level entries
pass. SHA-bound pinned public profiles also project successfully for each adapter;
this is source-format evidence, not installed-application qualification. No real
profiles or native UI were accessed. Local consent integration, authenticated
end-to-end import and the rest of Make Plate remain open and inactive. See the
[adapter evidence](evidence/gate-13/make-plate-adapters-20261028.json).

**Three-adapter local consent continuation:** the session now binds the requested
adapter and adds explicit vendor selection for Orca/Prusa, without HTTP paths,
automatic user-profile inclusion or changes to Bambu's sequence. The ordinary
Linux suite passes 240 top-level entries under the race detector with no skips,
including unprivileged permission and bind-mount negatives; Windows passes 184
synthetic entries. The browser run passes 67 scenarios across three engines and
two widths, including 12 adapter flows/84 new stage checks. No real profile/native
UI or authenticated remote transfer is implied. Production dispatch stays inactive;
next connect the separate scoped claim, matching-code approval and staged import.
The [consent evidence](evidence/gate-13/make-plate-consent-adapters-20261028.json)
retains the initial cross-build capture cut off by the wrapper; it is not a pass.

**Scoped-transfer/review continuation, October 28:** the strict HTTPS Go client,
separate local connect/matching-code/read/send sequence and Machine-scoped web
review/settings panel now exist. Real Go/Python HTTPS claim→approval→staging→commit
passes independently for Bambu, Orca and Prusa in a disposable fixture vault.
The browser cannot save without explicit selections; refresh pins the reviewed
version, overrides require confirmation, and archive/restore preserves snapshots.
Checks pass: 251 Linux race-tested top-level entries with no skips, 195 native
Windows synthetic entries, 103 local HTTP/browser scenarios, 30 web-panel workflows,
91 web unit tests/typecheck/build, six-target builds and a short protocol fuzz run.
See [transfer evidence](evidence/gate-13/make-plate-transfer-20261028.json), including
four retained failed attempts and their fixes. Production main/handler dispatch
is unchanged. Native desktop UI, installed profile/version conformance and matched
activation remain open; the Windows token is still administrator-enabled. This is
not MP-1 closeout or a completed Make Plate feature. Continue safe MP-2 foundations
while native permission/qualification remains separately unresolved; no later gate
may mask or waive MP-1's open checks.

**Decision date:** 2026-09-12. **Entry:** `4858147` (schema 17).
**Status:** MP-0 and [ADR 0020](adr/0020-printer-presets-and-plate-recipes.md) accepted
2026-09-12. MP-1 is in progress: Bambu projection, Linux file access and the
single-use supervisor, Bambu manifest index, anchored location inspection and
explicit-machine content discovery, bounded saved-user machine projection,
local account choices/native location hints, and the inactive local selection/
consent session/page and bounded loopback host are locally verified. Windows hint
lookup uses the bounded private worker. MP-1b-9a adds actual HTTP/browser evidence;
MP-1b-9b-1 adds the inactive Windows UI helper foundation and owned-URL launch.
MP-1b-9b-2 adds inactive Linux fixed-tool helpers with isolated exec/policy evidence.
MP-1b-9b-3 wires the asynchronous consented picker with synthetic HTTP/browser
evidence. Independent version/profile observations and native Windows/Linux desktop
qualification remain open. MP-1b-9b-4a prepares the separately tagged native UI
runner and [operator packet](MAKE_PLATE_NATIVE_QUALIFICATION.md); next is scoped
hands-on execution in MP-1b-9b-4b, not production activation.
MP-1b remains open and inactive in production.
An owner-provided Intel Mac passes 34 default and 42 ordinary experimental unit
checks; two additional counterexamples reproduce failed pre-open safety properties.
The macOS reader experiment is explicitly build-tagged and **excluded from normal
builds**, which still refuse preset reads. An OS-enforced boundary remains unresolved.
End-user preset discovery/import and Make Plate are not implemented.
The owner approved [MS-1's bounded feasibility assessment](MAKE_PLATE_MACOS_SAFETY_PROPOSAL.md),
now [completed NO-GO](evidence/gate-13/MAKE_PLATE_MACOS_MS1_RESULTS.md): no supported
pre-open enforcement mapping was established for the candidate. MS-2 did not open.
The owner [approved deferring only new Mac preset import for v5.1](evidence/gate-13/MAKE_PLATE_MACOS_DEFERRAL.md).
Existing Mac file-open support stays unchanged. No native packaging or activation
is approved; next MP-1b work is Windows/Linux Bambu discovery and native qualification.

The owner requested review of the working ROADMAP notes from line 349, then
approved the proposed bounded direction: “lets defer CNC for a later release …
The other features lets deffinetly do it”. This authorizes local implementation,
not publication, a production deployment, or an automatic Gate 13 closeout.

## Release scope

- Visible 0–100% byte-weighted upload transfer progress, saved/failed counts and
  finalizing state. Existing upload limits, folder placement and Project membership
  remain unchanged. No server upload-job/resume system is implied.
- Extend the existing Go bridge; no second mandatory helper. It runs on the
  **slicer workstation**, which may differ from the Docker host.
- User-initiated discovery/import/refresh of printer presets, starting with Bambu
  Studio against the owner's Windows tablet, followed by OrcaSlicer and separately
  qualified PrusaSlicer support. A parser or cross-build alone is not qualification.
  New macOS workstation preset discovery/import/refresh is deferred from v5.1 by
  the owner's September 13 decision; Windows/Linux remain in this release scope.
- Versioned, typed printer-preset snapshots linked to the existing MachineProfile
  identity. Include normalized units/origin, bed polygon/exclusions, maximum height,
  nozzle variant, source identity/version and explicit user overrides. Do not treat
  discovered presets as evidence of owned or online physical printers.
- Project Make Plate: exact selected STL revisions and quantities, chosen preset,
  conservative bounding-box packing with 90-degree rotations, configurable spacing,
  manual movement/rotation, boundary/exclusion/height checks and interactive preview.
- Save a plate recipe and export an editable multi-object 3MF; open it through the
  existing exact-file grant and explicitly selected local slicer. Preserve source
  bytes and object scale; never silently shrink parts to fit.
- Plate computation remains possible with a saved preset when the relay is offline
  and MakersVault is available. Local slicer launch requires the workstation bridge.

**Deferred:** new macOS workstation preset discovery/import/refresh; CNC/CAM
integration and CNC-specific adapters; full 3MF/STEP input
conversion for plate generation; resin workflows; background profile synchronization;
advanced nesting, automatic orientation/supports, multi-plate splitting, material
grouping, direct printer discovery/status/control, queues, USB/serial integration.
Existing file-open adapters and descriptive CNC machine records are not removed.
No server-side slicing, G-code generation, printing or manual-thumbnail requirement.

If a supported slicer needs more work than its gate permits, report the evidence
and ask the owner to trim support rather than silently promising or removing it.

### Platform scope after the Mac-import deferral

Current supported feature scope; platform and version-specific evidence remains
bounded by the October 30 checkpoint above.

| Workflow | Windows/Linux | macOS |
|---|---|---|
| New workstation-local preset discovery/import/refresh | Implemented; explicit local read/send and server save | Deferred from v5.1; default reader refuses requests |
| Existing model-file handoff/protocols | Unchanged; remaining native checks apply | Unchanged; actual app/signing/distribution checks still apply |
| Browser use of stored presets, plate editing and recipes | Implemented; three-engine automation | Browser feature implemented; no local profile scan implied |
| Editable 3MF export and selected-slicer handoff | Implemented; versioned Linux/Windows CLI geometry evidence | Existing file-open path unchanged; no new Mac-native slicer certification |

The deferral applies to the **bridge workstation**, not the browser or Docker host.
Future capability/error handling must explain the unavailable local import action
without hiding unrelated Mac browser workflows or offering an unsafe fallback.
No new manual preset or image-upload requirement is introduced. Re-entry into Mac
import requires the [accepted decision's safety/qualification checkpoints](evidence/gate-13/MAKE_PLATE_MACOS_DEFERRAL.md).

## Architecture boundaries

1. Extend [ADR 0013](adr/0013-descriptive-machine-profiles.md) through explicit typed
   preset/plate schemas, not an unrelated machine registry or arbitrary settings bag.
   Multiple nozzle presets may reference one Machine. Preserve nullable/neutral
   associations, immutable prepared metadata and current lifecycle semantics.
2. Profile reading is allowlisted, read-only and bounded. Resolve inheritance with
   path, size and cycle limits; do not guess missing geometry. Present selection
   before import; never send slicer credentials, access codes, scripts or arbitrary
   local paths to MakersVault. Keep overrides separate from imported values.
3. Profile metadata transfer needs its own narrowly scoped authorization. Current
   download-only handoff grants must not gain write authority. Bind any new import
   authorization to the account, origin, workstation/request and bounded operation;
   require explicit approval, expiry/replay controls and revocation. No remote
   command definitions, general filesystem service or broad LAN listener.
4. Plate recipes retain exact artifact revision IDs/hashes, instance transforms,
   preset snapshot/version and algorithm version. Profile refresh or new model
   revisions never silently rewrite an existing recipe. Define missing-source,
   Trash, archive, export and recovery behavior before schema implementation.
5. Manufacturing geometry must not be derived from flattened preview geometry.
   Keep computation isolated, cancellable and budgeted without lowering library
   upload limits. Preserve original STL bytes; validate units/scale before arranging.
   A packing failure is not mathematical proof that no possible arrangement exists.
6. Generated 3MF contains unsliced geometry and placement, never stale prepared
   G-code or inherited print-time/compatibility claims. A layout check is not print
   safety certification. Slicers retain responsibility for machine-specific processing.
7. Prove object count, dimensions, transforms, individual editability and printer
   selection in actual slicer versions. A valid ZIP/XML file is insufficient.
   Keep all old protocols and role/extension restrictions through the transition.

## Gates and required truth

| Gate | Scope / exit evidence | State |
|---|---|---|
| UP-1 | Shared transfer progress plus accessible UI; truthful finalizing/error states, nested folders/Project membership, mixed file sizes, empty files, unknown progress and session failure. Unit/type/build plus browser transport/workflow checks | VERIFIED — [84 tests and three-engine results](evidence/gate-13/UPLOAD_PROGRESS_RESULTS.md); owner directed continuation on 2026-09-12 |
| MP-0 | Final preset/recipe/import contracts, authority and migration/recovery decisions; existing manual-installer parity/macOS pairing repairs with failing-old-source regressions; fixture inventories for named slicer versions | ACCEPTED 2026-09-12 — [contracts/29 bridge tests/six cross-builds](evidence/gate-13/MAKE_PLATE_MP0_RESULTS.md); native device checks remain open |
| MP-1 | Windows/Linux Bambu preset discovery/import/explicit refresh, inheritance/geometry/secret filtering and authorization negative controls; saved snapshots usable without relay. Then Orca and Prusa conformance recorded independently | IN PROGRESS — Mac-local import deferred by owner; Windows/Linux discovery/consent, native Windows/lifecycle and persistence/recovery remain open; browser planning scope unchanged |
| MP-2 | STL instances, saved recipe lifecycle, deterministic conservative packing/manual editing, source preservation, boundary/height checks, cancellation and memory/time limits, tablet interaction | IN PROGRESS — geometry, schema-19 recipe recovery, source-selection/planning/lifecycle API and three-engine browser editor verified; owner acceptance and native prerequisites remain separate |
| MP-3 | Editable unsliced 3MF, scoped generated-artifact handoff and actual Bambu/Orca/Prusa round trips; no stale prepared data, silent scale changes or shell/default-opener fallback | IN PROGRESS — generation/download, three Linux CLI geometry round trips and exact generated-artifact bridge download implemented and automated; native desktop handler/slicer/printer-selection behavior remains unqualified |
| MP-4 | Migration/export/backup/restore/rollback, auth/audit/abuse checks, matched web/API/bridge evidence and updated release limitations; rejoin Gate 13C | NOT STARTED |

Each completed slice records exact source/build, commands, expected/actual results,
failed attempts and remaining owner input, then returns to the governing runbook's
re-cock protocol. New gate numbers do not reset or falsely close Gates 0–13.

### MP-1 execution slices

- **MP-1a:** Pure, bounded Bambu document projection, authored fixtures, normalization,
  redacted failures and parser fuzzing. No filesystem/network/CLI activation or DB
  change. [VERIFIED at `a88de92`](evidence/gate-13/MAKE_PLATE_MP1A_RESULTS.md): 47 bridge/parser
  unit tests, seeded/short fuzz run, vet and six-target cross-builds pass. Source-format
  evidence is separate from actual installed-profile support.
- **MP-1b:** Bounded workstation source discovery and explicit local selection;
  known-root/version observations, symlink/reparse/mount/special-file controls,
  cancellable I/O and native path fixtures. Do not treat download-origin trust as
  consent to share metadata, and do not enable incomplete remote import flows.
  First [MP-1b-1 slice at `8a9b424`](evidence/gate-13/MAKE_PLATE_MP1B1_RESULTS.md)
  verifies Linux held-handle listing/loading, including unprivileged permissions,
  same-device bind rejection and race controls; 68 unit tests/race, vet, six target
  builds and two short fuzz runs pass. Subsequent [MP-1b-2 at `60bd90c`](evidence/gate-13/MAKE_PLATE_MP1B2_RESULTS.md)
  implements the Windows NTFS reader and isolated self-worker. 80 unit tests/race,
  six target builds and four short fuzz runs pass on Linux; Windows native reader
  tests are only compiled. **MP-1b is not complete:** native Windows/lifecycle
  qualification, matched consented Windows/Linux worker integration, known
  locations/manifest discovery, local selection and version observations remain.
  Bambu discovery and native qualification remain pending; no CLI activation.
  Mac-local import is explicitly deferred by the later owner decision below, not
  qualified by its historical experiment. Existing Mac file-open support stays in scope.
  The owner subsequently supplied a Mac for scoped tests. [Native results at
  `79ac9a0`](evidence/gate-13/MAKE_PLATE_MAC_NATIVE_RESULTS.md) record macOS 15.7.9
  (24G830), x86_64: 34 unit tests plus four seeded fuzz targets pass without a
  toolchain/app install. Ordinary worker timeout/cancel/reaping and unsupported
  reader responses are verified; the two successful-file-reader tests are explicitly
  unrun. No native race detector, Apple Silicon, filesystem or slicer qualification.
  Test files were removed and OpenClaw was untouched.
  The subsequent owner-authorized [Mac reader experiment at `907cddd`](evidence/gate-13/MAKE_PLATE_MAC_READER_RESULTS.md)
  passes 34 default and 42 ordinary experimental checks, including both successful
  worker reader tests in the experimental variant, plus eight seeded fuzz targets.
  Two additional counterexamples reproduce failed special-file pre-open properties;
  post-open APFS checks also do not establish mount/recall prevention. The experiment
  is build-tagged, not release-qualified; the default reader remains unsupported.
  Three failed native attempts are retained; four temporary remote fixture directories
  were removed, SSH closed and OpenClaw left untouched. Next review an OS-enforced
  macOS boundary before enabling it; any material contract/support change needs an
  explicit owner decision. This neither closes MP-1b nor changes existing Mac file-open
  support. Native Windows, real profiles and matched consented integration remain open.
  The owner subsequently authorizes preparation of the
  [macOS safety proposal](MAKE_PLATE_MACOS_SAFETY_PROPOSAL.md). It recommends **MS-1
  only**, one supported-API/embedded-reader feasibility pass with explicit stop
  conditions. MS-2 native proof and MS-3 integration require separate checkpoints;
  no custom-SBPL shipping dependency, toolchain installation or automatic deferral.
  The owner subsequently approves MS-1. Its [NO-GO assessment](evidence/gate-13/MAKE_PLATE_MACOS_MS1_RESULTS.md)
  identifies missing supported special-file/mount/recall enforcement and unresolved
  XPC lifecycle equivalence. The approved early-stop rule applies; MS-2 did not open.
  The owner then [accepts the new-Mac-preset-import-only deferral](evidence/gate-13/MAKE_PLATE_MACOS_DEFERRAL.md)
  for v5.1. Existing Mac file-open and planned browser Make Plate workflows remain
  in scope; further Mac reader research needs separate direction. Native code, SDKs
  and the owner's Mac were not changed. The subsequent [MP-1b-3 manifest substep
  at `a9a44ca`](evidence/gate-13/MAKE_PLATE_MP1B3_RESULTS.md) reads only fixed BBL.json,
  returns a bounded local index and maps explicit exact identities to basenames.
  It never follows references or confuses bundle version with application version;
  template entries are not asserted to be selectable printers. 90 unit tests/race,
  vet, six target builds and five fuzz smokes pass on Linux; one interrupted outer
  capture is retained separately. Next: adapter-owned root planning/local root and
  account selection, manifest-to-document identity and parent closure, independent
  app-version observations and native Windows/lifecycle qualification. Keep
  production scans inactive; no installed profiles or user-facing discovery qualified.
  Subsequent [MP-1b-4 at `123e0ba`](evidence/gate-13/MAKE_PLATE_MP1B4_RESULTS.md) adds
  unobserved known-location plans and held-parent inspection of one explicit data
  root/account. Manifest and user filename indexes share a deadline/entry budget;
  no account or app version is guessed. 104 unit tests/race, vet, six target builds
  and six fuzz smokes pass; Windows is compiled only. Next bind actual profile
  identities/parent closure and instantiation. Native hint acquisition, account
  enumeration/local selector, independent versions, native Windows/lifecycle and
  matched consented integration remain open. Production main stays unchanged.
  Subsequent [MP-1b-5 at `535a0a1`](evidence/gate-13/MAKE_PLATE_MP1B5_RESULTS.md)
  binds actual manifest/document identities, validates exact parent chains and
  offers only explicit instantiation under one held root/shared file-byte-time
  budget. Script entries are excluded before open; selected geometry is freshly
  projected or explicitly incomplete. 123 unit tests/race, vet, six target builds
  and seven fuzz smokes pass. **Next MP-1b-6: ordinary saved-user machine JSON**,
  whose writer does not guarantee system-style type/instantiation headers; these
  shapes remain unsupported, not guessed. Local selector/native hints, independent
  versions/real profiles, native Windows/lifecycle and consented activation stay open.
  Subsequent [MP-1b-6 at `ff310d7`](evidence/gate-13/MAKE_PLATE_MP1B6_RESULTS.md)
  adds saved-user machine-folder projection with required user/version headers,
  explicit hidden-state handling and no generic/system schema relaxation. The
  same new public-API test reproduces old `535a0a1` rejection, then passes; 136
  unit tests/race, vet, six target builds and eight fuzz smokes pass. App version
  remains unobserved; nested custom bases/version suffixes and real profiles are
  not qualified. **Next MP-1b-7: bounded account-choice enumeration/native hints**,
  keeping names local and no automatic/default account choice or production dispatch.
  Local picker/consent, independent versions and native Windows/lifecycle stay open.
  Subsequent [MP-1b-7 at `9a72c91`](evidence/gate-13/MAKE_PLATE_MP1B7_RESULTS.md)
  adds bounded metadata-only local account choices and unobserved native hints,
  without account selection or worker environment expansion. 152 unit tests/race,
  vet, six target builds and nine fuzz smokes pass; native Windows is compiled only.
  Hint lookup is not yet hard-deadline isolated. **Next MP-1b-8: local root/account
  picker and consent-session foundation**, including bounded hint lifecycle before
  activation. Native Windows/real profiles, independent versions and matched main
  remain open; no production scan or import is enabled.
  Subsequent [MP-1b-8 at `dafb3fb`](evidence/gate-13/MAKE_PLATE_MP1B8_RESULTS.md)
  adds an inactive local root/account/preset picker, expiring consent session and
  guarded HTTP handler, with explicit local-read approval, fresh exact-byte review
  and one-use local consumption. Windows native hints use the existing bounded
  worker without broader inherited environment. 172 unit tests/race, vet, six
  targets (30 builds), ten fuzz smokes and 36 synthetic browser rendering checks
  pass; two initial narrow-layout failures are retained and corrected. This is
  not a running listener, browser launcher, authenticated import or saved preset.
  **Next MP-1b-9: isolated local-server/browser-launch lifecycle harness**, including
  actual HTTP form behavior, connection/time limits, teardown and bounded native
  custom-root selection. Keep main/protocols inactive until native Windows/hint/
  reader/lifecycle, independent versions, real profiles and matched dispatch gates
  are met. MP-1b and MP-1 remain open.
  Subsequent [MP-1b-9a at `c7099ad`](evidence/gate-13/MAKE_PLATE_MP1B9A_RESULTS.md)
  supplies the numeric-loopback host, connection/handler/time budgets and bounded
  cancellation/expiry/consumption teardown. Actual browser forms exposed an
  Origin-null incompatibility; same-origin referrer policy fixes it while preserving
  exact Origin/CSRF checks and withholding cross-origin Referer. 181 unit tests/race,
  vet, six targets (30 builds), ten fuzz smokes and 25 real-HTTP browser scenarios
  pass; four failed captures remain recorded. MP-1b-9 is split, not closed:
  **next MP-1b-9b is bounded native browser/folder-picker helpers and owner lifecycle**.
  No native helper, installed-handler change, production caller, remote import or
  real-profile qualification is delivered; matched/native/version gates still apply.
  Subsequent [MP-1b-9b-1 at `e8eddf2`](evidence/gate-13/MAKE_PLATE_MP1B9B1_RESULTS.md)
  adds private bounded Windows browser/folder helpers and one-attempt owned-URL
  launch with failure/cancellation revocation. 194 unit tests/race, vet, six targets
  (36 builds), 12 fuzz smokes and 25 actual-HTTP browser scenarios pass; 29 artifact
  hashes checked. Windows UI is compiled only, never natively executed. Browser
  acceptance is not readiness; picker flags do not confine Shell browsing.
  **Next MP-1b-9b-2: Linux native helpers**, followed by asynchronous consented custom
  selection and matched/native qualification. No production dispatch, remote import,
  real-profile/version qualification or MP-1b-9b/MP-1b closeout.
  Subsequent [MP-1b-9b-2 at `47943b0`](evidence/gate-13/MAKE_PLATE_MP1B9B2_RESULTS.md)
  adds fixed root-owned GIO/Zenity invocation, held-ELF same-PID exec, Linux desktop
  environment/output controls and browser private-pipe isolation. 200 unit tests/
  race, vet, six targets (36 builds), 13 fuzz smokes and 25 actual-HTTP browser
  scenarios pass; 29 artifact hashes checked. Ordinary Linux exec is exercised,
  not actual GIO/Zenity desktop behavior. Conventional tool/session prerequisites
  and native Windows/Linux qualification remain explicit before activation.
  **Next MP-1b-9b-3: asynchronous consented custom-folder selection**, without HTTP
  paths or longer handler deadlines. No production dispatch, remote import or gate closure.
  Subsequent [MP-1b-9b-3 at `1399ba4`](evidence/gate-13/MAKE_PLATE_MP1B9B3_RESULTS.md)
  adds explicit asynchronous session-owned selection, read-only refresh, picker-only
  cancellation and a private unselected root choice requiring confirmation before
  preset reads. 206 unit tests/race, 219 top-level / 462 inclusive passes, vet,
  36 cross-builds, 13 fuzz smokes and 55 HTTP/browser scenarios pass; 62 artifact
  hashes checked. One ambiguous referrer-harness failure and one incomplete capture
  remain recorded. HTTP deadlines, production dispatch, providers/API/schema unchanged.
  **Next MP-1b-9b-4: matched native Windows/Linux qualification package and scoped
  execution**, including independently observed profiles/versions and lifecycle.
  Synthetic dialogs do not qualify native UI. No activation, import or gate closure.
  Subsequent [MP-1b-9b-4a at `01594bd`](evidence/gate-13/MAKE_PLATE_MP1B9B4A_RESULTS.md)
  prepares a separate build-tagged native-UI runner with synthetic-only metadata,
  exact terminal consent and no file-worker dispatch. 215 unit tests/race, vet,
  48 builds, 14 fuzz runs and 55 browser regressions pass; 58 artifact hashes checked.
  An initial location-planner fuzz deadline failure remains retained; unchanged full
  rerun passed. Four Windows/Linux candidate executables are hashed, not native UI
  qualified. Existing runtime files/main/API/schema/providers stay unchanged.
  **Next MP-1b-9b-4b: target identity, permission and approved hands-on UI checks**
  using the [operator packet](MAKE_PLATE_NATIVE_QUALIFICATION.md). Native hints/readers,
  real profiles/versions and matched production dispatch still require separate review.
- **MP-1c:** Scoped claim/review/commit authority plus immutable preset storage and
  its additive migration, portable v1/v2 and raw-recovery counterparts as one coherent
  persistence slice. Shared strict wire fixtures must prove API/bridge parity.
  Implemented and automated checks pass on October 28 (470 API tests, 35 Python
  harness tests, 28 Node harness tests, ordinary bridge tests/build, existing web
  test/build layer, Compose/smoke/containment/virtual-passkey checks). The HTTPS
  lifecycle drill proves schema 4→18, raw contract-7 restore with destroyed import
  authority and retained preset history, portable v2/schema-18 recovery without
  imported authority, and exact stopped schema-4 rollback. This is a persistence
  checkpoint, not MP-1 acceptance or end-user import activation. See the
  [source-bound capture](evidence/gate-13/make-plate-persistence-20261028.json).
- **MP-1d:** End-to-end browser/bridge/Bambu import/refresh, offline saved presets,
  privacy/role/revocation controls and actual version-specific application evidence.
  Orca and Prusa coverage remains independently required or explicitly re-scoped
  by the owner; a Bambu parser pass does not silently qualify the other adapters.

These slices sequence the accepted scope; they do not close MP-1 early or defer
its data-recovery requirements to MP-4.

### MP-2 entry: full geometry and bounded computation

The first slice is pure STL analysis/placement plus a private Linux API-runtime
worker, not a route, schema, storage migration or UI. It does not depend on new
workstation UI permission and does not close MP-1's native/activation gaps.
The [entry-slice evidence](evidence/gate-13/make-plate-geometry-20261028.json)
records 533 passing API tests, including 58 new geometry/worker cases, with no
skips in the unprivileged isolated Linux container. Real child-process tests cover
resource limits, denied memory allocation, timeout/cancellation/reaping, bounded
pipes, descriptor/environment restrictions and original-byte preservation.

Initial implementation bounds, separate from **unchanged library upload limits**:

- One analyzed STL: 128 MiB and 2,000,000 triangles, streamed in at most 1,024-facet
  binary blocks or 4,096-byte ASCII lines. Check every coordinate and the SHA-256
  of the complete original bytes, not sampled/flattened preview geometry.
- A layout: at most 100 expanded instances, a two-million-operation geometric
  work budget, deterministic area/extent/identity ordering and only 0/90-degree
  automatic rotations. A budget/heuristic failure means not placed by this
  arrangement, not mathematical impossibility. No shrink-to-fit.
- One worker: 15 seconds CPU/cooperative computation, 20 seconds parent wall
  budget, 512 MiB address-space ceiling, 512 KiB request and 64 KiB response.
  Two in-flight workers per API process; no unbounded queue. Source descriptors
  must already be authorized, read-only and regular; no path arrives in the worker
  request. No ambient app secrets or unrelated descriptors are inherited.
- Cancellation kills/reaps the owned child. If a kernel-blocked child cannot be
  reaped promptly, its capacity slot remains reserved for the bounded background
  reaper. This is not a hard-real-time guarantee, filesystem/network sandbox or
  proof of cleanup after parent crash. Non-Linux API runtimes refuse this worker;
  the supported Docker API runtime is Linux regardless of browser/workstation OS.
- Default spacing is 2 mm and bed clearance 1 mm, each explicitly adjustable
  within 0–100 mm. Layout tolerance is 0.000001 mm. Test the actual bed/exclusion
  polygons, all conservative envelopes, inter-object gaps and maximum height;
  disallow floating/below-bed placement. Manual Z rotation is supported by the
  core; interactive manipulation still needs implementation and tablet checks.

STL analysis reports units as undeclared. The later UI/API must require explicit
mm/inch dimension confirmation before planning, recording conversion 1 or 25.4.
The original coordinate system is retained; a recorded translation grounds the
rotated envelope without modifying bytes. No manifoldness, wall thickness,
support, machine compatibility or print-safety certification is implied. Binary
attribute words are not interpreted as colors/settings; source bytes remain intact.
Multiple ASCII solids and malformed/nonfinite/ambiguous input fail explicitly.

Format and process references: [original STL interface description](https://www.fabbers.com/tech/STL_Format),
[Python subprocess descriptor/session controls](https://docs.python.org/3.11/library/subprocess.html)
and [OS resource-limit semantics](https://docs.python.org/3.11/library/resource.html).
The resource choices above are MakersVault implementation budgets, not claims
that the formats or Python mandate those numbers.

### MP-2 recipe persistence and recovery checkpoint

Migration 19 now adds Project-owned recipe identities, immutable versions and
separate nullable live source/target links. Embedded source identities/digests,
units/transforms and complete preset/Machine snapshots survive deletion as
tombstones. Database triggers protect immutable content and lifecycle cleanup
with SQLite foreign-key checking both on and off; existing connection policy is
unchanged. Active recipe names are unique per Project. No recipe byte cache exists.

The coherent counterpart ships with the schema: portable v2 required feature
`plate-recipes-v1` stages schema 19, Project export format 3 includes an explicit
detached-source closure, and raw recovery contract 8 inventories/audits recipe
history. Old v1, preset-only v2 and raw contracts 2–7 remain readable and are
re-audited. Recipe geometry verdicts are recomputed independently during recovery;
actual source availability and manufacturing safety are separate properties.
Project ZIP exports hash referenced bytes actually written, refusing publication
if they differ from the saved identity. Nested artifact-history format stays 2.

All **597 API tests** pass, including 64 new recipe contract/persistence tests, with
no skips. The standard-library verifier runs without site packages or application
imports. The 35 Python and 28 Node harness tests and release contract pass. A fresh
disposable HTTPS container lifecycle proves schema 4→19, two-version recipe
preservation through raw/portable recovery, destroyed copied authority, clean new
identity startup and exact stopped schema-4 rollback. The lifecycle recipe is
explicitly seeded offline; this is not evidence of a public recipe creation API.

The [source-bound recipe manifest](evidence/gate-13/make-plate-recipes-20261028.json)
retains all attempts. In particular, the two-version container fixture caught a
real importer collision: instance inventory keys lacked their version identity.
The importer now shares the verifier's composite key, with a two-version roundtrip
regression. Other retained failures were fixture/import-path or expected-report
updates; no archive checks, TLS or database invariants were relaxed.

Recipe metadata is capped at 1 MiB, 100 instances, 32 unique STL revisions,
256 MiB aggregate source bytes and four million source triangles. Repeated
instances count once toward source-analysis budgets. These are planning limits,
not library upload/storage caps; the source-selection UI must explain them.

The subsequent checkpoints below implement authorized source analysis, cancelable
arrangement/validation, optimistic recipe lifecycle and browser editor integration.
MP-3 still owns editable unsliced 3MF and real consumer qualification.
MP-1 native UI/profile/version/matched dispatch remains open and inactive. This
checkpoint is not MP-2 acceptance, final release qualification or the requested
end-of-work UI-review container. Owner documents and the contributor task remain
untouched; no push or publication.

### MP-2 planning API checkpoint

The Project-scoped analysis/layout and recipe creation/version/history/archive/
restore/deletion routes are now implemented. All routes appear in the exhaustive
authorization inventory: ordinary writes require `content.manage`, reads use
`vault.read`, and permanent deletion requires recent-auth Administrator permission,
an archived recipe and typed confirmation. Audit records action/object identifiers,
not source paths or request bodies. Browser-supplied source bounds, local paths,
hidden scale and unconfirmed units are rejected. HTTP JSON is capped before parsing
and rejects duplicate fields, nonfinite numbers and malformed/deep input.

Each planning operation rechecks the current account/session, Project, exact
revision and target before computation and again before returning/saving. New
sources must be active Project members. Sources are opened through managed/mounted
root policy and held read-only regular-file handles, fully hashed/analyzed, and never
rewritten. Saves use an immediate database transaction with an expected current
version; concurrent changes fail rather than overwrite. Existing detached sources
remain detached. Historical deleted/unavailable links retain descriptive geometry
and warnings, never reconnect to a reused ID. Ready metadata whose original bytes
cannot actually be read fails explicitly rather than claiming verified availability.

Two in-flight planning operations per API process share a 20-second deadline across
all source analyses and layout workers; there is no waiting job queue. Disconnect,
caller cancellation and timeout signal owned work. A filesystem-blocked parent
thread retains its slot until it really finishes, even after an HTTP timeout. This
does not promise hard-real-time kernel I/O or a filesystem sandbox. Availability and
`can_generate` describe this operation only; export must still recheck source bytes.
Cancellation near commit can leave a completed save; reload history before retrying.

The [source-bound planning evidence](evidence/gate-13/make-plate-planning-20261028.json)
records **684 passing API tests, 87 new planning/source/job/service/HTTP cases, no
skips**. Coverage includes real managed and mounted resolution, real geometry child
processes, an actual ASGI disconnect, capacity retention, role/session/source races,
optimistic-version conflicts, full-byte preservation and recent-auth deletion.
The initial full-suite wrapper expired at 120 seconds and has no completion result;
it is retained as incomplete, not counted. The subsequent complete capture passed
in 176.475 seconds with unchanged API source bytes.

This is an API checkpoint, not editor qualification, MP-2 acceptance, export/handoff
or a final release candidate. Native MP-1 prerequisites and production bridge
activation remain open. No live vault, native workstation UI or public repository
was changed. The end-of-work local UI-review container is still pending completion.

### MP-2 browser editor and actual API integration checkpoint

Projects now expose an explicit **Make Plate** action and saved plate history.
The editor selects an exact current/historical STL primary revision from active
Project members, analyzes its full original bytes, shows interpreted dimensions,
and requires explicit mm/inch confirmation before adding quantities. Changing
units requires another confirmation and clears placement. It never shrinks a part,
uploads a manual image or uses browser thumbnail meshes as authoritative geometry.

The top-down interactive preview shows conservative bounding boxes over the actual
bed/exclusion polygons, not model silhouettes. Move with mouse/pointer, keyboard
arrows or numeric XY controls; manual Z rotation explicitly grounds the lowest
point. Duplicate/remove instances, adjust spacing/clearance, arrange and validate
through the bounded API. Edits invalidate prior verdicts and positive messages.
Unplaced/invalid drafts remain savable with warnings. Saved/archived/deleted target
snapshots, detached/unavailable source states and immutable version history remain
visible; Viewer is read-only. No automatic new revision or target substitution.
Abortable requests include a warning that a cancelled save may already have
committed and needs a list/history reload before retrying.

The [editor evidence](evidence/gate-13/make-plate-editor-20261028.json) records:

- 103 web tests (12 new), TypeScript and production web build passing.
- 15 isolated React StrictMode browser workflows across Chromium/Firefox/WebKit,
  at 1024×768 and 390×844, including explicit units/quantities, real mouse drag,
  keyboard/numeric rotation, conflict-preserved drafts, history, archive/restore,
  cancellation and Viewer read-only behavior. These use synthetic API responses.
- Six additional workflows against the **complete main API**, real browser
  session/CSRF, actual geometry subprocesses and SQLite. Each saves a valid two-
  instance layout, deliberately overlaps the parts, sees the real spacing warning,
  saves a truthful invalid second version, and verifies unchanged first history.
- The disposable database ends with seven recipes, 13 versions and 25 instance
  records including its one seeded baseline. Original STL bytes are unchanged;
  portable v2/schema-19 recovery preserves the entire recipe-history digest.

Retained failures distinguish implementation and fixture fixes: an internal API
helper import, explicit accessible select labels, private test-container cache
permissions, asynchronous numeric display settling, Firefox raw SVG scroll/hit-
target timing, disposable storage initialization, and an overlap-test assumption
about packing order. No forced click, enlarged timeout, geometry bypass or skipped
browser closes these checks. Firefox instrumentation showed zero events reaching
the SVG before the harness used normal hover visibility/stability/hit-target checks.

The real integration uses test-mode HTTP on a temporary internal Docker network
with no published host ports, not production TLS or a native physical tablet.
Preset/source fixtures are seeded: it does not qualify workstation import. MP-1
native/profile/version/activation checks, MP-3 editable 3MF/exact handoff, MP-4 final
matched integration/security/release artifacts and owner acceptance remain open.
The separate end-of-work UI-review container has not been started yet. No live
vault, workstation UI, friend task, owner documents or public repository was changed.

### MP-3 export/download checkpoint — October 28

The saved-version export endpoint and browser **Download unsliced 3MF** action now
regenerate full exact STL geometry in a bounded child process. Each instance has
its own mesh object; build transforms apply only the explicitly confirmed units,
Z rotation and translation. Source coordinates, triangle order and source files
are preserved. Deterministic stored-ZIP output contains only core package parts,
geometry and a recipe digest/application label. It embeds no slicer settings,
prepared metadata, G-code, thumbnails, credentials or server paths. The selected
printer must still be chosen and verified in the slicer.

Generation rechecks the current account/session, exact immutable recipe version,
active Project/recipe, original live source links, full source hashes and retained
target snapshot before and after processing. Viewers may export saved versions
but cannot plan or edit. Historical valid versions and detached Project sources
remain usable; unavailable/trashed/deleted sources and target tombstones fail
closed. Existing archived targets retain their explicit saved snapshots and UI
warnings. Unsaved edits, invalid layouts and archived recipes cannot be exported.

At most two anonymous output files are retained per API process, including slow
downloads. Each is capped at 256 MiB and four million output triangles **including
copies**. The shared two-worker boundary remains 512 MiB address space, 15 CPU
seconds and a shared 20-second operation deadline. Outputs close on failure,
late completion, cancellation/disconnect and completed download; no new schema,
durable generated-file cache or grant authority is introduced. These are processing
ceilings, not guarantees for every below-limit model and not library upload limits.

Export currently rejects open/nonmanifold/inconsistently wound, degenerate and
nonpositive-volume connected shells. Negative-volume enclosed cavity shells are
unsupported; the exporter does **not** reverse them, repair holes or weld nearby
vertices. Self-intersection, nesting and manufacturing safety are not certified.
These limits are explained in the UI/API rather than hidden by preview success.

The [export evidence](evidence/gate-13/make-plate-export-20261028.json) records the
143 focused checks, all 749 API tests (zero skips), 111 web tests/typecheck/build and six
real-API browser/download workflows across Chromium, Firefox and WebKit at
1024×768 and 390×844. Browser downloads match the generated SHA-256, preserve
historical-version bytes, reject dirty/invalid/archived exports and retain all
13 browser-created/seeded versions through portable recovery. The first browser
attempt exposed a fixture index mismatch and a real instance-switch field-state
race; both are fixed and the failure retained, without forced clicks or waits.

**Still open:** actual Bambu/Orca/Prusa consumer dimensions/placement/individual
editability, generated-artifact exact-file handoff, MP-1 native/profile/version and
matched activation, MP-4/final security/artifacts and owner acceptance. A valid
package or browser download is not a slicer pass. No Windows UI/slicer/profile
operation, public push or final owner-review container is implied.

### MP-3 Linux consumer serialization checkpoint — October 28

Actual Bambu Studio **2.8.2.61**, OrcaSlicer **2.4.2** and PrusaSlicer
**2.9.6+flathub.org** Linux x64 binaries now import and re-export a generated
four-object fixture. An independent reader checks nested component transforms,
object/triangle counts, independent mesh resources, face winding, source-origin
offsets, explicit mm/inch conversion and ±37°/±90° rotations. Maximum world-coordinate
differences are approximately **0.00000015 mm** for Bambu/Orca and **0.00001095 mm**
for Prusa, within a separately stated 0.0001-mm consumer-serialization tolerance.
The product's 0.000001-mm planner tolerance and exact-source producer are unchanged.
No G-code files were generated. All 40 Python harness tests pass, including five
new negative/comparison checks. [Evidence, binaries and retained failures](evidence/gate-13/make-plate-consumers-20261028.json).

These are real **CLI import/re-export** observations with rearrangement explicitly
disabled, not desktop UI/handler or printer-selection qualification. Bambu/Orca use
a private virtual display inside capless, no-network containers; Prusa uses the
signed official Flathub app/runtime files in the same isolated container boundary.
No workstation app/profile installation, host display, printer or credential was
accessed. Fixture setup failures and the decimal-rounding comparator bug are retained;
the corrected comparison reports unrounded numeric error instead of decimal-string
equality. Owner Bambu 2.8.0.6 and Windows/macOS behavior are not inferred from this.

Next connect the distinct generated-plate exact-file grant and explicit local
slicer selection, preserve legacy protocols and prove matched transfer/launch
behavior. Native preset/profile/version/activation and final release checks remain
open. No whole-gate acceptance or public publication is implied.

## Verification and release posture

The prior exact-image E4/R57/F26/H0 security event remains historical evidence for
its named images only, under unchanged C1–C7/deadline. Source/transport/bridge changes
require fresh relevant checks; new images/candidates do not inherit waivers.
The old platform/security checkers intentionally enforce unchanged inputs and may
no longer qualify a changed worktree. Do not weaken them or rewrite old pass records.

Keep API/schema unchanged during UP-1. Before later additive migrations, document
the complete portable/raw-recovery behavior and review the contract. No live-vault
experiments or desktop-handler changes without scoped device permission. Under the
October 28 direction, replace owner test chores with automated evidence and report
unobserved physical/native behavior explicitly; do not invent device passes.
Platform evidence or explicit owner support decisions remain necessary. Gate 12's desktop deferral
and G13-01's performance deferral are unchanged. The frozen Gate 5 candidate stays
at `f6ff55b`; this work does not authorize the agent to push or publish.

### MP-3 generated-plate handoff checkpoint — October 28

The API/web/bridge now share an additive `generated_plate` role for the three
built-in Bambu/Orca/Prusa adapters, restricted to unsliced `.3mf`. Catalog/config
schema remains 1; older bridges reject the unknown role. Legacy asset grants and
custom-adapter roles are unchanged. The separate purpose-derived signing key,
strict claims and `/plates/handoff/redeem` route confer only download authority,
never preset import, slicing or settings writes.

The 90-second grant binds the issuing user/session, exact immutable recipe version
and digest, exporter/derived identity, byte SHA-256/size/filename and selected
adapter. Every redemption rechecks current authority, source/target lifecycle and
full original bytes. There is no durable derived-file cache. The bridge validates
strict protocol fields, exact response metadata and streamed byte digest, refuses
redirects, creates downloads exclusively and removes only its own partial file on
failure. A previously downloaded file is never overwritten.

The editor requires explicit slicer choice, prepares a short-lived link and waits
for a separate user **Open in…** action. Dirty/version/adapter changes or expiry
remove that link. No native application starts merely by opening a recipe or
preparing the grant. The original API base is retained across the request. Users
must select and verify the printer, placement, units and settings in the slicer.

[Handoff evidence](evidence/gate-13/make-plate-handoff-20261028.json) records:

- All **802 API tests** and **130 web tests** in 25 files, typecheck/build.
- Six actual React/full-API workflows across Chromium/Firefox/WebKit at desktop
  and tablet widths, all three selected adapters per workflow, exact byte equality,
  dirty-link removal and unchanged source/two-version portable recovery.
- CA-verified Go/Python HTTPS redemption for all three adapters, with wrong
  checksum/adapter and revoked-session denial; no slicer launch.
- Full Go race/vet, six Linux/Windows/macOS × amd64/arm64 builds and native Windows
  execution of the three new generated-plate test entrypoints with no skips.
  `cmd ver` reports `10.0.26200.9711`; local/remote test-executable hashes match.
  The existing SSH token remains administrator-enabled, not non-admin evidence.

The source inventory and retained failures are explicit. No workstation UI, real
profiles, slicers, handlers, installations or policies were changed. After the
second power outage, `git fsck --full --no-dangling` passed without another repair.
Owner ROADMAP/Desktop Architecture edits and the friend's task remain untouched.

**Not closed:** native desktop handler/slicer/printer-selection behavior, native
preset/profile/version qualification and matched import activation, MP-4 final
candidate recovery/integration, current image-security disposition and release
artifacts. The owner was asked separately for scoped native UI/profile-read
permission; absent an explicit reply, the no-UI/no-profile boundary still applies.
No push, tag, release or final owner UI-review container follows from this checkpoint.

### October 30: resumed Windows read-only qualification over Tailscale

The owner approved scoped native browser/dialog and read-only installed
version/printer-preset checks, without slicer launch, installation, profile/settings
changes or security-policy changes. The newly supplied Tailscale endpoint works.
SSH is administrator-enabled in service session 0, separate from the active console
in session 4. Native desktop tests remain unrun; a temporary non-elevated desktop
test task needs the separately requested approval. No such task was created.

A separate, explicitly tagged installed-system diagnostic uses the existing
bounded reader on stable, standard locations only. It excludes all user accounts,
user presets, settings and custom/portable locations. Its receipt contains fixed
outcomes, counts and a projection digest, never raw paths/profiles/account names;
`gate_qualified` remains false. Production import dispatch is unchanged. The
[native packet](MAKE_PLATE_NATIVE_QUALIFICATION.md) records the expanded authority
and remaining desktop boundary; the original synthetic UI runner is unchanged.

The actual Bambu read first failed with `invalid_machine_identity`. An independent
full public-bundle reproduction exposed a missing `wrapping_detection_gcode`
script-template exclusion. The narrow fix skips that known script before reading
and preserves strict machine identities, unknown-include refusal and geometry
boundaries. Three new regressions fail before and pass after the fix. Full Go
race/vet (275 top-level entries, including seeded fuzz targets; zero skips), six
bridge cross-builds and nine native Windows regression tests pass. The installed
tablet rerun projects 56 system presets, 20 geometry-complete and 36 review-required.
Orca/Prusa standard sources are unavailable, not qualified. See the
[source-bound checkpoint](evidence/gate-13/make-plate-installed-windows-20261030.json).
MP-1 activation, desktop evidence and final release/security work remain open.

### October 30 — approved interactive desktop smoke continuation

The owner then explicitly approved a temporary non-elevated desktop test task.
A separate qualification-only diagnostic passed in active Windows session 4 with
an input-receiving desktop: the native opener delivered the synthetic consent page
to the default browser, a matching title window was observed, and native dialog
close/context-cancellation returned and cleaned up owned helpers. Task metadata
verified Interactive/Limited/zero triggers; both temporary tasks were removed and
a separate readback confirmed zero owned test processes. No slicer launch,
installation, profile/settings write or security-policy change occurred. Shared
browser processes/tabs were not controlled; the synthetic tab may remain open.

See [the evidence](evidence/gate-13/make-plate-desktop-windows-20261030.json):
67 targeted Linux race-test entries, diagnostic Linux/Windows vet, three native
Windows contract tests, the successful desktop receipt and a retained earlier
argument-quoting failure before UI. The original manual confirmation guard and
production dispatch remain unchanged. This is not full rendering/interaction,
folder selection/approval, native deadline or production-host lifecycle proof.
MP-1 stays open: finish native import/consumer qualification and installed adapter
conformance before matched activation; final integration/security and the owner
UI-review container remain outstanding. Nothing was pushed or published, and the
reserved contributor task remains untouched.

### October 30 — production owner integration and approved native consumers

The owner approved isolated slicer execution, including portable builds, with no
installation, printer connection, slicing or changes to existing profiles. Bambu
Studio 02.08.02.61, OrcaSlicer 2.4.2 and PrusaSlicer 2.9.6 completed real Windows
CLI import/re-export from fresh temporary data directories under a limited token
in the active desktop. The demand-only scheduled task was removed; independent
readback found no remaining test harness or slicer processes. A private Windows
job bounded descendants. All four independent meshes, 16 triangles, units,
rotations and placement survived within 0.0001 mm; no G-code was generated.

The production bridge now routes the separate `import-presets` action before
legacy config/logging, validates the strict URI, owns the five-minute consent host
and dispatches its bounded private workers. No download-trust entry grants preset
access. Linux/Windows import is implemented; macOS rejects it explicitly without
affecting existing file-opening support. Nothing is committed by the local page.

The new real-TLS integration drill exercises the production owner, unchanged
local HTML/CSRF/revision handling, actual reexecuted file workers and all three
readers through API claim, matching-code approval, local read/review/send and
separate saved-preset commit. It verifies no claim on GET, no preselected profiles,
origin/CSRF refusal, no early transmission or save, unchanged synthetic sources
and closed listeners. Only native browser launch is replaced with a private pipe;
this is not a native UI, handler-registration or automatic printer-selection claim.

These are implementation/qualification advances, **not release clearance**. Final
matched regression/recovery, image-security disposition and artifact assembly are
still required. Current checkpoints do not renew expired security acceptance.
The owner's roadmap/desktop notes and the contributor starter task remain untouched.

## References and known format constraints

- [Existing local adapter contract](adr/0012-versioned-local-application-adapters.md).
- [Accepted preset/recipe/import contract](adr/0020-printer-presets-and-plate-recipes.md).
- [Named-source fixture inventory and owner Bambu version](evidence/gate-13/MAKE_PLATE_FIXTURES.md).
- [Platform findings and Windows prerequisites](evidence/gate-13/PLATFORM_OPERATOR_RESULTS.md).
- [Orca profile documentation](https://github.com/OrcaSlicer/OrcaSlicer/wiki/how_to_create_profiles)
  describes inherited printer variants; qualification must pin actual fixture versions.
- [3MF core specification](https://github.com/3MFConsortium/spec_core/blob/master/3MF%20Core%20Specification.md)
  defines object/build transforms and permits consumers to rearrange build items;
  actual slicer placement preservation remains an explicit gate.
