# MakersVault Roadmap

This roadmap expresses sequencing, not promised dates. Reliability and migration
safety take priority over reaching a named architectural milestone quickly.

Execution is governed by [ARCHITECTURE_RUNBOOK.md](ARCHITECTURE_RUNBOOK.md). A
roadmap item is complete only after its gate evidence is accepted and the
architecture is re-baselined.

## Approved release addition — upload progress and Make Plate

**2026-09-12:** Owner approves the bounded
[upload/Make Plate amendment and gates](MAKE_PLATE_RUNBOOK.md), with CNC/CAM
integration deferred to a later release. Work starts with shared upload progress;
printer-preset import, STL-based plate planning and editable 3MF handoff follow.
The original working notes below are design input, not blanket authorization for
background synchronization, full-format conversion or machine control. Existing
descriptive CNC records/adapters remain unchanged. No release or gate closeout is
implied; current scope and evidence are governed by the amendment.

## Active gate — end-state audit

**2026-09-10:** Gates 13A–13B are owner-accepted. The accepted
[13B lifecycle results](evidence/gate-13/SUBGATE_13B_RESULTS.md) were captured
at verification implementation `2c68d70`: the complete gate and production-HTTPS
upgrade/restore/rollback/portable-startup checks pass. This is local development
evidence, not final end-state acceptance or a newly qualified release.

