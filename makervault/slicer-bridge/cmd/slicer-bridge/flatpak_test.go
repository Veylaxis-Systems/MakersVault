package main

import (
	"bytes"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"
)

func TestFlatpakDiscoveryScopesAndIdentity(t *testing.T) {
	for _, scope := range []string{"--user", "--system"} {
		t.Run(scope, func(t *testing.T) {
			calls := []string{}
			args := flatpakArguments("com.bambulab.BambuStudio", func(candidate, app string) (string, error) {
				calls = append(calls, candidate)
				if candidate != scope {
					return "", errors.New("not installed")
				}
				return "app/" + app + "/x86_64/stable", nil
			})
			want := []string{"run", scope, "--arch=x86_64", "--branch=stable", "--file-forwarding", "com.bambulab.BambuStudio", "@@", "{file}", "@@"}
			if !reflect.DeepEqual(args, want) {
				t.Fatalf("unexpected portal handoff: %v", args)
			}
			if calls[0] != "--user" || (scope == "--user" && len(calls) != 1) {
				t.Fatalf("wrong scope precedence: %v", calls)
			}
		})
	}
	for _, ref := range []string{"runtime/com.bambulab.BambuStudio/x86_64/stable", "app/other/x86_64/stable", "app/com.bambulab.BambuStudio/--command=sh/stable", "app/com.bambulab.BambuStudio/x86_64/stable\nextra", "app/com.bambulab.BambuStudio/x86_64/stable/extra"} {
		if args := flatpakArguments("com.bambulab.BambuStudio", func(_, _ string) (string, error) { return ref, nil }); args != nil {
			t.Fatalf("invalid ref accepted: %q", ref)
		}
	}
}

func TestFlatpakResolutionPreservesNativeAndLocalOverrides(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("Linux package discovery")
	}
	dir := t.TempDir()
	flatpak := filepath.Join(dir, "flatpak")
	// This executable only returns metadata or prints literal argv; no slicer is launched.
	if err := os.WriteFile(flatpak, []byte("#!/bin/sh\nif [ \"$1\" = info ]; then printf 'app/%s/x86_64/stable\\n' \"$4\"; else printf '%s\\n' \"$@\"; fi\n"), 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", dir)
	var listing bytes.Buffer
	if err := writeAdapterList(&listing, Config{}); err != nil {
		t.Fatal(err)
	}
	for _, id := range []string{"bambu", "orca", "prusa", "kicad"} {
		if !strings.Contains(listing.String(), "adapter="+id+" source=builtin status=installed") {
			t.Fatalf("Flatpak omitted from diagnostics: %s", listing.String())
		}
	}
	for _, id := range []string{"bambu", "orca", "prusa"} {
		for _, tool := range []string{"open", "slicer"} {
			resolved, err := resolveAdapter(id, tool, Config{})
			if err != nil || resolved.Command != flatpak {
				t.Fatalf("%s/%s: %+v %v", id, tool, resolved, err)
			}
			filename := filepath.Join(dir, "literal $(touch nope); plate.3mf")
			args, err := expandFileArgument(resolved.Args, filename)
			if err != nil {
				t.Fatal(err)
			}
			output, err := exec.Command(resolved.Command, args...).Output()
			if err != nil {
				t.Fatal(err)
			}
			want := append([]string{}, args...)
			if !reflect.DeepEqual(strings.Split(strings.TrimSuffix(string(output), "\n"), "\n"), want) {
				t.Fatal("file argument was reinterpreted")
			}
		}
	}
	project, err := resolveAdapter("kicad", "open", Config{})
	if err != nil || project.Command != flatpak || !reflect.DeepEqual(project.Args, []string{"run", "--user", "--arch=x86_64", "--branch=stable", "org.kicad.KiCad", "{file}"}) {
		t.Fatalf("expected project path with no extra permissions: %+v %v", project, err)
	}
	native := filepath.Join(dir, "bambu-studio")
	if err := os.WriteFile(native, []byte("#!/bin/sh\nexit 0\n"), 0700); err != nil {
		t.Fatal(err)
	}
	resolved, err := resolveAdapter("bambu", "open", Config{})
	if err != nil || resolved.Command != native || !reflect.DeepEqual(resolved.Args, []string{"{file}"}) {
		t.Fatalf("native precedence lost: %+v %v", resolved, err)
	}
	custom := CustomAdapterConfig{Enabled: true, Label: "Local Bambu", Command: flatpak, Args: []string{"--local", "{file}"}, ContentRoles: []string{"primary"}, Extensions: []string{".3mf"}}
	resolved, err = resolveAdapter("bambu", "open", Config{Adapters: map[string]CustomAdapterConfig{"bambu": custom}})
	if err != nil || !reflect.DeepEqual(resolved.Args, custom.Args) {
		t.Fatalf("explicit override lost: %+v %v", resolved, err)
	}
	if command, _ := resolveFlatpakAdapter("untrusted-url-app"); command != "" {
		t.Fatal("unlisted app discovered")
	}
}

func TestFlatpakDiscoveryBoundsOutputAndTime(t *testing.T) {
	var output flatpakOutput
	if _, err := io.Copy(&output, strings.NewReader(strings.Repeat("x", 4097))); err == nil || output.buffer.Len() > 4096 {
		t.Fatal("discovery output bypassed the byte limit")
	}
	if runtime.GOOS != "linux" {
		t.Skip("Linux discovery executable")
	}
	dir := t.TempDir()
	for name, script := range map[string]string{"too-large": "while :; do printf '0123456789abcdef'; done", "stalled": "while :; do :; done"} {
		command := filepath.Join(dir, name)
		if err := os.WriteFile(command, []byte("#!/bin/sh\n"+script+"\n"), 0700); err != nil {
			t.Fatal(err)
		}
		if _, err := installedFlatpakRef(command, "--user", "com.bambulab.BambuStudio"); err == nil {
			t.Fatalf("unbounded discovery accepted: %s", name)
		}
	}
}
