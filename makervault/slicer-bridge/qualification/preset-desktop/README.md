# Windows desktop smoke diagnostic (qualification only)

Build tag: `makersvault_native_qualification`. This is **not** a shipping bridge
entrypoint or a replacement for the manual `preset-native --ui-fixture` runner.
The manual runner's terminal check and exact `START UI TEST` confirmation stay
unchanged. This separate executable requires prior explicit owner authorization
for automated native UI and the exact `--approved-desktop-fixture` argument.

The October 30 owner approval permits a temporary, non-elevated, demand-only task
in the logged-in Windows desktop, removed afterward. It does not permit slicer
launches, installation, handler registration, profile/settings writes, security
policy changes, or bypassing an execution refusal.

Before any UI, this diagnostic checks Windows amd64, the active console session,
a non-elevated token, and the input-receiving desktop using read-only Windows APIs.
A locked, disconnected, service-session or elevated process refuses the test.
The only output file is an exclusively created `desktop-receipt.json` beside the
test executable. Existing receipts are never overwritten. The run is bounded by
75 seconds, with independently bounded helpers and per-check waits.

It exercises:

- The production `presetui.OpenBrowser` helper, opening only an ephemeral
  `127.0.0.1` URL backed by the unchanged production consent HTML/handler/CSP and
  synthetic in-memory metadata. A test-only HTTP host records a successful browser
  document GET. Read-only window enumeration records whether a matching page title
  is visible; it does not control the browser or prove paint, focus, accessibility,
  layout, consent interactions, or that a previously open matching tab is absent.
- The production `presetui.PickFolder` helper. It observes the exact native dialog
  title/class only in a direct same-executable child, rechecks that ownership and
  the input desktop, then sends `WM_CLOSE` to that specific HWND. No global input,
  filesystem navigation or folder selection occurs.
- A fresh native dialog cancelled through its owning context. It checks return
  status and the absence of owned direct helper processes/dialogs afterward.

Window/process enumeration is transient: no unrelated titles, inventories, local
paths, screenshots, nonce URLs or profile data are emitted. Native dialogs and
default browsers can still cause ordinary OS-side I/O/history; this is not a
zero-I/O guarantee. A shared browser/tab is intentionally **not** closed or killed.
The loopback listener and synthetic session close at the end of the browser check.

No file-worker dispatch or real-profile reader is linked into this command's
dispatch. A smoke pass is not native preset-import acceptance, actual rendering
qualification, application activation, or release clearance. `gate_qualified`
always remains false. Full selection/approval, native deadlines, installed adapter
conformance and matched production integration remain separate requirements.

Windows API references: [task principal](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtaskprincipal),
[input desktop observation](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getuserobjectinformationw),
[bounded window messaging](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendmessagetimeoutw).
