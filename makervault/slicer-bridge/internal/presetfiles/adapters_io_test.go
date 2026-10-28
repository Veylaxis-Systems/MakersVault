//go:build (linux || windows) && (amd64 || arm64)

package presetfiles

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"makersvault/slicer-bridge/internal/printerpreset"
)

func adapterFixture(t *testing.T, adapter string) AdapterSource {
	t.Helper()
	root := t.TempDir()
	source := AdapterSource{AdapterID: adapter, Root: root}
	write := func(relative string, data []byte) {
		t.Helper()
		name := filepath.Join(root, relative)
		if err := os.MkdirAll(filepath.Dir(name), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(name, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	fixture := func(name string) []byte {
		t.Helper()
		data, err := os.ReadFile(filepath.Join("../printerpreset/testdata", name))
		if err != nil {
			t.Fatal(err)
		}
		return data
	}
	if adapter == "orca" {
		source.Bundle = "FixtureVendor.json"
		write("system/FixtureVendor.json", []byte(`{"name":"Fixture Vendor","version":"1.2.3.4","machine_list":[{"name":"Fixture Orca base","sub_path":"machine/base.json"},{"name":"Fixture Orca 0.6","sub_path":"machine/child.json"},{"name":"Fixture Orca template machine_start_gcode","sub_path":"machine/trap.json"}]}`))
		write("system/FixtureVendor/machine/base.json", fixture("orca-base.json"))
		write("system/FixtureVendor/machine/child.json", fixture("orca-child.json"))
		write("system/FixtureVendor/machine/trap.json", []byte("MALFORMED_SCRIPT_NOT_READ"))
		write("system/FixtureVendor/machine/unlisted.json", []byte("UNLISTED_NOT_READ"))
		write("user/private-account/machine/private-filename.json", []byte(`{"name":"Orca user fixture","from":"User","version":"2.4.2","inherits":"Fixture Orca 0.6"}`))
		write("OrcaSlicer.conf", []byte("PRIVATE_CONFIGURATION_NOT_READ"))
	} else {
		source.Bundle = "FixtureVendor.ini"
		write("vendor/FixtureVendor.ini", fixture("prusa-bundle.ini"))
		write("printer/Prusa user fixture.ini", []byte("printer_technology=FFF\nbed_shape=0x0,100x0,100x100,0x100\nmax_print_height=120\nnozzle_diameter=0.8\nprinthost_apikey=fixture-private-key\n"))
		write("PrusaSlicer.ini", []byte("PRIVATE_CONFIGURATION_NOT_READ"))
		write("physical_printer/private.ini", []byte("PRIVATE_PHYSICAL_PRINTER_NOT_READ"))
	}
	return source
}

func TestAdapterDiscoveryAndFreshSelection(t *testing.T) {
	for _, adapter := range []string{"orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			source := adapterFixture(t, adapter)
			names, err := ListAdapterBundles(context.Background(), adapter, source.Root)
			if err != nil || !reflect.DeepEqual(names, []string{source.Bundle}) {
				t.Fatal(names, err)
			}
			for _, user := range []bool{false, true} {
				if user {
					if adapter == "orca" {
						source.Account = "private-account"
					} else {
						source.Account = "user"
					}
				}
				discovery, err := DiscoverAdapter(context.Background(), source)
				if err != nil || !discovery.Validate(adapter, user) {
					t.Fatal(discovery, err)
				}
				want := 1
				if user {
					want = 2
				}
				if len(discovery.Selections) != want {
					t.Fatal("wrong choices", discovery)
				}
				candidates, err := SelectAdapter(context.Background(), source, discovery.Selections)
				if err != nil || len(candidates) != want {
					t.Fatal(err, candidates)
				}
				for _, candidate := range candidates {
					if candidate.AdapterID != adapter || !candidate.Complete() || candidate.Source.ApplicationVersion != "" {
						t.Fatal(candidate)
					}
					data, _ := json.Marshal(candidate)
					for _, private := range []string{source.Root, "private-account", "private-filename", "fixture-private", "PRIVATE_"} {
						if strings.Contains(string(data), private) {
							t.Fatal("private data escaped")
						}
					}
				}
			}
			if adapter == "orca" {
				file := filepath.Join(source.Root, "system/FixtureVendor/machine/child.json")
				data, _ := os.ReadFile(file)
				if err = os.WriteFile(file, []byte(strings.ReplaceAll(string(data), "Fixture Orca 0.6", "Renamed")), 0600); err != nil {
					t.Fatal(err)
				}
			} else {
				file := filepath.Join(source.Root, "vendor/FixtureVendor.ini")
				data, _ := os.ReadFile(file)
				if err = os.WriteFile(file, []byte(strings.ReplaceAll(string(data), "Fixture Prusa 0.4", "Renamed")), 0600); err != nil {
					t.Fatal(err)
				}
			}
			name := "Fixture Orca 0.6"
			if adapter == "prusa" {
				name = "Fixture Prusa 0.4"
			}
			if result, err := SelectAdapter(context.Background(), source, []printerpreset.Selection{{Kind: printerpreset.System, Name: name}}); result != nil || err == nil {
				t.Fatal("stale identity silently substituted")
			}
		})
	}
}

func TestAdapterSourceSelectionRefusesPathsAndWrongFormats(t *testing.T) {
	for _, adapter := range []string{"orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			source := adapterFixture(t, adapter)
			for _, bundle := range []string{"../outside.ini", `C:\private\file.ini`, "https://private.invalid/file.ini", "unsupported.cfg", "CON.ini", "file.ini:stream"} {
				bad := source
				bad.Bundle = bundle
				if d, err := DiscoverAdapter(context.Background(), bad); d != nil || err == nil {
					t.Fatal("bad bundle accepted")
				}
			}
			bad := source
			bad.Account = "../private"
			if d, err := DiscoverAdapter(context.Background(), bad); d != nil || err == nil {
				t.Fatal("bad account accepted")
			}
			if _, err := SelectAdapter(context.Background(), source, nil); err == nil {
				t.Fatal("empty selection accepted")
			}
			ctx, cancel := context.WithCancel(context.Background())
			cancel()
			if _, err := DiscoverAdapter(ctx, source); err == nil {
				t.Fatal("cancel ignored")
			}
		})
	}
}

