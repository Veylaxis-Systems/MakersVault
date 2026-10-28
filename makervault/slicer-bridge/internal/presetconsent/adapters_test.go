package presetconsent

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"makersvault/slicer-bridge/internal/presetfiles"
	"makersvault/slicer-bridge/internal/presetworker"
	"makersvault/slicer-bridge/internal/printerpreset"
)

func adapterSession(t *testing.T, adapter string, run backend) *Session {
	t.Helper()
	if runtime.GOOS != "linux" && runtime.GOOS != "windows" {
		t.Skip("Windows/Linux only")
	}
	cfg := config()
	cfg.AdapterID = adapter
	cfg.CustomRoot = syntheticRoot()
	s, err := newSession(context.Background(), cfg, run)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(s.Close)
	return s
}

func adapterBackend(adapter string, calls *[]presetworker.Request) backend {
	return backend{hints: func(context.Context) ([]presetfiles.BambuLocation, error) { panic("custom root must not query hints") },
		run: func(_ context.Context, req presetworker.Request) (presetworker.Response, error) {
			*calls = append(*calls, req)
			switch req.Operation {
			case "adapter-bundles":
				ext := ".json"
				if adapter == "prusa" {
					ext = ".ini"
				}
				return presetworker.Response{Names: []string{"Chosen" + ext}}, nil
			case "accounts":
				return presetworker.Response{Accounts: &presetfiles.AccountChoices{Names: []string{"private-account"}}}, nil
			case "adapter-discover":
				return presetworker.Response{AdapterDiscovery: &presetfiles.AdapterDiscovery{AdapterID: adapter, UserIncluded: req.Account != "", Selections: []printerpreset.Selection{{Kind: printerpreset.System, Name: "Fixture"}}}}, nil
			case "adapter-select":
				return presetworker.Response{Candidates: []printerpreset.Candidate{{AdapterID: adapter, Source: printerpreset.Identity{Kind: printerpreset.System, Name: "Fixture"}}}}, nil
			}
			return presetworker.Response{}, Code("unexpected_fixture_request")
		}}
}

func TestAdapterConsentExplicitBundleAndAccount(t *testing.T) {
	for _, adapter := range []string{"orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			var calls []presetworker.Request
			s := adapterSession(t, adapter, adapterBackend(adapter, &calls))
			if s.View().AdapterName != adapterName(adapter) || len(calls) != 0 {
				t.Fatal("wrong binding or constructor scan")
			}
			act(t, s, "allow")
			act(t, s, "choose", s.View().Choices[0].ID)
			v := s.View()
			if v.Stage != "bundles" || len(calls) != 1 || calls[0].Operation != "adapter-bundles" {
				t.Fatal("preset contents read before vendor selection")
			}
			if err := s.Apply(context.Background(), Action{Revision: v.Revision, Decision: "choose", Choices: []string{v.Choices[0].Label}}); err == nil {
				t.Fatal("raw filename became authority")
			}
			h, err := NewLocalHandler(s, "127.0.0.1:43123")
			if err != nil {
				t.Fatal(err)
			}
			page := serve(h, pageRequest(h, "GET", nil)).Body.String()
			if !strings.Contains(page, "Choose one vendor bundle") || !strings.Contains(page, adapterName(adapter)) || strings.Contains(page, "checked") {
				t.Fatal("vendor consent not explicit")
			}
			act(t, s, "choose", v.Choices[0].ID)
			if s.View().Stage != "accounts" || len(s.View().Choices) != 2 {
				t.Fatal("user presets silently selected")
			}
			before := len(calls)
			act(t, s, "choose", s.View().Choices[1].ID)
			if len(calls) != before+1 || calls[len(calls)-1].Operation != "adapter-discover" || calls[len(calls)-1].Account == "" {
				t.Fatal("explicit user choice not bound")
			}
			act(t, s, "preview", s.View().Choices[0].ID)
			v = s.View()
			if v.Stage != "review" || strings.Contains(v.Preview, "private-account") || strings.Contains(v.Preview, "Chosen") {
				t.Fatal("private state leaked")
			}
			for _, req := range calls {
				if strings.HasPrefix(req.Operation, "adapter-") && req.AdapterID != adapter {
					t.Fatal("adapter changed")
				}
				if req.Operation == "adapter-discover" || req.Operation == "adapter-select" {
					if req.Bundle == "" {
						t.Fatal("bundle lost")
					}
				}
			}
			if err := s.Apply(context.Background(), Action{Revision: v.Revision, Decision: "approve", Digest: v.Digest}); err != nil {
				t.Fatal(err)
			}
			bytes, err := s.TakeApproved()
			if err != nil || string(bytes) != v.Preview {
				t.Fatal("approved bytes changed")
			}
		})
	}
}

