//go:build makersvault_native_qualification && windows && amd64

package main

import (
	"context"
	"errors"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"makersvault/slicer-bridge/internal/presetconsent"
	"makersvault/slicer-bridge/internal/presetui"
)

// Absolute system DLL paths: never search the executable directory for UI DLLs.
var kernel = syscall.NewLazyDLL("kernel32.dll")
var user = syscall.NewLazyDLL(filepath.Join(os.Getenv("SystemRoot"), "System32", "user32.dll"))
var security = syscall.NewLazyDLL(filepath.Join(os.Getenv("SystemRoot"), "System32", "advapi32.dll"))

func preflight(r *receipt) bool {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	ok, _, _ := kernel.NewProc("ProcessIdToSessionId").Call(uintptr(os.Getpid()), uintptr(unsafe.Pointer(&r.SessionID)))
	console, _, _ := kernel.NewProc("WTSGetActiveConsoleSessionId").Call()
	if ok == 0 || r.SessionID == 0 || uintptr(r.SessionID) != console {
		return false
	}
	var token uintptr
	ok, _, _ = security.NewProc("OpenProcessToken").Call(^uintptr(0), 0x8, uintptr(unsafe.Pointer(&token)))
	if ok == 0 {
		return false
	}
	defer kernel.NewProc("CloseHandle").Call(token)
	var elevation, length uint32
	ok, _, _ = security.NewProc("GetTokenInformation").Call(token, 20, uintptr(unsafe.Pointer(&elevation)), 4, uintptr(unsafe.Pointer(&length)))
	r.NonElevated = ok != 0 && length == 4 && elevation == 0
	tid, _, _ := kernel.NewProc("GetCurrentThreadId").Call()
	desktop, _, _ := user.NewProc("GetThreadDesktop").Call(tid)
	var receivingInput uint32
	ok, _, _ = user.NewProc("GetUserObjectInformationW").Call(desktop, 6, uintptr(unsafe.Pointer(&receivingInput)), 4, uintptr(unsafe.Pointer(&length)))
	r.InputDesktop = ok != 0 && receivingInput != 0
	return r.NonElevated && r.InputDesktop
}

type processEntry struct {
	Size, Usage, PID             uint32
	Heap                         uintptr
	ModuleID, Threads, ParentPID uint32
	Priority                     int32
	Flags                        uint32
	Exe                          [260]uint16
}

var _ [568 - unsafe.Sizeof(processEntry{})]byte
var _ [unsafe.Sizeof(processEntry{}) - 568]byte

// Observe only whether an exact same-executable direct child owns the dialog.
// Never emit process inventories, arbitrary titles, folder contents or paths.
func children() map[uint32]bool {
	found := map[uint32]bool{}
	exe, err := os.Executable()
	if err != nil {
		return nil
	}
	h, _, _ := kernel.NewProc("CreateToolhelp32Snapshot").Call(2, 0)
	if h == ^uintptr(0) {
		return nil
	}
	defer kernel.NewProc("CloseHandle").Call(h)
	e := processEntry{Size: uint32(unsafe.Sizeof(processEntry{}))}
	ok, _, snapshotErr := kernel.NewProc("Process32FirstW").Call(h, uintptr(unsafe.Pointer(&e)))
	for ok != 0 {
		if e.ParentPID == uint32(os.Getpid()) && strings.EqualFold(syscall.UTF16ToString(e.Exe[:]), filepath.Base(exe)) {
			found[e.PID] = true
		}
		ok, _, snapshotErr = kernel.NewProc("Process32NextW").Call(h, uintptr(unsafe.Pointer(&e)))
	}
	if snapshotErr != syscall.Errno(18) {
		return nil
	} // ERROR_NO_MORE_FILES only
	return found
}

