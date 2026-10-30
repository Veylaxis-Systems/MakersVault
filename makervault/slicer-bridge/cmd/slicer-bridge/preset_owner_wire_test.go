package main

import (
	"context"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"testing"
	"time"

	"makersvault/slicer-bridge/internal/presetconsent"
	"makersvault/slicer-bridge/internal/presetfiles"
	"makersvault/slicer-bridge/internal/presetimport"
	"makersvault/slicer-bridge/internal/presetworker"
	"makersvault/slicer-bridge/internal/printerpreset"
)

// Only the test binary substitutes browser launch with a private pipe. Everything
// after the URI (owner, HTTP forms, file workers, HTTPS transfer) is production.
// Trust uses an isolated process SSL_CERT_FILE, never an insecure TLS transport.
type fixturePresetOwner struct{ *presetconsent.LocalServer }

func (o fixturePresetOwner) OpenBrowser(context.Context) error {
	return json.NewEncoder(os.Stdout).Encode(map[string]string{"local_url": o.URL()})
}

func presetOwnerFixture() int {
	var input struct {
		LaunchURL string `json:"launch_url"`
	}
	d := json.NewDecoder(io.LimitReader(os.Stdin, 16385))
	d.DisallowUnknownFields()
	if d.Decode(&input) != nil {
		return 2
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	err := runPresetImport(ctx, input.LaunchURL, func(ctx context.Context, request presetimport.Request) (presetImportOwner, error) {
		owner, err := newPresetImportOwner(ctx, request)
		if err != nil {
			return nil, err
		}
		return fixturePresetOwner{owner.(*presetconsent.LocalServer)}, nil
	})
	if err != nil {
		return 3
	}
	return 0
}

func TestPresetEntrypointSelfWorker(t *testing.T) {
	root := t.TempDir()
	for _, name := range []string{"base.json", "common.json", "child.json"} {
		data, err := os.ReadFile(filepath.Join("../../internal/printerpreset/testdata", name))
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(root, name), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	response, err := presetworker.Run(ctx, presetworker.Request{Operation: "project",
		Inputs: []presetfiles.Input{{Root: root, Files: []string{"child.json", "base.json", "common.json"},
			Source: printerpreset.Source{Namespace: "private-local-selection", Kind: printerpreset.System}}},
		Picks: []presetworker.Pick{{Kind: printerpreset.System, Name: "Fixture P1S 0.4"}}})
	if err != nil || len(response.Candidates) != 1 || !response.Candidates[0].Complete() {
		t.Fatalf("entrypoint worker did not produce one complete candidate: %v", err)
	}
}