[13C](evidence/gate-13/SUBGATE_13C_RESULTS.md) is in progress. Approved dependency/
runtime maintenance, the [archive guard](evidence/gate-13/ARCHIVE_GUARD_RESULTS.md)
and [browser corrections](evidence/gate-13/BROWSER_FIX_RESULTS.md) are verified.
The owner-approved [folder-picker slice](evidence/gate-13/FOLDER_PICKER_RESULTS.md)
is implemented at `76b526d`: one searchable, explicit-confirmation dialog replaces
per-card destination lists. Full-gate executed inputs match that revision under the
recorded source note (351 API / 56 web tests and HTTPS lifecycle). Three baseline
Chromium organization runs and three-engine functional checks pass. Historical
failures, the 1,040-folder stress failures and a separate detail-preview long task
remain open. The [residual diagnosis](evidence/gate-13/RESIDUAL_DIAGNOSIS.md) now
confirms hidden sidebar-menu DOM and driver-query costs. The subsequently approved
[sidebar-menu slice](evidence/gate-13/SIDEBAR_MENU_RESULTS.md) implements on-demand
contents and the scoped accessible locator at `82cb2cc`; full verification passes
351 API / 58 web tests and current HTTPS lifecycle. Exact detail native wait and
folder-API latency remain separate investigative tracks, not claimed fixed by menus.
Current repetitions retain a 1,368.5 ms startup failure and 113.3/108.3 ms stress
folders API p95 failures, despite fast search and zero observed interaction tasks.
The owner's subsequent [bounded performance pass](evidence/gate-13/BOUNDED_PERFORMANCE_RESULTS.md)
adds a read-only folder-list projection at `c42614e`, with 354 API tests passing.
The stress API target still fails. Further performance tuning is deferred at the
owner's request; historical/current failures remain recorded, not converted to passes.
The [security closeout review](evidence/gate-13/SECURITY_CLOSEOUT.md) led to the
owner-approved [S01/S02 hardening](evidence/gate-13/SECURITY_HARDENING_RESULTS.md)
at `ac4a051`: targeted test dependencies updated; outbound hostname identity uses
strict IDNA2008. Full verification passes 422 API tests and the same-source 58-test
web preflight, plus current HTTPS lifecycle. Fresh language audits are clean; exact
images retain 181 API / 3 web matches. Remaining native risks, including trusted
raw recovery, are not waived; security acceptance remains open. Production HTTPS
is required even on LAN/VPN. The subsequent
[S04 decision record](evidence/gate-13/SECURITY_RESIDUAL_DECISIONS.md) covers all
80 native CVEs, with zero acceptances. Its subsequently approved
[runtime containment](evidence/gate-13/SECURITY_CONTAINMENT_RESULTS.md) is implemented
at `ea17494`: explicit Compose policy and emptied API capability sets after setup.
Full verification passes 422 API / 58 reexecuted web / 25 Python harness / 28 Node
tests, current HTTPS lifecycle, actual API/Nginx privilege checks and preview persistence.
Ownership/recovery remain supported; no upload/resource limit was added. Final
audits match the successful lifecycle images and retain identical reduced records
for all 181 API / 3 web matches. The incomplete first scan is preserved, final raw
evidence is durable/private, and security closeout remains open. The
[September 12 owner decision](evidence/gate-13/SECURITY_OWNER_ACCEPTANCE.md) approves
E11/R59 under C1–C7, including the two critical Perl exceptions. Newly identified
stable fixes reopen seven R entries; 52 local exceptions remain active, E11
preconditions are reconfirmed, and H10 remain unaccepted (17 open residual CVEs).
Deadline: October 12 00:00 America/New_York or earlier candidate freeze/13D/C6
trigger. That is the old-image checkpoint. The subsequent owner-approved
[six-package API update](evidence/gate-13/SECURITY_NATIVE_UPDATE_RESULTS.md) is
implemented at `6306ccf` and fully verified: 424 API / 58 web tests, HTTPS recovery/
rollback and exact-image containment pass. Fresh scans retain 189 API / 3 web
matches; 20 vendor-fixed-version claims disagree with scanner unknown ranges and
seven newly seen CVEs are separately triaged. No old waiver transfers to these
images. The subsequent [vendor/byte reconciliation](evidence/gate-13/SECURITY_RECONCILIATION_RESULTS.md)
verifies 26 fixes already installed: all 20 targeted and six newly seen PCRE2 CVEs.
Authenticated package archives match 931 runtime regular files; no further update
is needed for this group. Raw scans remain unchanged, not clean. The native87
register now holds fixed26, proposed E2, pending new-image R52 and unresolved H7,
with no new acceptance. The [image-specific E2/R52 decision package](evidence/gate-13/SECURITY_CURRENT_IMAGE_DECISION.md)
is now prepared, with fresh unchanged known Debian records and matched component
probes. It requires explicit acknowledgment of unverified current Alpine fix
status for BusyBox. The owner has [approved E2/R52 with that caveat](evidence/gate-13/SECURITY_CURRENT_OWNER_ACCEPTANCE.md).
The subsequent [H source review](evidence/gate-13/SECURITY_HOLD_REVIEW.md) supports
two additional exact-image exclusions, now [separately approved](evidence/gate-13/SECURITY_HOLD_OWNER_ACCEPTANCE.md)
under unchanged conditions/deadline. That checkpoint was E4/R52/F26/H5, with five
unaccepted holds and no package change or security closeout.
The [five-hold follow-up](evidence/gate-13/SECURITY_REMAINING_DECISION.md) proposes
temporary local risk exceptions under unchanged C1–C7/deadline. Exact components
remain present and configured signed APT candidates equal installed; none is
claimed fixed or excluded. The owner has now [approved those five temporary risks](evidence/gate-13/SECURITY_REMAINING_OWNER_ACCEPTANCE.md)
under unchanged C1–C7/deadline: current native87 is E4/R57/F26/H0. Local native
dispositions are complete, not security or release acceptance; all raw findings
and risk caveats remain. Next is the remaining local platform/operator qualification.
Browser/platform and release-readiness
evidence remain unfinished, followed by 13D owner acceptance of the end state and next
roadmap. The [traceability/carry-forward register](evidence/gate-13/TRACEABILITY.md)
records every unmet commitment with its reason, owner and dependency. It includes
Gate 12's explicit desktop deferral, later identity/provider/adapter/UX work,
real-platform qualification, architecture debt and the independent monitoring
experiment. These are not automatic feature authorizations. Publication and any
replacement for the frozen Gate 5 candidate require separate owner decisions.

## v5.1 — confidence release

Theme: make the current product fast, safe, and deliberate.

- Preview performance and failure guardrails.
- Visible bulk workflows.
- Breadcrumbs and folder-location clarity.
- Mounted-library scan reporting and manual rescan.
- Hardened authentication configuration.
- Backup, restore, migration, and release documentation.
- Content hashing and provenance metadata when stable.
- Polish for model bundles, prepared-print summaries, LightBurn, and the local
  bridge.

The binding details are in [V5.1_SCOPE.md](V5.1_SCOPE.md).