func windowText(hwnd uintptr, proc string) string {
	var buf [512]uint16
	n, _, _ := user.NewProc(proc).Call(hwnd, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
	if n == 0 || n >= uintptr(len(buf)-1) {
		return ""
	}
	return syscall.UTF16ToString(buf[:n])
}

type windowQuery struct {
	owned   map[uint32]bool
	dialog  uintptr
	browser bool
	valid   bool
}

var windowMu sync.Mutex
var currentWindowQuery *windowQuery
var enumWindow = syscall.NewCallback(func(hwnd, parameter uintptr) uintptr {
	q := currentWindowQuery
	if q == nil {
		return 0
	}
	visible, _, _ := user.NewProc("IsWindowVisible").Call(hwnd)
	if visible == 0 {
		return 1
	}
	var pid uint32
	user.NewProc("GetWindowThreadProcessId").Call(hwnd, uintptr(unsafe.Pointer(&pid)))
	if q.owned[pid] {
		if windowText(hwnd, "GetClassNameW") == "#32770" && windowText(hwnd, "GetWindowTextW") == "MakersVault: choose a slicer data folder" {
			q.dialog = hwnd
		}
	} else if strings.HasPrefix(windowText(hwnd, "GetWindowTextW"), "MakersVault · Local printer presets") {
		// Read-only observation; never send input/messages to a shared browser.
		q.browser = true
	}
	return 1
})

func windows() windowQuery {
	windowMu.Lock()
	defer windowMu.Unlock()
	q := windowQuery{owned: children()}
	if q.owned == nil {
		return q
	}
	currentWindowQuery = &q
	ok, _, _ := user.NewProc("EnumWindows").Call(enumWindow, 0)
	q.valid = ok != 0
	currentWindowQuery = nil
	return q
}

func until(ctx context.Context, duration time.Duration, check func() bool) bool {
	deadline := time.NewTimer(duration)
	defer deadline.Stop()
	tick := time.NewTicker(200 * time.Millisecond)
	defer tick.Stop()
	for {
		if check() {
			return true
		}
		select {
		case <-ctx.Done():
			return false
		case <-deadline.C:
			return false
		case <-tick.C:
		}
	}
}

type statusWriter struct {
	http.ResponseWriter
	status int
	bytes  int
}

func (w *statusWriter) WriteHeader(status int) {
	w.status = status
	w.ResponseWriter.WriteHeader(status)
}
func (w *statusWriter) Write(b []byte) (int, error) {
	if w.status == 0 {
		w.WriteHeader(http.StatusOK)
	}
	n, err := w.ResponseWriter.Write(b)
	w.bytes += n
	return n, err
}

func browser(ctx context.Context, r *receipt) {
	session, err := presetconsent.NewUIQualification(ctx)
	if err != nil {
		return
	}
	defer session.Close()
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return
	}
	defer listener.Close()
	handler, err := presetconsent.NewLocalHandler(session, listener.Addr().String())
	if err != nil {
		return
	}
	var delivered atomic.Bool
	server := &http.Server{ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 5 * time.Second, WriteTimeout: 10 * time.Second, IdleTimeout: 2 * time.Second, MaxHeaderBytes: 8192,
		Handler: http.HandlerFunc(func(w http.ResponseWriter, request *http.Request) {
			tracked := &statusWriter{ResponseWriter: w}
			handler.ServeHTTP(tracked, request)
			// A shell return alone cannot set this. Only an actual document GET,
			// accepted by the unchanged production handler/CSP, can set it.
			if request.Method == "GET" && request.Header.Get("Sec-Fetch-Dest") == "document" && tracked.status == 200 && tracked.bytes > 0 {
				delivered.Store(true)
			}
		}),
	}
	stopped := make(chan struct{})
	go func() { defer close(stopped); _ = server.Serve(listener) }()
	defer func() { _ = server.Close(); <-stopped }()
	r.BrowserAccepted = presetui.OpenBrowser(ctx, handler.URL()) == nil
	if !r.BrowserAccepted {
		return
	}
	until(ctx, 25*time.Second, func() bool {
		r.BrowserDocumentDelivered = delivered.Load()
		observed := windows()
		r.BrowserTitleVisible = observed.valid && observed.browser
		return r.BrowserDocumentDelivered && r.BrowserTitleVisible
	})
	// No screenshots, synthetic keystrokes, browser process termination, or tab
	// manipulation. Rendering/accessibility/approval is a separate qualification.
}

func dialog(ctx context.Context, r *receipt, cancelContext bool) {
	if !preflight(&receipt{}) {
		return
	}
	childCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	result := make(chan error, 1)
	go func() { _, err := presetui.PickFolder(childCtx); result <- err }()
	var hwnd uintptr
	seen := until(ctx, 15*time.Second, func() bool { observed := windows(); hwnd = observed.dialog; return observed.valid && hwnd != 0 })
	if cancelContext {
		r.ContextDialogVisible = seen
	} else {
		r.DialogVisible = seen
	}
	if !seen {
		cancel()
	} else if cancelContext {
		cancel()
	} else {
		// Re-resolve exact owned HWND immediately before WM_CLOSE. No global
		// input, provider navigation, shared browser, or unrelated window target.
		observed := windows()
		if !preflight(&receipt{}) || !observed.valid || observed.dialog != hwnd {
			cancel()
		} else {
			var response uintptr
			user.NewProc("SendMessageTimeoutW").Call(hwnd, 0x10, 0, 0, 0x2|0x20, 2000, uintptr(unsafe.Pointer(&response)))
		}
	}
	select {
	case err := <-result:
		if cancelContext {
			r.ContextCancellationReturned = seen && childCtx.Err() == context.Canceled && errors.Is(err, presetui.Code("ui_cancelled"))
		} else {
			r.DialogCancelled = seen && childCtx.Err() == nil && errors.Is(err, presetui.Code("ui_cancelled"))
		}
	case <-time.After(5 * time.Second):
		cancel()
	case <-ctx.Done():
		cancel()
	}
	r.OwnedDialogsGone = until(ctx, 3*time.Second, func() bool {
		observed := windows()
		return observed.valid && observed.dialog == 0 && len(observed.owned) == 0
	})
}

func runDesktop(ctx context.Context, r *receipt) {
	if !preflight(r) {
		return
	}
	r.Outcome = "smoke_incomplete"
	browser(ctx, r)
	dialog(ctx, r, false)
	if r.OwnedDialogsGone {
		dialog(ctx, r, true)
	}
	if r.BrowserAccepted && r.BrowserDocumentDelivered && r.BrowserTitleVisible && r.DialogVisible && r.DialogCancelled && r.ContextDialogVisible && r.ContextCancellationReturned && r.OwnedDialogsGone {
		r.Outcome = "smoke_passed"
	}
}
