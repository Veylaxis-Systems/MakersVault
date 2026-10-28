package presetworker

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"

	"makersvault/slicer-bridge/internal/presetfiles"
	"makersvault/slicer-bridge/internal/printerpreset"
)

func TestWorkerIndependentAdapters(t *testing.T) {
	if runtime.GOOS != "linux" && runtime.GOOS != "windows" {
		t.Skip("Windows/Linux readers only")
	}
	for _, adapter := range []string{"orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			root := t.TempDir()
			bundle := "Fixture.ini"
			write := func(name string, data []byte) {
				t.Helper()
				name = filepath.Join(root, name)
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
				bundle = "Fixture.json"
				write("system/Fixture.json", []byte(`{"name":"Fixture","version":"1.2.3.4","machine_list":[{"name":"Fixture Orca base","sub_path":"machine/base.json"},{"name":"Fixture Orca 0.6","sub_path":"machine/child.json"}]}`))
				write("system/Fixture/machine/base.json", fixture("orca-base.json"))
				write("system/Fixture/machine/child.json", fixture("orca-child.json"))
			} else {
				write("vendor/Fixture.ini", fixture("prusa-bundle.ini"))
			}
			request := Request{Operation: "adapter-bundles", AdapterID: adapter, Root: root}
			result, err := Run(context.Background(), request)
			if err != nil || !reflect.DeepEqual(result.Names, []string{bundle}) {
				t.Fatal(result, err)
			}
			request.Operation = "adapter-discover"
			request.Bundle = bundle
			result, err = Run(context.Background(), request)
			if err != nil || result.AdapterDiscovery == nil || !result.AdapterDiscovery.Validate(adapter, false) || len(result.AdapterDiscovery.Selections) != 1 {
				t.Fatal(result, err)
			}
			request.Operation = "adapter-select"
			request.Picks = result.AdapterDiscovery.Selections
			result, err = Run(context.Background(), request)
			if err != nil || len(result.Candidates) != 1 || !result.Candidates[0].Complete() || result.Candidates[0].AdapterID != adapter {
				t.Fatal(result, err)
			}
			data, _ := json.Marshal(result)
			if strings.Contains(string(data), root) || strings.Contains(string(data), "fixture-private") || strings.Contains(string(data), bundle) {
				t.Fatal("private data escaped")
			}
		})
	}
}

func TestAdapterWorkerAuthorityAndFraming(t *testing.T) {
	for _, request := range []Request{
		{Operation: "discover", AdapterID: "orca", Root: "/local"},
		{Operation: "adapter-bundles", AdapterID: "bambu", Root: "/local"},
		{Operation: "adapter-bundles", AdapterID: "orca", Root: "/local", Bundle: "A.json"},
		{Operation: "adapter-discover", AdapterID: "orca", Root: "/local", Bundle: "../escape.json"},
		{Operation: "adapter-discover", AdapterID: "prusa", Root: "/local", Bundle: "A.ini", Account: "arbitrary"},
		{Operation: "adapter-select", AdapterID: "orca", Root: "/local", Bundle: "A.json"},
		{Operation: "adapter-select", AdapterID: "orca", Root: "/local", Bundle: "A.json", Picks: make([]Pick, MaxSelected+1)},
	} {
		if _, _, err := marshalRequest(request); err == nil {
			t.Fatal("cross-operation authority accepted")
		}
	}
	public, _ := json.Marshal(Request{Operation: "adapter-discover", AdapterID: "orca", Root: "/private", Bundle: "private.json", Account: "private"})
	if string(public) != "{}" {
		t.Fatal("public request serializes file authority")
	}
	d := &presetfiles.AdapterDiscovery{AdapterID: "orca", Selections: []printerpreset.Selection{}}
	request := wireRequest{Version: 1, Operation: "adapter-discover", AdapterID: "orca", Root: "/local", Bundle: "A.json"}
	for _, response := range []envelope{
		{Version: 1, Response: Response{AdapterDiscovery: d, Names: []string{"A.json"}}},
		{Version: 1, Response: Response{AdapterDiscovery: d, Accounts: &presetfiles.AccountChoices{Names: []string{}}}},
		{Version: 1, Code: "source_unavailable", Response: Response{AdapterDiscovery: d}},
		{Version: 1, Response: Response{AdapterDiscovery: &presetfiles.AdapterDiscovery{AdapterID: "prusa", Selections: []printerpreset.Selection{}}}},
	} {
		data, _ := json.Marshal(response)
		if _, err := decodeResponse(data, request); err != Code("worker_response_invalid") {
			t.Fatal("mixed/wrong adapter frame accepted", err)
		}
	}
	data, _ := json.Marshal(envelope{Version: 1, Response: Response{AdapterDiscovery: d}})
	if _, err := decodeResponse(data, wireRequest{Version: 1, Operation: "discover"}); err != Code("worker_response_invalid") {
		t.Fatal("new response accepted for old operation")
	}
	request.Operation = "adapter-select"
	request.Picks = []Pick{{Kind: printerpreset.System, Name: "Fixture"}}
	for _, adapter := range []string{"bambu", "prusa"} {
		candidate := printerpreset.Candidate{SchemaVersion: 1, AdapterID: adapter, ParserVersion: adapter + "-projection-1", Source: printerpreset.Identity{Kind: printerpreset.System, Name: "Fixture"}, Fingerprint: strings.Repeat("a", 64)}
		data, _ := json.Marshal(envelope{Version: 1, Response: Response{Candidates: []printerpreset.Candidate{candidate}}})
		if _, err := decodeResponse(data, request); err != Code("worker_response_invalid") {
			t.Fatal("wrong adapter candidate accepted")
		}
	}
}