## After v5.1 — identity and history foundation

**Status update (2026-09-05):** The identity/history, Project, adapter, Machine,
portability, and shared-vault authentication sequence is implemented in later local
history through accepted Gates 6–11 and the accepted Gate 11E passkey slices. The
frozen Gate 5 candidate remains at `f6ff55b`. The sections below preserve the
direction that produced those features; their current status is tracked in the
runbook. Sustainability, API-key/OIDC decisions, hosted/provider work, and the
disabled print-monitoring experiment remain separately gated. The owner deferred
Gate 12 sustainable optional services to the desktop version on 2026-09-05. Its
free-core and non-lock-in commitments remain binding; Gate 13 is now active for
the current track.

### Content identity

Extend SHA-256 content identity into:

- Duplicate suggestions across import sources.
- Integrity verification.
- Changed-source detection for mounted libraries.
- Backup manifests.
- Revision detection.

MakersVault should suggest and explain; it should not silently merge or delete.

### Artifact revisions

Allow one logical artifact to retain prior primary-file states:

```text
Housing
+-- Current revision
`-- Revision history
    +-- Rev 1
    +-- Rev 2
    `-- Rev 3
```

Revision behavior must define:

- Which file is current.
- Whether metadata belongs to the artifact or revision.
- How supporting documents are shared or versioned.
- How previews are retained.
- How storage paths change.
- How old revisions are exported and restored.

### Trash and recovery

Introduce recoverable deletion before making broad destructive bulk operations
more powerful. Trash should have clear retention, storage, restore, and permanent
deletion behavior.

## Next architectural milestone — projects

A project represents the thing being built. An artifact represents a component or
deliverable within it, and an artifact revision represents history.

```text
Project
`-- Artifact
    `-- Artifact revision
```

Examples:

```text
ATAK Relay
+-- Enclosure
+-- Lid
+-- Front panel
+-- Carrier PCB
+-- Wiring diagram
`-- Assembly instructions
```

The project system should be introduced through migration from existing assets,
not by adding a temporary `AssetGroup` entity.

### Relationships

Begin with a small, meaningful vocabulary:

- `derived_from`
- `source_of`
- `documentation_for`
- `assembly_of`
- `attachment`

Avoid exposing relationship types that do not produce a useful interface or
workflow. Prepared-print state remains internal rather than becoming a browsable
`sliced_from` file graph.

### Project provenance

Projects may include:

- Source repositories and model-site links.
- Creator and license information.
- Component references.
- Fabrication notes.
- Status and part numbers.

Custom fields should follow only after common metadata behavior is stable.

## Application adapters

The existing slicer and engraving bridge can evolve into a general local
application-adapter model:

```text
Open with
+-- OrcaSlicer
+-- LightBurn
+-- FreeCAD
`-- KiCad
```

An adapter should define:

- Supported file roles and extensions.
- A safe local launch mechanism.
- Optional command arguments.
- Platform support.
- Installation and diagnostics.

Adapters open supplied files in user-selected applications. They do not grant
MakersVault permission to fabricate, transmit machine programs, or automate
unrelated desktop actions.

A community SDK should wait until the internal adapter contract has proven stable
across several built-in integrations.

## Generic machine records

Machine records may eventually provide context for prepared files and workshop
inventory:

```text
Machine
+-- FDM printer
+-- Resin printer
+-- Laser
+-- CNC
+-- PCB machine
`-- Other
```

Initial machine records should be descriptive. Live telemetry, scheduling,
maintenance systems, and remote control are separate capabilities with greater
security and support requirements.

MakersVault should not make printer control its primary product identity.

### Experimental print-failure alerts

The first post-v5.1 release may carry an independent, disabled-by-default
experiment for local print-failure detection and Discord alerts. The experiment
samples an authorized camera through an optional external inference provider and
reports advisory incidents. It does not slice, start, pause, cancel, schedule, or
route prints.

This experiment is not a Gate 6 completion requirement and cannot weaken revision,
Trash, migration, or recovery evidence. Generic HTTP/RTSP cameras, OctoPrint, and
Moonraker are the preferred initial inputs. Native Bambu camera access remains
experimental until it is proven against real hardware and firmware. Promotion
requires measured false-positive, missed-failure, latency, resource, privacy, and
service-isolation evidence.

The complete boundary and discovery gate are in
[EXPERIMENTAL_PRINT_MONITORING.md](EXPERIMENTAL_PRINT_MONITORING.md).

## Backup and portable export

Gate 10 implemented the documented [portable format v1](MVAULT_FORMAT_V1.md),
separate from raw SQLite/storage disaster-recovery archives:

```text
library.mvault (tar.gz)
`-- mvault/
    +-- header.json
    +-- content/
    +-- derived/
    +-- catalogs/
    +-- manifest.json
    `-- checksums.sha256
