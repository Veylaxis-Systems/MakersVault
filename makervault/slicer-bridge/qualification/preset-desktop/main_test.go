//go:build makersvault_native_qualification

package main

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"makersvault/slicer-bridge/internal/presetui"
)

func TestExplicitDesktopAuthority(t *testing.T) {
	for _, args := range [][]string{nil, {"--inspect"}, {"--ui-fixture"}, {"--approved-desktop-fixture", "extra"}, {"--approved-desktop-fixture=true"}, {"https://example.invalid"}} {
		if approved(args) {
			t.Fatalf("accepted unexpected arguments")
		}
	}
	if !approved([]string{"--approved-desktop-fixture"}) {
		t.Fatal("explicit diagnostic flag refused")
	}
}

func TestCancelledContextUsesNativeUIContractWithoutLaunching(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := presetui.PickFolder(ctx)
	if !errors.Is(err, presetui.Code("ui_cancelled")) {
		t.Fatal("native UI cancellation contract changed")
	}
}

func TestReceiptNeverClaimsGateOrLeaksPaths(t *testing.T) {
	b, err := json.Marshal(receipt{SchemaVersion: 1, Scope: "approved-synthetic-desktop-smoke-only", Outcome: "smoke_passed"})
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(b), `"gate_qualified":false`) {
		t.Fatal("gate must remain unqualified")
	}
	for _, forbidden := range []string{"http:", "https:", "Users", "token", "account", "profile", "path"} {
		if strings.Contains(string(b), forbidden) {
			t.Fatalf("unexpected private data field: %s", forbidden)
		}
	}
}
