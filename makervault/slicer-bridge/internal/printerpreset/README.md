# Printer-preset review projections

This internal package has no filesystem discovery, network, command or persistence
code, and is **not yet called by the bridge executable**. It consumes documents
supplied by a future consented, bounded local reader. No automatic workstation scan
or new public bridge command is enabled by adding this package.

`NewBambu(ctx)` creates one serial catalog operation. `Add(source, reader)` projects
one already-authorized machine document. `Resolve(namespace, kind, exactName)` returns
a typed review candidate or a redacted reason code. A failed Add invalidates the
catalog, so callers cannot quietly offer a truncated scan as complete. Catalog
construction is not concurrency-safe; finish one operation before sharing results.

MP-1b-5 adds `AddIndexed` (bind manifest name before retaining a document),
`ReadIndex` (charge index bytes/files to the same budget) and `Selections` (validate
all loaded parent chains and list only explicit true instantiation). Parser version
`bambu-projection-2` additionally rejects malformed instantiation, case-aliased
headers/duplicates and non-ASCII keys. Original projection fingerprints therefore
carry a different parser version; old evidence is historical, not requalified.
MP-1b-6 adds `AddLocalUserMachine` for the selected machine-directory context,
requiring user/version headers and retaining explicit hidden settings. Missing
instantiation is selectable only on that dedicated path. Generic/system schemas
remain strict. File version is validated locally then discarded; current parser
version is `bambu-projection-3`. See the [saved-user contract and limits](../presetfiles/SAVED_USER.md).

The source namespace and discarded settings do not enter the candidate or its
fingerprint. Source labels may still contain user-authored private text: the later
import review must show what will be shared. Version strings are supplied observations,
not proof of a supported application build. The fingerprint hashes Go's deterministic
JSON projection with the fingerprint field omitted. Shared golden encodings now
prove API/bridge parity for Bambu, Orca and Prusa; the API independently validates
and stores immutable snapshots. Production bridge import is still inactive.

`Complete()` means the **projected layout fields** are present and valid under this
parser's rules. It is not a trusted validator for caller-mutated structs, a verified
snapshot, an owned/online printer, a compatible output, or a print-safety certificate.
The API independently validates submitted metadata.

## Independent Orca and Prusa adapters

`NewOrca(ctx)` uses the bounded JSON/inheritance engine with its own adapter ID,
`orca-projection-1` parser identity, authored fixtures and independent expected
geometry. Its file reader requires an explicitly selected vendor manifest; it
does not scan every vendor or follow filament/process/script references.

`NewPrusa(ctx)` implements the distinct INI format (`prusa-projection-1`).
`AddBundle` retains printer sections, validates vendor bundle version, resolves
ordered semicolon-separated parents (last parent wins, then the child), and never
offers hidden `*` templates. `AddLocalUserPrinter` accepts a flat saved printer
INI with a filename-derived identity. It does not flatten vendor inheritance for
that format or guess slicer defaults: absent layout fields remain incomplete.
The implementation follows the pinned Prusa
[bundle resolver](https://github.com/prusa3d/PrusaSlicer/blob/b028299c770b8380ee81c921a2867d522f288123/src/libslic3r/PresetBundle.cpp)
and [saved-preset loader](https://github.com/prusa3d/PrusaSlicer/blob/b028299c770b8380ee81c921a2867d522f288123/src/libslic3r/Preset.cpp).

Prusa retains only allowlisted layout fields, with 200,000 lines, 10,000 sections,
2,048 keys per section and 16 KiB per retained value, in addition to shared byte,
time and inheritance limits. Duplicate/case-aliased keys, cycles, missing parents,
unsupported escapes and ambiguous geometry fail closed. Multi-nozzle/resin inputs
remain unsupported. A format without exclusion fields yields no declared exclusions;
that is not proof of physical clearance. Scripts and credentials are discarded.

The separately tagged `makersvault_profile_sources` test checks SHA-256-bound
public profiles for each named slicer, supplied through the explicit
`MAKERSVAULT_PUBLIC_PROFILE_FIXTURES` directory. It never downloads or scans local
profiles. Public vendor fixtures stay outside the repository; authored fixtures
are used by ordinary and native Windows tests. These checks establish source-format
projection, not installed-slicer conformance or the owner's application version.

The tagged reader test `TestPinnedPublicBambuFullBundle` additionally requires
`MAKERSVAULT_PUBLIC_BAMBU_LOCATION`: an explicitly staged public 2.8.2.61 AppImage
index and its machine files in `system/BBL.json` and `system/BBL/machine/`. Its exact
index hash is checked before discovery. It exposed the missing known
`wrapping_detection_gcode` template exclusion; adding that name skips script reads
without relaxing machine identity, inheritance or unknown-include rules. Existing
normalized golden projections and parser identities are unchanged. Full-bundle
discovery is not a claim that every candidate has supported complete geometry.

## Supported projection and limits

- Exact namespace/name inheritance; system profiles cannot inherit user profiles.
  Ambiguous user/system parents fail instead of guessing precedence. Hidden/missing
  instantiation is not assumed selectable by generic/system parsing. Actual profiles and vendor
  precedence compatibility remain to be qualified.
- FFF/corexy, i3 or delta descriptions; one nozzle; one distinct tool identity.
  Unsupported multiple-tool, per-tool or auxiliary wrapping geometry is explicit.
- Simple bed polygons, including centered/concave shapes, retain their vertices.
  XY is translated to the bed minima and the original offset is retained.
- Bambu exclusions are groups of four rectangle vertices, not one long polygon.
  Empty is distinct from absent. Nonrectangular exclusions are unsupported by this
  adapter; the later normalized contract can represent other polygons.
- Recognized G-code-template include names are never opened or executed; other
  include forms fail. Credential, account, URL, arbitrary notes, image/path and
  script fields are discarded. No raw vendor document is serialized as output.
- 10,000 documents, 8 MiB/document, 128 MiB total; 16 inheritance levels, 15 seconds
  per catalog operation. JSON depth 32, 65,536 value tokens, 2,048 keys/object and
  256 items/retained array; duplicate keys and invalid UTF-8 fail. Only known flat
  field shapes are retained; an explicit unknown source schema marker fails.
- Labels/retained strings are bounded to 200 Unicode characters without controls.
  Coordinates must lie within ±10,000 mm and spans/heights within 10,000 mm; nozzle
  range 0.05–10 mm. The geometry tolerance is 1e-8; this conservative parser check
  is not the forthcoming packing/collision solver.

Read one bounded document at a time. Cancellation is checked between Reader calls
and JSON tokens; it does **not** interrupt an arbitrarily blocked Reader. The future
OS boundary must reject special files and escape paths and bound its I/O separately.
No `os.Root`/symlink/reparse-point or native Windows filesystem qualification is
claimed by pure projection tests. These limits do not change model-upload limits.

The synthetic fixtures and tests cover normalization, privacy, geometry, error and
budget boundaries. Named public source references are recorded in the
[fixture inventory](../../../docs/evidence/gate-13/MAKE_PLATE_FIXTURES.md).
No test asserts support for all Bambu profiles or the owner's reported `v2.8.0.6`.