```

Requirements:

- Documented, versioned format.
- Integrity verification.
- Export without a paid service.
- Restore to a clean compatible instance.
- Clear handling of externally mounted no-copy files.
- Migration utilities as schemas evolve.

Storage abstraction and S3-compatible support should be driven by this portability
model rather than added solely for a hosted offering.

## Authentication roadmap

Security should advance in deliberate stages:

```text
Safe single-admin setup
        -> multiple users
        -> roles and sessions
        -> MFA and API keys
        -> OIDC / SSO
```

Each stage needs migrations, auditability, recovery, and threat-focused tests.
Multi-user authentication should not be slipped into an unrelated release as a
small settings feature.

**Current status (2026-09-05):** Gates 11A–11D and 11E-1a–1d are accepted and
closed. The shared vault now has persistent Argon2id accounts, protected revocable
sessions, three fixed deny-by-default roles, mandatory audit, stopped-instance
recovery, and optional password-plus-passkey MFA. API keys and OIDC/SSO remain
separate future decisions; no push, release, deployment, hosted tenancy, or
publication is implied.

## Explicitly deprioritized

- Print-farm routing and scheduling.
- Broad printer telemetry and automatic printer control beyond the bounded,
  alert-only experiment.
- Advanced filament accounting.
- Large compatibility matrices.
- Enterprise workflow orchestration.
- Broad offline/PWA support.

These may be reconsidered if user demand and the product identity change, but they
are not the current path to differentiation.

## two things I would like in this next release: 
- when uploading large folders a status bar needs to be shown so the user can track the progress of the upload. 0-100%
- # MakersVault — Make Plate + Local Relay

## Goal

Add a **Make Plate** workflow that lets users select multiple 3D-print files from a MakersVault project, automatically arrange them on the correct printer build plate, preview the result, and export/open the plate in a slicer.

The user should not normally need to manually enter printer dimensions.

---

## Printer Profiles

MakersVault should maintain a normalized `PrinterProfile` containing:

* Manufacturer / model
* Printer technology
* Printable bed dimensions
* Bed shape / printable polygon
* Excluded areas
* Maximum Z height
* Nozzle size
* Preferred slicer
* Source slicer/profile ID
* User overrides

Example:

```text
Bambu Lab P1S
Bed: 256 × 256 × 256 mm
Nozzle: 0.4 mm
Preferred slicer: OrcaSlicer
```

MakersVault stores its own normalized profile rather than depending directly on OrcaSlicer, Bambu Studio, or PrusaSlicer profile formats.

---

## MakersVault Relay

Because the legacy MakersVault deployment runs in Docker, use a small **Go-based MakersVault Relay** running directly on the host computer.

```text
MakersVault Docker
       │
       │ API / WebSocket
       ▼
MakersVault Relay
       │
       ├─ OrcaSlicer
       ├─ Bambu Studio
       ├─ PrusaSlicer
       └─ Future local machines/software
```

### Initial Relay Responsibilities

* Detect installed slicers
* Locate existing printer profiles
* Read and normalize printer configuration
* Report available printers to MakersVault
* Synchronize profile changes
* Receive generated `.3mf` files
* Launch the selected slicer with the generated plate

This avoids requiring host filesystem paths to be manually mounted into the Docker container.

---

## Printer Discovery Workflow

On initial setup:

```text
MakersVault Relay detected

Found printers:

☑ Bambu Lab P1S — 0.4 mm — OrcaSlicer
☑ Bambu Lab P1S — 0.6 mm — OrcaSlicer
☑ Ender 3 — 0.4 mm — PrusaSlicer