func TestINIReaderRefusesLinksAndPreservesBytes(t *testing.T) {
	source := adapterFixture(t, "prusa")
	file := filepath.Join(source.Root, "vendor", source.Bundle)
	before, err := os.ReadFile(file)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = DiscoverAdapter(context.Background(), source); err != nil {
		t.Fatal(err)
	}
	after, err := os.ReadFile(file)
	if err != nil || string(before) != string(after) {
		t.Fatal("source changed")
	}
	for _, kind := range []string{"hardlink", "symlink", "directory"} {
		t.Run(kind, func(t *testing.T) {
			source := adapterFixture(t, "prusa")
			file := filepath.Join(source.Root, "vendor", "unsafe.ini")
			switch kind {
			case "hardlink":
				err = os.Link(filepath.Join(source.Root, "vendor", source.Bundle), file)
			case "symlink":
				err = os.Symlink(filepath.Join(source.Root, "vendor", source.Bundle), file)
			case "directory":
				err = os.Mkdir(file, 0700)
			}
			if err != nil {
				if kind == "symlink" {
					t.Skip("synthetic symlink fixture unavailable")
				}
				t.Fatal(err)
			}
			if names, err := ListAdapterBundles(context.Background(), "prusa", source.Root); names != nil || err == nil {
				t.Fatal("unsafe INI index accepted")
			}
			source.Bundle = "unsafe.ini"
			if d, err := DiscoverAdapter(context.Background(), source); d != nil || err == nil {
				t.Fatal("unsafe INI opened")
			}
		})
	}
}

func TestOrcaFilamentOnlyBundleNeverReadsReferences(t *testing.T) {
	source := adapterFixture(t, "orca")
	file := filepath.Join(source.Root, "system", source.Bundle)
	if err := os.WriteFile(file, []byte(`{"name":"OrcaFilamentLibrary","version":"1.2.3.4","filament_list":[{"name":"private","sub_path":"../../private.json"}]}`), 0600); err != nil {
		t.Fatal(err)
	}
	discovery, err := DiscoverAdapter(context.Background(), source)
	if err != nil || len(discovery.Selections) != 0 {
		t.Fatal(discovery, err)
	}
	if _, err = ParseBambuManifest(context.Background(), []byte(`{"name":"Other","version":"1.2.3.4","machine_list":[]}`)); err == nil {
		t.Fatal("Orca support weakened Bambu discriminator")
	}
}
