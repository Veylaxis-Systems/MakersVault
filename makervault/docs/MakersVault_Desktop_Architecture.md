# MakersVault Desktop — Architecture & Gated Build Plan

**Status:** Implementation plan. Supersedes `MakersVault_Desktop_Architecture.md`.
**Repo:** `GhostLabs-ent/MakersVault` (MIT)
**Current shipping product:** MakersVault 5.1.2 (self-hosted, Docker, web UI)
**Platforms for Desktop:** Windows 10/11 x86_64, Linux x86_64

---

## How to read this document

This document has two audiences.

**For the coding agent (Codex / Claude Code):** Part III is the build plan. It is
divided into gated phases `D0` through `D7`. Each phase has explicit agent tasks and
machine-checkable exit criteria. **Do not begin a phase until the previous phase's
Owner Gate is marked PASSED in this file.** Parts II, IV, and V are reference material
you must read before writing code in the affected area.

**For Vincent (owner):** Each phase ends with an **Owner Gate** — physical tests on
real machines that software cannot verify. Agents cannot mark these passed. Record the
result inline in this file and commit it. Phases fail open: if a gate fails, the fix
belongs to that phase, not the next one.

A phase is complete when: agent exit criteria pass in CI **and** the Owner Gate is
signed off.

---

# PART I — PRODUCT DECISIONS

These are settled. Do not re-litigate them mid-build. If evidence contradicts one,
change it here first, then change the code.

## D1. There is one v1, and this is it

The prior document defined "v1" twice — once as library + printers + monitoring, once
as a full CNC/laser vision system with a coordinate transform engine. Those are years
apart. The definitive scope is the phase plan in Part III. Nothing in Part III is
optional to reach 1.0; nothing outside it is in 1.0.

## D2. The software is free and stays MIT. Hardware is the revenue.

MakersVault is MIT licensed. Under MIT, anyone may fork it, wrap it, and sell it —
which means a paid-software boundary was never actually available. Accept this and
delete the cost it was imposing:

- No Community / Desktop / Cloud tier split.
- No license activation, no entitlement checks, no trial logic.
- No dual repo structure built to defend a paid boundary.
- No `VaultClient` abstraction introduced solely to keep two products in sync.

Revenue comes from first-party hardware (Part V). This decision removes roughly a third
of the original document.

## D3. Desktop exists to delete two installs, not to package an EXE

Today, "Open in Slicer" requires a standalone Go bridge executable installed on every
machine that has a slicer, and the docs must explain the split-host case. Desktop
removes:

1. Docker as a prerequisite.
2. The Go slicer bridge entirely.
3. The two-host topology explanation.

That is the pitch. "One download, it finds your printer, it opens your files, it slices
and sends." Packaging convenience alone would not justify the work; removing the bridge
does.

## D4. Print Memory is the product. Failure detection is not.

Camera-based print failure detection is a solved, crowded category — Obico has a free
tier and a fully unlimited self-hosted option, trained on a scale of footage this
project will never match. Do not compete there.

What nobody does well is the chain:

```
Artifact → Revision → JobRun → resolved settings → outcome → reusable recipe
```

Knowing *what worked last time you made this exact part on this exact machine* is the
moat. Every phase in Part III is ordered to serve that chain first.

Failure detection ships as **telemetry heuristics only** (Part III, D4). No ML model is
in scope for 1.0. If one is ever built, it is a post-1.0 track with its own dataset
plan.

## D5. Naming

| Old | New | Why |
|---|---|---|
| Print Watch | **Job Watch** | "PrintWatch" is an existing competing product |
| MakersVision / Vision Module / Print Watch (overlapping) | **MakersVault Vision** | one name for the camera + coordinate subsystem |
| PrintRun | **JobRun** | lasers and CNC are first-class, not printer subtypes |
| printer_id | **machine_id** | same reason |

Apply these consistently from the first commit. Renaming later is expensive.

## D6. Laser leads. CNC follows.

The vision workflow ships for the laser first:

- Precision requirement is ±0.5 mm, which vision comfortably achieves.
- LightBurn's camera alignment is the worst-regarded part of an otherwise loved tool.
- **You already render `.lbrn2`.** The shape tree is already parsed and drawn. The gap
  between that and visual placement on real material is a homography and a transform
  write-back, not a new subsystem.
- No competitor is courting laser owners with a library tool.

CNC follows because its precision demands are an order of magnitude tighter and its
users already own edge finders they trust.

## D7. Vision splits across two cameras, and Z stays on the probe

| Sensor | Job | Realistic accuracy |
|---|---|---|
| Overhead camera | Where is the material; place the design on it | ±0.5 mm |
| Gantry camera | Set a precise datum when the part demands it | ±0.05 mm |
| Touch probe | Z / material surface | probe-limited |

State these numbers in the UI. Do not imply vision replaces probing for datum work on
CNC. Under-promising here protects the project's credibility permanently.

## D8. Files are indexed in place by default on Desktop

The server product copies uploads into `makersvault_storage`. That is correct for a
server. It is wrong for Desktop: a maker with 300 GB already sorted across drives will
not accept a second copy. Desktop defaults to **index in place**, with copy-in as an
explicit option. This also makes "point Desktop at my existing NAS library" work with
zero data movement, which is the migration path for current server users.

## D9. Motion is a different safety class than anything else in this codebase

A false failure alert wastes filament. A bad jog command breaks a machine or a hand.
The rules in Part IV §4 are non-negotiable and apply to every code path that can emit
motion.

---

# PART II — ARCHITECTURE

## 2.1 Shape

```
MakersVault Desktop (Tauri 2 / Rust host)
│
├── React UI  ── shared with the web app where practical
│
├── makersvault-core  (single Python sidecar binary, two run modes)
│   ├── mode: api      FastAPI + SQLModel + SQLite  (127.0.0.1 only)
│   └── mode: worker   camera sampling, telemetry watch, vision math
│
├── External processes (never bundled — see 2.4)
│   ├── slicer CLI      Orca / PrusaSlicer, detected or user-fetched
│   └── LightBurn       launched, not embedded
│
└── Machine adapters (in-process, capability-gated)
    ├── MoonrakerAdapter
    ├── OctoPrintAdapter
    ├── GrblAdapter        (serial / telnet — motion capable)
    └── BambuAdapter       (LAN + Developer Mode only)
```

