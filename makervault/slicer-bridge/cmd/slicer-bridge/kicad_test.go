package main

import (
	"archive/zip"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"
)

func projectFixture(t *testing.T, files map[string]string) string {
	t.Helper()
	name := filepath.Join(t.TempDir(), "project.zip")
	file, err := os.Create(name)
	if err != nil {
		t.Fatal(err)
	}
	out := zip.NewWriter(file)
	for path, value := range files {
		header := &zip.FileHeader{Name: path, Method: zip.Deflate}
		if value == "symlink" {
			header.SetMode(os.ModeSymlink | 0777)
		}
		entry, err := out.CreateHeader(header)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := entry.Write([]byte(value)); err != nil {
			t.Fatal(err)
		}
	}
	if err := out.Close(); err != nil {
		t.Fatal(err)
	}
	if err := file.Close(); err != nil {
		t.Fatal(err)
	}
	return name
}

func TestKiCadArchiveOpensOnlyProjectWithLocalDesignFiles(t *testing.T) {
	dir := t.TempDir()
	archive := projectFixture(t, map[string]string{
		"Drone FC/flight.kicad_pro": "{}", "Drone FC/flight.kicad_pcb": "board",
		"Drone FC/flight.kicad_sch": "schematic", "Drone FC/lib.pretty/u.kicad_mod": "footprint",
		"Drone FC/fp-lib-table": "library", "Drone FC/launch.sh": "script", "Drone FC/job.kicad_jobset": "job",
	})
	path, err := unpackKiCad(archive, dir)
	if err != nil || path != filepath.Join(dir, "Drone FC", "flight.kicad_pro") {
		t.Fatal(path, err)
	}
	for _, name := range []string{"flight.kicad_pcb", "flight.kicad_sch", "lib.pretty/u.kicad_mod", "fp-lib-table"} {
		if !fileExists(filepath.Join(filepath.Dir(path), name)) {
			t.Fatal(name)
		}
	}
	for _, name := range []string{"launch.sh", "job.kicad_jobset"} {
		if fileExists(filepath.Join(filepath.Dir(path), name)) {
			t.Fatal(name)
		}
	}
	if err := os.WriteFile(path, []byte("local edits"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := unpackKiCad(archive, dir); err == nil {
		t.Fatal("overwrote a local copy")
	}
	if data, _ := os.ReadFile(path); string(data) != "local edits" {
		t.Fatal("modified a local copy")
	}
}

func TestKiCadRejectsUnsafeAndAmbiguousArchives(t *testing.T) {
	for name, value := range map[string]string{
		"../escape": "x", "/absolute": "x", "C:/escape": "x", "bad\\path": "x", "link": "symlink",
		"OTHER.kicad_pro": "{}", "flight.KICAD_PCB": "duplicate", "large.txt": strings.Repeat("z", 65536),
	} {
		archive := projectFixture(t, map[string]string{"flight.kicad_pro": "{}", "flight.kicad_pcb": "board", name: value})
		if _, err := unpackKiCad(archive, t.TempDir()); err == nil {
			t.Errorf("accepted %q", name)
		}
	}
	for _, files := range []map[string]string{
		{"flight.kicad_pro": "{}", "wrong.kicad_pcb": "board"}, {"flight.kicad_pcb": "board"},
		{"flight.kicad_pro": "null", "flight.kicad_sch": "sch"},
	} {
		if _, err := unpackKiCad(projectFixture(t, files), t.TempDir()); err == nil {
			t.Fatal("accepted invalid project")
		}
	}
}

func TestKiCadLaunchUsesIndependentWorkingCopies(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the stand-in application uses a Unix shell")
	}
	archive := projectFixture(t, map[string]string{"Flight/flight.kicad_pro": "{}", "Flight/flight.kicad_pcb": "board"})
	server := httptest.NewServer(http.HandlerFunc(func(response http.ResponseWriter, req *http.Request) {
		if req.Header.Get("X-MakerVault-Handoff-Role") != "revision_primary" ||
			req.Header.Get("X-MakerVault-Handoff-Adapter") != "kicad" {
			t.Error("unbound KiCad grant")
		}
		http.ServeFile(response, req, archive)
	}))
	defer server.Close()
	manifest, _ := builtInAdapter("kicad")
	request := ProtocolRequest{
		Tool: "open", AppID: "kicad", ContentRole: "revision_primary",
		RedeemURL: server.URL + "/handoff/redeem", Grant: testGrant,
		Filename: "flight.zip", Adapter: manifest,
	}
	dir := t.TempDir()
	command := filepath.Join(t.TempDir(), "application")
	adapter := ResolvedAdapter{Manifest: manifest, Command: command, Args: []string{"{file}"}}
	if err := openKiCadProject(request, Config{}, dir, adapter); err == nil {
		t.Fatal("launched missing executable")
	}
	if entries, err := os.ReadDir(dir); err != nil || len(entries) != 0 {
		t.Fatal("failed launch left a partial copy")
	}
	if err := os.WriteFile(command, []byte("#!/bin/sh\nprintf '%s' \"$1\" > \"$MV_TEST_RECEIPT\"\n"), 0700); err != nil {
		t.Fatal(err)
	}
	opened := map[string]bool{}
	for range 2 {
		receipt := filepath.Join(t.TempDir(), "receipt")
		t.Setenv("MV_TEST_RECEIPT", receipt)
		if err := openKiCadProject(request, Config{}, dir, adapter); err != nil {
			t.Fatal(err)
		}
		deadline := time.Now().Add(3 * time.Second)
		var path string
		for time.Now().Before(deadline) {
			if data, err := os.ReadFile(receipt); err == nil && len(data) > 0 {
				path = string(data)
				break
			}
			time.Sleep(10 * time.Millisecond)
		}
		if opened[path] || filepath.Base(path) != "flight.kicad_pro" || !fileExists(filepath.Join(filepath.Dir(path), "flight.kicad_pcb")) {
			t.Fatal("expected a fresh copy with the matching board", path)
		}
		opened[path] = true
	}
}

func TestKiCadArchiveAuthority(t *testing.T) {
	adapter, _ := builtInAdapter("kicad")
	if !adapterAllows(adapter, "primary", "fc.ZIP") || !adapterAllows(adapter, "revision_primary", "fc.zip") ||
		adapterAllows(adapter, "supporting", "fc.zip") || adapterAllows(adapter, "primary", "fc.kicad_pro") {
		t.Fatal("unexpected KiCad roles or extensions")
	}
	for _, other := range builtInAdapterCatalog {
		if other.ID != "kicad" && adapterAllows(other, "primary", "fc.zip") {
			t.Fatal(other.ID)
		}
	}
	if validateExtensions([]string{".zip"}) == nil {
		t.Fatal("custom adapters gained ZIP access")
	}
	if _, err := customAdapterDefinition("kicad", CustomAdapterConfig{Command: filepath.Join(t.TempDir(), "foo"), Label: "Override", ContentRoles: []string{"primary"}, Extensions: []string{".zip"}, Args: []string{"{file}"}}, "linux"); err == nil {
		t.Fatal("overrode KiCad")
	}
}