[Import Selected]
```

Imported profiles are stored in MakersVault so plate generation still works if the relay is offline.

Additional profile sources can later include:

* MakersVault built-in printer catalog
* Existing `.3mf` projects
* Manual/custom profiles
* Klipper/Moonraker
* OctoPrint
* Direct printer APIs

---

# Make Plate Workflow

From a MakersVault project:

```text
☑ CameraHousing.stl
☑ GPSMount.stl
☑ ElectronicsTray.stl
☐ AntennaBracket.stl

[Make Plate]
```

MakersVault:

1. Loads the selected printer profile.
2. Loads the selected meshes.
3. Calculates their footprints.
4. Automatically arranges them within the printable bed.
5. Renders an interactive build-plate preview.
6. Allows manual movement/rotation if desired.
7. Exports the complete arrangement as `.3mf`.

Example UI:

```text
Bambu P1S — 256 × 256

┌─────────────────────────────┐
│                             │
│ Camera         GPS Mount    │
│ Housing                     │
│                             │
│     Electronics Tray        │
│                             │
└─────────────────────────────┘

3 Parts
Plate Utilization: 46%

[Auto Arrange]
[Export 3MF]
[Open in OrcaSlicer]
```

---

## Auto-Arrangement

### MVP

Start with simple 2D packing:

* Mesh bounding boxes
* 90° rotation
* Configurable part spacing
* Collision detection
* Bed-boundary detection
* Printer excluded-area detection

### Later

Add:

* Actual mesh footprint / convex hull
* Arbitrary rotation
* Irregular polygon nesting
* Brim/support clearance
* Multi-plate splitting
* Print-head clearance
* Material grouping
* Estimated print efficiency

---

## Export

Use **3MF** rather than merging objects into an STL.

The exported file should retain:

* Individual objects
* Object positions
* Object rotations
* Scale
* Plate association
* Printer profile reference where practical

The user should still be able to modify individual objects after opening the file in their slicer.

---

# Relay Development Gates

## Gate 1 — Orca Profile Discovery

Implement the Go relay with:

* Relay registration
* OS detection
* OrcaSlicer detection
* Printer-profile discovery
* Profile normalization
* MakersVault profile import

## Gate 2 — Multi-Slicer Support

Add:

* Bambu Studio
* PrusaSlicer
* Profile synchronization
* Preferred slicer selection

## Gate 3 — Slicer Handoff

Add:

* MakersVault-generated `.3mf`
* Transfer to local relay
* `Open in OrcaSlicer`
* Equivalent launch support for other slicers

## Gate 4 — Machine Discovery

Expand the relay to detect:

* Klipper / Moonraker
* OctoPrint
* Bambu printers
* Other supported network printers
* Machine online/offline state

## Gate 5 — Manufacturing Integration

Future only:

* Send jobs directly to machines
* Job queues
* Print status
* Job history
* Material tracking

Direct machine control should remain separate from the initial Make Plate feature.

---

# Future: MakersVault Hardware Bridge

The Go relay should eventually become MakersVault's general local-machine bridge rather than remaining printer-specific.

```text
MakersVault Relay
│
├─ 3D Printers
│   ├─ OrcaSlicer
│   ├─ Bambu Studio
│   ├─ Klipper
│   └─ OctoPrint
│
├─ Laser
│   └─ LightBurn
│
├─ CNC
│
├─ PCB Tools
│
├─ USB / Serial Devices
│
└─ Local File / Application Integration
```

This enables a future common workflow:

```text
Project Files
     ↓
Create
 ├─ 3D Print Plate
 ├─ Laser Workbed
 ├─ CNC Job
 └─ PCB Job
     ↓
Select Machine
     ↓
Auto-arrange / prepare workspace
     ↓
Export or open native manufacturing software
```

## Product Principle

MakersVault should initially **prepare manufacturing jobs, not replace slicers**.

The intended workflow is:

```text
Select project parts
       ↓
Choose saved printer
       ↓
MakersVault creates and arranges plate
       ↓
Preview / adjust
       ↓
Export or Open in Slicer
       ↓
Native slicer handles slicing and machine-specific processing
```

This keeps the first implementation manageable while establishing the architecture needed for deeper printer, laser, CNC, and workshop integration later.

- Working with CNC softwares the same way it does with slicers

- support for OBJ type files (and other like it ugada etc. )