## 2.2 Why Tauri, and what Rust owns

Rust owns only what the WebView cannot do safely: process lifecycle, sidecar
supervision, native file dialogs, OS keyring, serial port enumeration and ownership,
notifications, tray, and the updater. Everything else stays in Python or React so it
remains shared with the web product.

Do **not** put business logic in Rust. If a rule would also be true on the server, it
belongs in `makersvault-core`.

## 2.3 One sidecar binary, two modes

Ship a single PyInstaller **onedir** bundle invoked as `makersvault-core api` or
`makersvault-core worker`. Rationale:

- Two separate bundles double install size and double the antivirus surface.
- `onefile` extracts to temp on every launch: slow cold start and a reliable Windows
  Defender heuristic trigger.
- Separate *processes* at runtime still gives crash isolation; a shared *binary* gives
  a smaller download.

Budget for code signing before the first public installer. An unsigned NSIS installer
wrapping a PyInstaller payload is the worst possible first impression. Azure Trusted
Signing is the affordable path.

## 2.4 Never bundle the slicer

Orca, Bambu Studio, PrusaSlicer, and Slic3r are all AGPL-3.0. Orca's own README states
that using any part of the software in any way, including behind a web server, requires
releasing under the same license. Invoking an unmodified binary as a subprocess is
normally treated as aggregation rather than a derivative work, but "defensible" is a
worse place to be than "not a question."

**Required behavior, in order:**

1. Detect an installed Orca / PrusaSlicer / Bambu Studio at startup.
2. If none found, offer a one-click download from the vendor's own release URL into
   the app data directory. MakersVault does not host or redistribute the binary.
3. Never link against, statically include, or vendor slicer source.

## 2.5 Data directories

| | Path |
|---|---|
| Windows | `%LOCALAPPDATA%/MakersVault/{data,db,cache,logs,slicers}` |
| Linux | `~/.local/share/makersvault/`, `~/.config/makersvault/`, `~/.cache/makersvault/` |

The Rust host resolves these and passes them to the sidecar as arguments. Never
hardcode paths in React or Python.

## 2.6 Local API binding

- Bind `127.0.0.1` only. Never `0.0.0.0`.
- Ephemeral port chosen by the host, passed to the sidecar.
- Rust generates a random per-session token; every request from the UI carries it.
- The sidecar rejects requests from non-loopback interfaces at the socket level, not
  just by checking a header.

---

# PART III — GATED BUILD PLAN

## Gate protocol

Each phase carries a status block. The agent updates `Agent exit criteria`. Only the
owner updates `Owner Gate`.

```
Status: NOT STARTED | IN PROGRESS | AGENT COMPLETE | GATE PASSED | GATE FAILED
```

**Agent rules:**
- Do not start phase N+1 while phase N reads anything other than `GATE PASSED`.
- Do not mark an Owner Gate passed under any circumstance.
- If an exit criterion cannot be met, stop and report rather than weakening the
  criterion.
- Every phase lands behind a feature flag until its gate passes.

---

## D0 — Truth in the repo

**Goal:** The repository accurately describes what the software already does. This is
first because it is cheap, it is blocking for user growth, and everything downstream
inherits the naming decisions.

**Status:** NOT STARTED

### Agent tasks

1. **Fix broken self-references.** The Slicer Bridge download link and the license
   badge both resolve against `VincentCinque/MakersVault`. The repo is
   `GhostLabs-ent/MakersVault`. Audit every URL in `README.md` and fix.
