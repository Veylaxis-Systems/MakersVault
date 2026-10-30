//go:build makersvault_native_qualification

// A separately authorized desktop diagnostic, not a shipping bridge entrypoint.
package main

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"time"

	"makersvault/slicer-bridge/internal/presetui"
)

var sourceRevision = "unrecorded"

type receipt struct {
	SchemaVersion               int    `json:"schema_version"`
	Scope                       string `json:"scope"`
	SourceRevision              string `json:"source_revision"`
	Outcome                     string `json:"outcome"`
	SessionID                   uint32 `json:"session_id"`
	NonElevated                 bool   `json:"non_elevated"`
	InputDesktop                bool   `json:"input_desktop"`
	BrowserAccepted             bool   `json:"browser_accepted"`
	BrowserDocumentDelivered    bool   `json:"browser_document_delivered"`
	BrowserTitleVisible         bool   `json:"browser_title_visible"`
	DialogVisible               bool   `json:"dialog_visible"`
	DialogCancelled             bool   `json:"dialog_cancelled"`
	ContextDialogVisible        bool   `json:"context_dialog_visible"`
	ContextCancellationReturned bool   `json:"context_cancellation_returned"`
	OwnedDialogsGone            bool   `json:"owned_dialogs_gone"`
	GateQualified               bool   `json:"gate_qualified"`
}

func approved(args []string) bool {
	return len(args) == 1 && args[0] == "--approved-desktop-fixture"
}

func main() {
	// No file worker, profile reader, general opener, or shipping URI dispatch.
	if len(os.Args) == 2 && os.Args[1] == presetui.Argument {
		os.Exit(presetui.Serve(os.Stdin, os.Stdout))
	}
	if !approved(os.Args[1:]) || runtime.GOOS != "windows" || runtime.GOARCH != "amd64" {
		os.Exit(2)
	}
	executable, err := os.Executable()
	if err != nil {
		os.Exit(2)
	}
	// Refuse reruns rather than overwriting any receipt or following an existing link.
	f, err := os.OpenFile(filepath.Join(filepath.Dir(executable), "desktop-receipt.json"), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		os.Exit(2)
	}
	r := receipt{SchemaVersion: 1, Scope: "approved-synthetic-desktop-smoke-only", SourceRevision: sourceRevision, Outcome: "preflight_refused"}
	ctx, cancel := context.WithTimeout(context.Background(), 75*time.Second)
	runDesktop(ctx, &r)
	cancel()
	err = json.NewEncoder(f).Encode(r)
	if e := f.Sync(); err == nil {
		err = e
	}
	if e := f.Close(); err == nil {
		err = e
	}
	if err != nil {
		os.Exit(2)
	}
	if r.Outcome != "smoke_passed" {
		os.Exit(1)
	}
}