func TestAdapterConsentRejectsMixedAndMalformedSources(t *testing.T) {
	for _, fault := range []string{"unknown-adapter", "path-bundle", "duplicate-bundle", "wrong-discovery", "wrong-candidate"} {
		t.Run(fault, func(t *testing.T) {
			var calls []presetworker.Request
			run := adapterBackend("orca", &calls)
			original := run.run
			if fault == "unknown-adapter" {
				cfg := config()
				cfg.AdapterID = "unknown"
				if s, err := newSession(context.Background(), cfg, run); s != nil || err == nil {
					t.Fatal("unknown adapter accepted")
				}
				return
			}
			run.run = func(ctx context.Context, req presetworker.Request) (presetworker.Response, error) {
				r, err := original(ctx, req)
				if req.Operation == "adapter-bundles" {
					if fault == "path-bundle" {
						r.Names = []string{"../private.json"}
					}
					if fault == "duplicate-bundle" {
						r.Names = []string{"same.json", "same.json"}
					}
				}
				if req.Operation == "adapter-discover" && fault == "wrong-discovery" {
					r.AdapterDiscovery.AdapterID = "prusa"
				}
				if req.Operation == "adapter-select" && fault == "wrong-candidate" {
					r.Candidates[0].AdapterID = "prusa"
				}
				return r, err
			}
			s := adapterSession(t, "orca", run)
			act(t, s, "allow")
			for _, decision := range []string{"choose", "choose", "choose", "preview"} {
				v := s.View()
				err := s.Apply(context.Background(), Action{Revision: v.Revision, Decision: decision, Choices: []string{v.Choices[0].ID}})
				if err != nil {
					if err != Code("consent_source_failed") || s.View().Stage != "failed" || s.View().Preview != "" {
						t.Fatal("partial review escaped")
					}
					return
				}
			}
			t.Fatal("malformed source accepted")
		})
	}
}

func TestAdapterConsentRealWorkerAuthoredLayouts(t *testing.T) {
	if runtime.GOOS != "linux" && runtime.GOOS != "windows" {
		t.Skip("Windows/Linux only")
	}
	for _, adapter := range []string{"orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			root := t.TempDir()
			write := func(name string, data []byte) {
				t.Helper()
				file := filepath.Join(root, name)
				if err := os.MkdirAll(filepath.Dir(file), 0700); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(file, data, 0600); err != nil {
					t.Fatal(err)
				}
			}
			fixture := func(name string) []byte {
				t.Helper()
				b, err := os.ReadFile(filepath.Join("../printerpreset/testdata", name))
				if err != nil {
					t.Fatal(err)
				}
				return b
			}
			if adapter == "orca" {
				write("system/Vendor.json", []byte(`{"name":"Vendor","version":"1.2.3.4","machine_list":[{"name":"Fixture Orca base","sub_path":"machine/base.json"},{"name":"Fixture Orca 0.6","sub_path":"machine/child.json"}]}`))
				write("system/Vendor/machine/base.json", fixture("orca-base.json"))
				write("system/Vendor/machine/child.json", fixture("orca-child.json"))
			} else {
				write("vendor/Vendor.ini", fixture("prusa-bundle.ini"))
			}
			cfg := config()
			cfg.AdapterID = adapter
			cfg.CustomRoot = root
			s, err := New(context.Background(), cfg)
			if err != nil {
				t.Fatal(err)
			}
			defer s.Close()
			act(t, s, "allow")
			for range 3 {
				act(t, s, "choose", s.View().Choices[0].ID)
			}
			act(t, s, "preview", s.View().Choices[0].ID)
			v := s.View()
			var candidates []printerpreset.Candidate
			if json.Unmarshal([]byte(v.Preview), &candidates) != nil || len(candidates) != 1 || candidates[0].AdapterID != adapter || !candidates[0].Complete() {
				t.Fatal("actual worker result not reviewed")
			}
			if strings.Contains(v.Preview, root) || strings.Contains(v.Preview, "fixture-private") {
				t.Fatal("private fields escaped")
			}
		})
	}
}

func TestAdapterConsentRestartClearsBundleWithoutChangingAdapter(t *testing.T) {
	var calls []presetworker.Request
	s := adapterSession(t, "prusa", adapterBackend("prusa", &calls))
	act(t, s, "allow")
	act(t, s, "choose", s.View().Choices[0].ID)
	act(t, s, "choose", s.View().Choices[0].ID)
	act(t, s, "restart")
	if s.bundle != "" || s.adapter != "prusa" || s.View().Stage != "consent" {
		t.Fatal("restart retained source authority")
	}
	cfg := config()
	cfg.AdapterID = "prusa"
	data, _ := json.Marshal(cfg)
	if string(data) != "{}" {
		t.Fatal("config serialized authority")
	}
}
