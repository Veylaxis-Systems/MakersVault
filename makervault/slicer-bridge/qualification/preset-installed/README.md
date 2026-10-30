# Installed system-preset qualification

Build separately with `makersvault_native_qualification`. This is **not** the
shipping bridge, an installer, or the synthetic native-UI runner. Use only with
explicit permission to read the current Windows user's system printer presets:

```text
preset-installed.exe --inspect-installed-system-presets
```

The flag has no path, URL, account or adapter arguments. It obtains Windows native
known-folder hints and uses the existing bounded/no-follow file worker on the
ordinary stable Bambu Studio, OrcaSlicer and PrusaSlicer data locations. Only system
printer indexes and their referenced machine profiles are read. All user accounts,
user presets, application settings, cloud credentials, filament/process profiles,
custom/portable installations and alternate release channels are excluded.

Each worker keeps the existing 15-second budget, bounded input/output and cleanup
rules. The complete observation has a three-minute budget, at most 32 vendor bundles
and 1,000 projected presets per adapter. Exceeding a limit is a recorded refusal,
not a truncated success. Multiple selection batches re-read the bounded source;
the aggregate is an observation, not an atomic cross-batch filesystem snapshot.

Output contains counts, fixed outcomes and a digest of projected metadata—not
paths, accounts, preset labels, raw documents or raw errors. There is no browser,
dialog, network client, slicer launch, installation, profile write or policy change.
Only the diagnostic executable is transferred, to an existing owner-approved test
area; its source identity and SHA-256 must be recorded and checked first. Stop on
OS execution-policy/security failures; never disable or bypass them.

`standard_system_source_unavailable` does not prove an application is uninstalled.
Geometry-complete metadata does not mean a printer is owned, selected, or ready to
print. Executable version resources must be observed separately, not inferred from
profile bundle versions. Exit zero means a receipt was produced; `gate_qualified`
is always false. This tool does not qualify GUI/session access, user-preset reads,
native slicer import or the end-to-end production preset-import workflow.