2. **Rewrite the README above the fold.** Current first line ("A home for all your
   Maker related files") does not differentiate. Lead with what nothing else does:
   - Renders **STEP/STP** natively, not just meshes — real CAD source, not exports.
   - Renders **LightBurn `.lbrn2`** projects. No other library tool does this.
   - Then: STL, 3MF, OBJ, SVG, images.
   Move the supported-format list above the Docker Compose block.
3. **Document `.lbrn`/`.lbrn2` as a first-class supported and rendered type** in the
   Supported File Types section. Today it appears only inside the default value of
   `IMPORT_MOUNT_EXTS`, so a reader concludes it is unsupported.
4. **Add a laser section to the README.** The repo already carries the
   `laser-engraving` topic and an "Open in LightBurn" roadmap item, but nothing tells a
   laser owner this tool is for them.
5. **Apply the D5 renames** (Part I) across code, schema, and docs in one commit:
   `PrintRun`→`JobRun`, `printer_id`→`machine_id`, `Print Watch`→`Job Watch`. Write the
   Alembic migration; do not leave both names alive.
6. **Cut a tagged GitHub Release** for 5.1.2 with a changelog, and add
   `CHANGELOG.md`. There are currently no published releases, which reads as
   unmaintained to anyone evaluating whether to build a workflow on this.
7. **Narrow the MakerWorld import cookie.** Stop asking for the entire `Cookie` header.
   Request only the specific names required (e.g. `mw_session`, `mw_token`), validate
   the input shape, and document in the README exactly where the value is stored, where
   it travels, and that it is never persisted server-side.
8. **Add `docs/DATA_PORTABILITY.md`.** State plainly: files remain files on disk, the
   SQLite schema is documented, and `mv export` produces a portable archive. This is
   the single most reassuring document a self-hosted project can publish.

### Agent exit criteria

- [ ] `markdown-link-check` passes on all repo markdown with zero dead links.
- [ ] `grep -rn "VincentCinque" .` returns nothing.
- [ ] `grep -rni "printrun\|printer_id\|print watch" src/ makervault/` returns nothing.
- [ ] Alembic migration applies cleanly to a copy of a real 5.1.x database and rolls
      back cleanly.
- [ ] `CHANGELOG.md` exists; a GitHub Release tag exists for the current version.
- [ ] README format list appears before the first fenced code block.

### Owner Gate D0

- [ ] Restore a **backup copy** of your live database, run the migration against it,
      and open the app. All folders, tags, and notes intact. *(Do not run this on your
      production DB first.)*
- [ ] Open the README on a phone. Within ten seconds of reading, can you tell it
      renders STEP and lbrn2? If not, it is still not fixed.
- [ ] Ask two people from Discussions/Issues who came from Manyfold to read the new
      README and say what the tool does. If neither mentions CAD or laser files,
      rewrite again.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

## D1 — Headless slice pipeline (in the existing Docker stack, no Tauri)

**Goal:** From a file in the library, build a plate, slice it headlessly, and get
G-code — without the user ever opening a slicer GUI.

Built in the **current stack** deliberately. Slicing and the desktop shell are
separable concerns; proving the pipeline in the environment you already run means you
are not debugging PyInstaller and slicer profile resolution at the same time. Existing
Docker users get the feature immediately.

**Status:** NOT STARTED

### Reference — Orca CLI

The CLI is capable but officially undocumented. Core invocation:

```bash
orca-slicer \
  --slice 1 \
  --load-settings "machine.json;process.json" \
  --load-filaments "filament.json" \
  --export-3mf /out/job.gcode.3mf \
  --pipe /tmp/progress.pipe \
  plate.3mf
```

Facts that shape the design:

- `--slice N` selects a 1-based plate; `--slice 0` slices every plate, one G-code per
  plate. A negative index or one past the plate count is rejected.
- A plain STL or a vanilla (non-Bambu) 3MF has no plate metadata, so a nonzero plate
  index **silently resets to 0** and the whole model is treated as one plate. Guard
  against this explicitly rather than trusting the index you passed.
- `--export-3mf` writes a Bambu-extended 3MF ZIP containing `Metadata/plate_N.gcode`,
  an MD5 at `Metadata/plate_N.gcode.md5`, filament usage and slice statistics in
  `Metadata/slice_info.config`, plate thumbnails, and the **full resolved print
  settings**. Writes are atomic (temp file + rename), and failure exits with a distinct
  code rather than truncating.
- `--min-save` drops the mesh from the archive, keeping G-code, settings, and
  thumbnails. Smaller, but the result cannot be reopened as an editable project.
- `--load-assemble-list` handles multi-object plates without a project file.
- `--pipe` streams live progress — use it to drive the UI progress bar.

**The resolved settings block is the point.** It hands you the complete recipe with no
G-code comment scraping and no guessing which profile was active. Slicing and recording
the recipe become the same operation. This is why D1 precedes everything else.

### Agent tasks

1. `SlicerAdapter` interface with `OrcaAdapter` first. Methods: `detect()`,
   `version()`, `listProfiles()`, `slice(plate, profiles) -> SliceResult`.
2. **Slicer discovery service.** Search PATH, Program Files, `/opt`, AppImage
   locations, Flatpak, and a user-configured path. Cache the result. Never bundle
   (Part II §2.4).
3. **Plate builder.** React/Three.js view to arrange selected library objects. Output
   is a valid Orca-extended 3MF containing object transforms and plate assignment. You
   are writing a project file, not implementing toolpath generation.
4. **Slice job runner.** Subprocess with timeout, `--pipe` progress parsing, atomic
   output handling, distinct handling for the "no plate metadata, index reset" case.
5. **3MF result parser.** Extract `plate_N.gcode`, `slice_info.config`, thumbnails, and
   the resolved settings block into a structured `SliceResult`.
6. **Profile management.** Import the user's existing Orca machine/process/filament
   JSON profiles. Do not invent your own profile format.
7. **Upload adapters:** Moonraker and OctoPrint file upload + start. Capability-gated.

### Agent exit criteria

- [ ] Given the same STL and the same profile JSONs, G-code produced by the pipeline is
      byte-identical to G-code produced by the Orca GUI, except for timestamp comment
      lines. Assert this in an integration test with a checked-in fixture.
- [ ] Slicing a plain STL with `--slice 2` is detected and reported as a plate-index
      reset, not silently accepted.
- [ ] `SliceResult.settings` is populated from `slice_info.config`, not parsed from
      G-code comments.
- [ ] Slicer-not-found produces an actionable UI message with a download offer, never a
      stack trace.
- [ ] A killed slicer subprocess leaves no partial file in the output directory.
- [ ] No AGPL-licensed source or binary exists anywhere in the repo or build artifacts.
      Add a CI check for this.

### Owner Gate D1

- [ ] **Byte-comparison, by hand.** Slice a real part in the Orca GUI. Slice the same
      part through MakersVault with the same profile. Diff the two G-code files
      yourself. Anything beyond timestamps is a bug.
- [ ] **Actually print it.** Send the MakersVault-sliced G-code to a printer and print
      the part. Measure a critical dimension with calipers against a GUI-sliced print
      of the same file. This is the test that catches a silently wrong profile.
- [ ] **Multi-object plate.** Arrange four different objects on one plate in the
      MakersVault plate builder, slice, print. Confirm placement matches what you saw
      on screen.
- [ ] **Profile fidelity.** Pick your most heavily customized filament profile (the
      PA6-CF or equivalent). Slice through the pipeline. Open the output 3MF in Orca
      and confirm every override survived.
- [ ] **Fresh machine.** On a machine with no slicer installed, confirm the download
      offer works and the app is usable afterward.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

## D2 — Print Memory: the JobRun chain

**Goal:** Every job produces a durable, queryable record linking the exact revision of
the exact file to the exact settings and the real outcome.

This is the differentiating feature. It needs a full season of real data to become
valuable, which is why it ships this early rather than at the end.

**Status:** NOT STARTED

### The linkage problem, and the fix

Hashing G-code does not work for matching a run back to a library file: the user
re-slices and the hash changes every time. Two mechanisms, implement both:

**1. Stamp the source at slice time.** MakersVault controls the slice (D1), so inject a
post-processing script that writes a header into the G-code:

```gcode
; MAKERSVAULT_ARTIFACT=<uuid>
; MAKERSVAULT_REVISION=<n>
; MAKERSVAULT_SLICE=<uuid>
```

PrusaSlicer, Orca, Bambu Studio, and Cura all support post-processing scripts. This
makes run-to-revision linkage deterministic instead of heuristic.

**2. Pull the file back from the machine.** For jobs MakersVault did not slice, fetch
the queued file and read its header. Moonraker and OctoPrint both expose file download;
Bambu in LAN + Developer Mode exposes the SD card over FTP. Without this, any job
started from the slicer or a phone app is invisible.

### Data model

Normalized columns for the ~15 fields that matter, plus a raw JSON blob for everything
else. Do not add a column per slicer setting; you will migrate forever.

```
JobRun
├── id, project_id, artifact_id, artifact_revision_id
├── machine_id, camera_id
├── machine_type          FDM | RESIN | LASER | CNC
├── source_file, source_hash, output_hash
├── slicer, slicer_version, firmware_version
├── material, material_brand, material_profile
├── plate_type            ← textured PEI vs smooth vs garolite
├── nozzle_diameter, nozzle_material    ← hardened vs brass
├── layer_height, nozzle_temp, bed_temp, chamber_temp
├── started_at, completed_at, duration, estimated_duration
├── outcome               SUCCESS | FAILED | CANCELLED | ABORTED | UNKNOWN
├── user_rating, user_notes
├── material_used_g, estimated_cost
├── recipe_id
└── raw_settings          JSON — the full resolved block from slice_info.config
```

`plate_type` and `nozzle_material` were absent from the original model and determine
adhesion outcomes more than half the fields that were present.

### Agent tasks

1. `JobRun` schema + migration. Every field nullable and capability-aware; no adapter
   populates everything.
2. Post-processing script injection in the D1 slice path.
3. G-code header parser: MakersVault stamps first, then slicer-native metadata
   (`; generated by`, thumbnail block, settings footer) as fallback.
4. File-pullback for Moonraker, OctoPrint, and Bambu FTP.
5. Automatic `JobRun` creation on job start; finalization on completion.
6. `KnownGoodRecipe`: promote a SUCCESS run to a reusable recipe. Language is
   **"these settings previously produced a successful print"** — never "optimal."
7. "Previously successful" banner on the artifact page, with a Reuse action that loads
   the recipe into the plate builder.
8. Cost per job: material used × material cost + machine time. Cheap to compute from
   data you already have, high perceived value.
9. Machine maintenance log — nozzle changes, belt tension, lube, lens cleaning — as a
   sibling table to `JobRun` keyed on `machine_id`.

### Agent exit criteria

- [ ] A job sliced and started through MakersVault produces a `JobRun` whose
      `artifact_revision_id` matches the source file, with no user input.
- [ ] A job started **outside** MakersVault (from the slicer, from the printer's touch
      screen) is detected, pulled back, and creates a `JobRun` with populated settings.
- [ ] Re-slicing the same revision twice produces two `JobRun`s linked to the same
      revision.
- [ ] `raw_settings` round-trips: the stored blob can regenerate an identical slice.
- [ ] Marking a run SUCCESS creates a recipe; the artifact page shows the banner.
- [ ] A machine adapter that reports no material data produces a `JobRun` with nulls,
      not an exception.

### Owner Gate D2

- [ ] **Re-print from memory.** Print a part. Wait a week. Open the artifact, hit
      Reuse, print again without touching a single setting. The second part must match
      the first.
- [ ] **Sideload detection.** Start a print from Orca directly, bypassing MakersVault
      entirely. Confirm a `JobRun` appears with correct settings within one minute.
- [ ] **Cross-machine.** Run the same artifact on two different printers. Confirm two
      recipes exist and the UI distinguishes them by machine, not just by artifact.
- [ ] **Cost sanity.** Weigh a finished print on a scale. Compare to
      `material_used_g`. Within 5% or the parser is wrong.
- [ ] **The real test:** next time you need to make something you have made before, use
      only MakersVault to recover the settings. If you reach for your notes or your
      memory instead, the feature is not done.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

## D3 — Tauri desktop shell

**Goal:** One installer. No Docker, no Python install, no terminal, and **no slicer
bridge**.

Only now, with the pipeline proven, is the shell worth building.

**Status:** NOT STARTED

### Agent tasks

1. Tauri 2 shell wrapping the existing React UI.
2. `makersvault-core` PyInstaller **onedir** bundle, two modes, supervised by Rust with
   automatic restart on crash.
3. Localhost binding, ephemeral port, per-session token (Part II §2.6).
4. Data directory resolution in Rust (Part II §2.5).
5. **Index-in-place library mode** (Decision D8). Copy-in remains available as an
   option. A file watcher keeps the index current.
6. `ApplicationAdapter` for launching Orca, PrusaSlicer, Bambu Studio, Cura, LightBurn,
   FreeCAD, KiCad. Narrow Tauri commands only:
   `open_artifact_in(adapter_id, artifact_id)`. Never expose `execute(string)`,
   `open(url)`, or `write(path)`.
7. **Delete the Go slicer bridge from the Desktop path.** Keep it in the repo for
   server users; remove it from the Desktop build and docs.
8. OS keyring for machine credentials — Windows Credential Manager, Secret Service on
   Linux. The database stores a reference, never the secret. Explicit, documented
   fallback behavior when no keyring exists.
9. System tray, native notifications, Tauri updater. Targets: NSIS + MSI on Windows,
   AppImage on Linux.
10. Signed release artifacts. Set up Azure Trusted Signing before the first public
    build.
11. `mv export` — one command producing a portable archive of library + database.

### Agent exit criteria

- [ ] Clean Windows 11 VM: download, install, launch, index a folder, open a file in
      the slicer. No Docker, no Python, no terminal, no bridge.
- [ ] Same on clean Ubuntu LTS via AppImage.
- [ ] Cold start to interactive UI under 5 seconds on a mid-range machine.
- [ ] Killing the sidecar process externally causes an automatic restart with no data
      loss and a visible-but-non-fatal UI state.
- [ ] Installer is signed; SmartScreen does not warn on a clean machine.
- [ ] No credential appears in the database, in logs, or in any config file.
- [ ] Indexing a 50,000-file library completes without unbounded memory growth.
- [ ] `mv export` output restores into a fresh install with everything intact.

### Owner Gate D3

- [ ] **Your actual library.** Point Desktop at your real files, on the real drive, in
      place. Confirm nothing was copied, moved, or renamed. Check free space before and
      after.
- [ ] **NAS mode.** Point Desktop on a laptop at the library on your NAS. Confirm
      indexing works over SMB and preview generation does not saturate the link.
- [ ] **The non-lab test.** Hand the installer to someone who has never run Docker.
      Watch them install it and open a model without help. Say nothing. Every place they
      hesitate is a bug.
- [ ] **Antivirus reality.** Install on a machine with a stock Defender configuration
      and, separately, one with third-party AV. Note anything quarantined.
- [ ] **Pull the plug.** Kill power to the machine mid-index. Reboot. Confirm the
      database is not corrupted.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

## D4 — Machine connectivity and Job Watch (telemetry only)

**Goal:** Machines appear in a dashboard, jobs are tracked automatically, and obvious
failures are caught — **without a single line of ML**.

**Status:** NOT STARTED

### Why telemetry before vision

A failure detector needs labeled data across arbitrary camera angles, lighting, bed
colors, and machine geometries. That dataset is the longest pole in any version of this
project, and Obico's free self-hosted option already occupies the category.

Telemetry catches real failures with zero training data:

- Extruder position advancing while progress is stalled → likely clog or grinding.
- Temperature target vs. actual divergence beyond a threshold → heater or thermistor
  fault.
- Estimated vs. actual elapsed time divergence beyond a margin.
- Filament runout sensor, where present.
- Machine reports an error, alarm, or door state.
- Job present but no motion for N minutes.

Frame differencing adds two more nearly free: **camera obstructed** and **nothing on
the bed when there should be**.

Ship these. They are useful on day one and they generate the labeled dataset any future
model would need.

### Agent tasks

1. `MachineAdapter` interface: `discover`, `connect`, `getIdentity`,
   `getCapabilities`, `getStatus`, `getCurrentJob`, `getTelemetry`, `getCameras`,
   `getHistory`, `pause`, `resume`, `cancel`. Capability-gated; never assume support.
2. `MoonrakerAdapter`, `OctoPrintAdapter`.
3. `BambuAdapter` — LAN mode + Developer Mode only. See Part IV §3.
4. Discovery: mDNS, known ports, manual entry. Discovery returns *candidates*; the user
   confirms before anything is trusted.
5. **New machines default to read-only.** Control capability is disabled until the user
   explicitly enables it per machine.
6. `CameraAdapter`: Moonraker webcam, OctoPrint webcam, MJPEG, RTSP, USB (Media
   Foundation / V4L2). Prefer snapshot endpoints over stream capture where available.
7. Job Watch rules engine with a temporal state machine —
   `NORMAL → SUSPICIOUS → LIKELY_FAILURE`. A single transient reading returns to
   NORMAL. Thresholds configurable and per-machine.
8. **Alert budget:** maximum N alerts per job, default 2. Alert fatigue kills these
   features faster than missed detections.
9. Notify-only by default. Optional opt-in auto-pause on LIKELY_FAILURE. **Never
   auto-cancel.**
10. Workshop dashboard: machine list, state, progress, temps, current job, live view.
11. Time-lapse from the frames already being sampled. Cheap, universally wanted, and
    people post them publicly.

### Agent exit criteria

- [ ] Adding a Moonraker machine, an OctoPrint machine, and a Bambu machine all work
      through the same adapter interface with no adapter-specific code above the
      adapter layer.
- [ ] A machine reporting no camera, no chamber temp, and no history produces a working
      dashboard entry with absent fields, not errors.
- [ ] A newly added machine cannot be paused or cancelled until control is explicitly
      enabled.
- [ ] Simulated telemetry fixtures for each failure rule produce exactly one alert each.
- [ ] A ten-hour normal print fixture produces zero alerts.
- [ ] Bambu adapter detects the auth/Developer Mode state and surfaces a specific
      message, never a generic connection error.
- [ ] Time-lapse output is a valid MP4 and never blocks the job pipeline.

### Owner Gate D4

- [ ] **Cause each failure deliberately.** For every telemetry rule, make it happen on a
      real machine: pull the filament mid-print, disconnect a thermistor on a machine
      you are willing to fault, cancel from the touchscreen. Each must alert once.
- [ ] **The quiet test.** Run a full week of normal printing. Count alerts. More than
      one false alert per week means thresholds are wrong and the feature will be muted
      by users.
- [ ] **Cover the camera** with your hand for 30 seconds. Confirm obstruction detection
      fires and clears.
- [ ] **Bambu firmware roulette.** Confirm behavior on current firmware in Developer
      Mode. Then confirm the error message is comprehensible with Developer Mode turned
      off. Record the firmware version tested in this file.
- [ ] **Auto-pause, carefully.** Enable auto-pause on one machine only. Trigger it
      deliberately. Confirm the machine parks safely and the job is resumable.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

## D5 — MakersVault Vision: laser first

**Goal:** Place a design on real material by looking at it, instead of jogging to a
corner and typing coordinates.

This is the phase that solves one of your two actual pains, and it starts from a large
head start: **the `.lbrn2` renderer already exists.** The shape tree is already parsed
and drawn in a viewport. What is missing is the pixel→machine transform and a
positioned write-back.

**Status:** NOT STARTED

### Geometry is deterministic; do not use ML for it

Use OpenCV or equivalent for camera intrinsics, lens distortion correction, homography,
fiducial detection, edge detection, and coordinate transforms. Machine geometry must be
reproducible and debuggable. No inference in the coordinate path.

### Calibration without printed targets

LightBurn's camera setup requires printed dot cards and burned alignment targets, and it
is widely disliked. Calibrate using the machine itself:

1. Jog the head to four known machine coordinates spread across the bed.
2. At each, the user clicks the head position in the camera image.
3. Solve the homography from those four correspondences.
4. Store per-machine, with a validity check.

No printed target, no separate calibration workflow, and the result is inherently
expressed in machine coordinates.

Optionally add permanent fiducials (ArUco/AprilTag) at known bed positions so a bumped
camera can re-solve automatically rather than requiring recalibration.

### Parallax — the thing that will bite

A homography solved at bed level is wrong on the top surface of thick stock by
approximately `thickness × tan(viewing_angle)`. With a camera 400 mm above a 400 mm bed,
19 mm stock can be off by several millimetres at the corners.

Handle it explicitly:

- Store camera height and bed dimensions per machine.
- Take material thickness as an input (user-entered, or from the probe on CNC).
- Apply thickness compensation to the transform.
- If thickness is unknown, show the uncertainty in the UI rather than a false-precision
  number.

### Agent tasks

1. `CoordinateEngine`: intrinsics, distortion correction, homography solve, forward and
   inverse pixel↔machine transforms, thickness compensation, per-machine persistence.
2. Four-point machine-jog calibration wizard.
3. Optional fiducial detection and auto re-solve.
4. Material boundary detection (edge detection + contour) returning width, height,
   origin, and rotation with a confidence value. **Always manually correctable.**
5. Live overhead camera view as the placement canvas.
6. Reuse the existing `.lbrn2` renderer to overlay the design on the camera image;
   drag, rotate, snap to detected material edges.
7. **Write-back: export a new positioned `.lbrn2`.** Never modify the source file in
   place, under any circumstance. Corrupting a user's project file is an
   unrecoverable reputational event.
8. If the lbrn2 parser reads layer and cut settings (power, speed, passes, per-layer
   assignment), extract them into `JobRun.raw_settings` and enable laser recipes —
   "what worked last time on 3 mm baltic birch" becomes a query instead of a notebook.
9. Travel validation: reject a job whose bounds fall outside the machine envelope or
   outside the detected material, before anything is sent.

### Agent exit criteria

- [ ] Calibration converges from four points with reported reprojection error, and
      refuses to save above a configured error threshold.
- [ ] Round-trip test: a known machine coordinate → pixel → machine returns within
      0.2 mm across the full bed in a synthetic fixture.
- [ ] Thickness compensation measurably changes the transform; a unit test proves the
      correction direction and magnitude.
- [ ] Material detection returns rotation within 0.5° on fixture images.
- [ ] Exported `.lbrn2` opens in LightBurn with geometry and layer settings intact.
- [ ] Source file mtime and hash are unchanged after any placement operation. Assert
      this in a test.
- [ ] Out-of-bounds placement is blocked with a specific message naming the violated
      bound.

### Owner Gate D5

- [ ] **Calibrate on your laser** and record the reprojection error here: ________
- [ ] **The caliper test.** Place a scrap. Use MakersVault to position a 100 mm
      reference line at a known offset. Engrave lightly. Measure actual position with
      calipers against the intended position, at the **centre and all four corners** of
      the bed. Record all five errors: ______________________
      Target: within ±0.5 mm. If corner error is much worse than centre error, the
      distortion model is wrong.
- [ ] **Parallax check.** Repeat the corner measurement with 3 mm stock and then with
      19 mm stock, without recalibrating. Record the difference: ________
      This number is your parallax error. If compensation is working, it should be
      small. If it is several millimetres, compensation is not working.
- [ ] **The real job.** Do an actual alignment job you have been putting off — engraving
      onto an existing object, or fitting a cut to an odd offcut. If it is not faster
      than your current method, the workflow is wrong even if the math is right.
- [ ] **Round-trip in LightBurn.** Open a MakersVault-exported `.lbrn2` in LightBurn.
      Confirm every layer, power, speed, and pass count survived.
- [ ] **Source integrity.** Check the modification timestamp on the original project
      file after a placement session. It must be untouched.
- [ ] **Bump the camera** deliberately. Confirm the app detects invalid calibration
      rather than silently producing wrong coordinates. This is the failure mode that
      ruins material.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

## D6 — CNC: motion control and the gantry camera datum

**Goal:** Eliminate manual probe jogging for X/Y datum setting.

This is the phase that solves your second pain. It is also the first phase where
MakersVault emits motion, which changes the safety class of the entire codebase. Read
Part IV §4 before writing a line of it.

**Status:** NOT STARTED

### Gantry camera, not overhead, for the datum

For precise datum setting, a camera mounted on the spindle carriage at a fixed X/Y
offset is both more accurate and far simpler than overhead homography:

- Calibration is one measurement: drill a small dimple, jog until it is centred on the
  crosshair, record the delta. That delta is the entire calibration.
- At a fixed 50–80 mm working distance there is no perspective correction, no parallax,
  and no lens distortion worth modelling.
- Achievable accuracy ±0.05 mm. It is a digital edge finder.

The overhead camera from D5 still applies to CNC, for placing a design on the stock at
±0.5 mm. The two cameras do different jobs; do not try to make one do both.

### Motion is a hand-off, not a takeover

Over USB, a GRBL serial port is **exclusive** — MakersVault and gSender cannot both hold
it. FluidNC over WiFi allows multiple sessions; GRBL over USB does not.

Therefore MakersVault is a **setup tool**, not a sender:

```
connect → jog / probe / set work offset → disconnect → hand off to the user's sender
```

This keeps the blast radius small, matches the "do not replace the controller"
principle, and avoids competing with tools people already trust for job execution.

### Agent tasks

1. `GrblAdapter`: serial and telnet transport, real-time character handling (`?`, `!`,
   `~`, `0x18`), status polling, buffer management, alarm/door/hold state parsing.
2. Explicit connection lifecycle with visible connected/disconnected state and an
   automatic release on window close or app exit.
3. Jog controller: incremental and continuous jog, with a soft-limit precheck on every
   command.
4. Gantry camera view: live feed, crosshair overlay, digital zoom, edge detection under
   the crosshair with snap.
5. One-measurement camera-offset calibration wizard.
6. "Set XY here" → emits the correct work-offset command for the detected firmware.
7. Guided Z probe: position over a user-confirmed safe area, probe, set Z offset,
   retract. Never auto-select the probe location without confirmation.
8. Overhead placement for CNC reusing the D5 `CoordinateEngine`.
9. Travel and envelope validation before any offset is committed.

### Agent exit criteria

- [ ] No motion command is emitted from any code path that is not a direct, immediate
      user action in the current UI interaction. Enforce with a code-level audit and a
      test that asserts no motion originates from a timer, watcher, or background task.
- [ ] Every jog is soft-limit checked; out-of-range jogs are rejected client-side before
      transmission.
- [ ] Alarm, door, and hold states block all motion until explicitly cleared by the
      user.
- [ ] Serial port is released on app exit, window close, and crash.
- [ ] Loss of connection mid-operation leaves the UI in an unambiguous disconnected
      state — never an optimistic one.
- [ ] Camera offset calibration persists per machine and survives restart.
- [ ] No code path exists that starts a job. MakersVault sets offsets; it does not run
      jobs.

### Owner Gate D6

**Do the first three with the spindle unpowered and the tool removed.**

- [ ] **E-stop.** Physically hit E-stop during a jog. Confirm the app shows
      disconnected/alarm and refuses further motion until cleared.
- [ ] **Soft limits.** Deliberately command a jog past the machine envelope. It must be
      rejected before transmission, not by the controller.
- [ ] **Port contention.** Open gSender while MakersVault is connected. Confirm the
      conflict is handled with a clear message, not a hang or a corrupted stream.
- [ ] **Datum accuracy.** Using the gantry camera, set XY on a known feature. Then set
      XY the traditional way with a probe or edge finder. Record the delta: ________
      Target ±0.05 mm. Repeat five times to check repeatability, not just accuracy.
- [ ] **Cut a real part.** Set the datum entirely by camera, cut a part with known
      dimensions, measure it. This is the only test that matters.
- [ ] **The honest comparison.** Time yourself doing a datum setup the old way and the
      new way. If it is not meaningfully faster, the workflow needs work regardless of
      accuracy.
- [ ] **Rigidity.** Loosen and retighten the camera mount. Re-measure without
      recalibrating. If the error moves significantly, the mount design is the problem,
      not the software — note it for the hardware conversation.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

## D7 — 1.0

**Goal:** Ship it.

**Status:** NOT STARTED

### Definition of 1.0

A user can install MakersVault Desktop and:

1. Index an existing library in place — STEP, STL, 3MF, OBJ, SVG, and `.lbrn2`, all
   rendered and taggable.
2. Build a plate, slice it headlessly, and send it to a printer.
3. See every machine in one dashboard.
4. Get told when a job is going wrong, without being told when it isn't.
5. Look up what settings worked last time and reuse them in one click.
6. Place a laser job visually on real material.
7. Set a CNC datum with a camera instead of a probe jog.

With no Docker, no Python install, no terminal, and no bridge.

### Agent tasks

1. Onboarding: first-run library import, machine discovery, slicer detection.
2. Full-text search across names, tags, and notes, with type and machine filters.
3. Import from folders, ZIPs, and the existing MakerWorld/Printables/Thingiverse link
   flow.
4. Crash reporting, opt-in, with no file paths or credentials in payloads.
5. Complete `docs/` rewrite matching shipped behavior.
6. CI matrix: Windows 11 x86_64, Ubuntu LTS x86_64. Signed artifacts on both.
7. Migration path documented and tested for existing Docker users moving to Desktop.

### Agent exit criteria

- [ ] Clean-machine install to first successful print without documentation.
- [ ] Every feature in the 1.0 definition has an automated test.
- [ ] Zero known data-loss bugs.
- [ ] `mv export` round-trips on both platforms.
- [ ] Docs contain no reference to a feature that does not exist.

### Owner Gate D7

- [ ] **Five strangers.** Recruit five people from Discussions who are not current
      users. Watch or record their first session. Fix everything that stops more than
      one of them.
- [ ] **Existing user migration.** Take a current Docker user's real library through the
      migration. Nothing lost, nothing renamed.
- [ ] **Two weeks of your own use, exclusively.** Do not open a slicer GUI, LightBurn,
      or gSender for setup for two weeks. Every time you reach for one, write down why.
      That list is your real 1.1 backlog.
- [ ] **Uninstall test.** Uninstall cleanly. Confirm the library is untouched and the
      user's files are exactly where they started.

**Gate result:** ☐ PASSED  ☐ FAILED — notes: _______________

---

# PART IV — REFERENCE

## 4.1 Interfaces

```
MachineAdapter      connect / status / telemetry / job / control (capability-gated)
CameraAdapter       identity / capabilities / snapshot / stream / health
SlicerAdapter       detect / version / profiles / slice
ApplicationAdapter  detect / supports / open
CoordinateEngine    calibrate / pixelToMachine / machineToPixel / validate
PlatformServices    paths / secrets / notify / cameras / launch / startup
```

The product talks to interfaces. Providers implement them. No business logic branches on
machine brand or operating system.

### Capability flags

```
STATUS  TELEMETRY  JOB_PROGRESS  JOB_HISTORY  CAMERA
PAUSE   RESUME     CANCEL        UPLOAD       START_JOB
MOTION  PROBE      WORK_OFFSET   MATERIAL_USAGE  CHAMBER_TEMP
```

Never assume a machine supports an operation. Every call site checks.

## 4.2 Hardware acceleration (if inference is ever added)

Not in 1.0 scope, but if it is added later:

- **Windows priority: DirectML → CPU.** Not CUDA first. The CUDA and cuDNN
  redistributables add well over a gigabyte to the installer and create a support
  surface of driver-version mismatches. DirectML covers NVIDIA, AMD, and Intel with no
  redistributable.
- CUDA as an **optional on-demand download**, never bundled.
- Linux: CUDA if already present → OpenVINO → CPU.
- Never fail because acceleration is unavailable. Fall back to CPU at a reduced sampling
  rate.

## 4.3 Bambu integration reality

Bambu's firmware Authorization Control routes third-party file transfer through Bambu
Connect, which broke direct sending from Orca and broke third-party status panels.
Developer Mode is the escape hatch: it is **LAN-only** and exposes MQTT, live stream, and
FTP — but enabling it disables Bambu Handy and cloud remote printing, which is a real
ask for a casual user.

Consequences for the build:

- Version-gate the adapter. Detect firmware version and auth state at connect.
- When Developer Mode is off, show a specific message explaining what is needed and
  what it costs the user. Never a generic connection error.
- Expect breakage on firmware updates and expect it to look like a MakersVault bug.
  Keep the adapter isolated so a Bambu outage cannot destabilize anything else.
- Do not make Bambu a core dependency for any shared code path.

The audience most attracted to a no-Docker desktop app is disproportionately Bambu
owners. Plan for this friction rather than being surprised by it.

## 4.4 Motion safety rules — non-negotiable

Applies to every code path capable of emitting motion.

1. **Motion only on direct, immediate user action.** Never from a timer, a watcher, a
   retry, a background task, or a recovery path.
2. **Soft-limit check before every command.** Client-side, before transmission.
3. **Never auto-run a job.** MakersVault sets offsets. It does not start cuts.
4. **On a laser, never exceed framing power** outside an explicit user-initiated job.
5. **Alarm, door, and hold states block everything** until the user explicitly clears
   them.
6. **Release the port** on exit, close, and crash. A held port is a stuck machine.
7. **Connection state is never optimistic.** Unknown state is displayed as unknown.
8. **Automatic intervention is limited to pause.** Never cancel, never home, never
   move to a "safe" position on the machine's behalf.

## 4.5 Security

- Sidecars: localhost only, random per-session token, non-root, bounded input sizes,
  supervised restart, no secrets in logs.
- Tauri: narrow named commands only. Never `execute(string)`, `open(url)`, or
  `write(path)`.
- Never execute a path supplied by project metadata or an imported file.
- Uploaded maker files are untrusted input: size limits, pixel limits, archive
  expansion limits, parse timeouts.
- Updater and any future model downloads must be signature-verified with a documented
  trust root.
- Any future cloud service uses outbound connections initiated by the client. Never
  require an inbound firewall port.

## 4.6 Data portability commitment

Publish this and honor it:

- Files stay as files on disk, in the user's own directory structure.
- The SQLite schema is documented in the repo.
- `mv export` produces a complete, portable archive at any time.
- Uninstalling never touches the user's files.
- The software is MIT. If the project stops, the code does not.

This is worth more to the self-hosting audience than any feature.

---

# PART V — DEFERRED

Explicitly out of scope for 1.0. Listed so they are not silently smuggled in.

## Not in 1.0

| Item | Why deferred |
|---|---|
| ML failure detection | Dataset is the long pole; category is well served by Obico's free self-hosted option |
| Depth / ToF / LiDAR | Probe handles Z adequately; sensor fusion is a research project |
| Full workspace understanding, collision prediction | Depends on depth sensing |
| Cloud sync, remote alerts, hosted service | Recurring cost and ops burden with no revenue model behind it |
| Resin, PCB mill, pick-and-place adapters | `MachineAdapter` accommodates them; nobody needs to write them yet |
| Plugin marketplace | Ship the plugin interface at 1.0; the marketplace can wait |
| Multi-user / RBAC on Desktop | Server product already covers this |

## Community plugin interface (ship the interface, not the ecosystem)

You cannot own every machine. The person with an xTool should write the xTool adapter.
Ship a documented plugin surface at 1.0 covering `MachineAdapter`, `CameraAdapter`,
`ApplicationAdapter`, and metadata extractors — then let the community extend it.

## Hardware — next conversation

Two distinct products for two distinct buyers. Do not conflate them into one funnel.

**Vision Module (CNC/laser owners).** Gantry camera, overhead camera, rigid mount,
integrated lighting, per-machine mounting adapters, MCU or EEPROM carrying calibration
and identity. Higher price, smaller market, higher willingness to pay. This is the one
you personally need, and your lab can prototype it. It is also the harder first physical
product: optics, per-machine mounting, and an electronics BOM.

**Print camera kit (3D printing crowd).** Known camera, known lens, rigid mount, known
geometry, a validated calibration profile. Cheap, higher volume, low support burden.
Lower risk as a first physical product, and it carries a genuine engineering
justification rather than being a paywall: a *known* camera geometry is what makes any
future detection work reliable, because arbitrary angles and lighting are exactly what
wreck accuracy.

Both should keep third-party hardware fully supported. The first-party module sells on
known calibration, known optics, tested mounting, and automatic recognition — not on
artificial restriction.

---

# APPENDIX — Phase status board

Update as phases complete. This is the single source of truth for where the project is.

| Phase | Name | Agent | Owner Gate | Date |
|---|---|---|---|---|
| D0 | Truth in the repo | ☐ | ☐ | |
| D1 | Headless slice pipeline | ☐ | ☐ | |
| D2 | Print Memory / JobRun | ☐ | ☐ | |
| D3 | Tauri desktop shell | ☐ | ☐ | |
| D4 | Connectivity + Job Watch | ☐ | ☐ | |
| D5 | Vision — laser | ☐ | ☐ | |
| D6 | CNC motion + gantry datum | ☐ | ☐ | |
| D7 | 1.0 | ☐ | ☐ | |

## Decisions log

Record any deviation from Part I here, with the evidence that caused it.

| Date | Decision changed | Evidence | New position |
|---|---|---|---|
| | | | |

## Recorded measurements

Fill these in as gates are run. They are the project's ground truth about what the
software can actually claim.

| Measurement | Target | Actual | Date |
|---|---|---|---|
| Laser calibration reprojection error | < 1 px | | |
| Laser placement error, bed centre | ±0.5 mm | | |
| Laser placement error, worst corner | ±0.5 mm | | |
| Parallax delta, 3 mm vs 19 mm stock | < 0.5 mm | | |
| CNC gantry datum vs. probe | ±0.05 mm | | |
| CNC datum repeatability, 5 trials | ±0.05 mm | | |
| Cold start to interactive UI | < 5 s | | |
| False alerts per week of normal printing | < 1 | | |
| Bambu firmware version tested | — | | |