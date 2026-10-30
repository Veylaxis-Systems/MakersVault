//go:build makersvault_native_qualification

package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"testing"

	"makersvault/slicer-bridge/internal/presetfiles"
	"makersvault/slicer-bridge/internal/presetworker"
	"makersvault/slicer-bridge/internal/printerpreset"
)

func fixture(t *testing.T, count int, visit func(presetworker.Request)) backend {
	t.Helper()
	return backend{
		locations: func(_ context.Context, adapter string) ([]presetfiles.BambuLocation, error) {
			return []presetfiles.BambuLocation{{ID: map[string]string{"bambu": "BambuStudio", "orca": "OrcaSlicer", "prusa": "PrusaSlicer"}[adapter], DataRoot: "PRIVATE-ROOT"}}, nil
		},
		run: func(_ context.Context, req presetworker.Request) (presetworker.Response, error) {
			if req.Account != "" || len(req.Inputs) != 0 || req.Root != "PRIVATE-ROOT" {
				t.Fatal("unexpected reader authority")
			}
			if visit != nil {
				visit(req)
			}
			picks := make([]printerpreset.Selection, count)
			for i := range picks {
				picks[i] = printerpreset.Selection{Kind: printerpreset.System, Name: fmt.Sprintf("PRIVATE-LABEL-%04d", i)}
			}
			switch req.Operation {
			case "adapter-bundles":
				return presetworker.Response{Names: []string{"PRIVATE-VENDOR"}}, nil
			case "discover":
				return presetworker.Response{Discovery: &presetfiles.BambuDiscovery{Selections: picks}}, nil
			case "adapter-discover":
				return presetworker.Response{AdapterDiscovery: &presetfiles.AdapterDiscovery{Selections: picks}}, nil
			case "select", "adapter-select":
				adapter := req.AdapterID
				if adapter == "" {
					adapter = "bambu"
				}
				var result presetworker.Response
				for _, pick := range req.Picks {
					result.Candidates = append(result.Candidates, printerpreset.Candidate{AdapterID: adapter, Source: printerpreset.Identity{Kind: pick.Kind, Name: pick.Name}})
				}
				return result, nil
			default:
				t.Fatal("unexpected reader operation")
				return presetworker.Response{}, nil
			}
		},
	}
}

func TestCommandRejectsExtraAuthority(t *testing.T) {
	b := fixture(t, 1, func(presetworker.Request) { t.Fatal("invalid command read files") })
	for _, args := range [][]string{nil, {"--inspect"}, {"--ui-fixture"}, {inspectArgument, "PRIVATE-ROOT"}, {"--install"}, {inspectArgument, "https://example.invalid"}} {
		var out bytes.Buffer
		if command(args, &out, "windows", b) != 2 || strings.Contains(out.String(), "PRIVATE-ROOT") {
			t.Fatal("invalid command accepted or echoed")
		}
	}
	var out bytes.Buffer
	if command([]string{inspectArgument}, &out, "linux", b) != 2 {
		t.Fatal("unapproved platform accepted")
	}
}

func TestReceiptDoesNotDiscloseSourcesOrQualifyUI(t *testing.T) {
	var out bytes.Buffer
	if command([]string{inspectArgument}, &out, "windows", fixture(t, 2, nil)) != 0 {
		t.Fatal("observation failed")
	}
	var r receipt
	if err := json.Unmarshal(out.Bytes(), &r); err != nil || r.GateQualified || len(r.Adapters) != 3 || strings.Contains(out.String(), "PRIVATE-") {
		t.Fatal("invalid receipt, disclosure or overclaim")
	}
	for _, adapter := range r.Adapters {
		if adapter.Outcome != "system_presets_projected" || adapter.Projected != 2 || adapter.NeedsReview != 2 || adapter.GeometryComplete != 0 || len(adapter.ProjectionSHA256) != 64 {
			t.Fatal("incorrect observation")
		}
	}
}

func TestSelectionBatchesRetainWorkerLimit(t *testing.T) {
	selections := 0
	b := fixture(t, 201, func(req presetworker.Request) {
		if req.Operation == "select" {
			selections++
			if len(req.Picks) > 100 {
				t.Fatal("worker selection limit exceeded")
			}
		}
	})
	r := inspect(context.Background(), "bambu", b)
	if r.Projected != 201 || selections != 3 || r.CompletedBundles != 1 {
		t.Fatal("batching lost entries")
	}
	if other := inspect(context.Background(), "bambu", b); other.ProjectionSHA256 != r.ProjectionSHA256 {
		t.Fatal("unstable deterministic projection digest")
	}
}

func TestLimitsDoNotSilentlyTruncate(t *testing.T) {
	r := inspect(context.Background(), "bambu", fixture(t, 1001, nil))
	if r.Outcome != "preset_count_outside_qualification_limit" || r.Projected != 0 || r.ProjectionSHA256 != "" {
		t.Fatal("oversized discovery truncated")
	}
	b := fixture(t, 1, nil)
	b.run = func(context.Context, presetworker.Request) (presetworker.Response, error) {
		return presetworker.Response{Names: make([]string, 33)}, nil
	}
	r = inspect(context.Background(), "orca", b)
	if r.Outcome != "bundle_count_outside_qualification_limit" || r.ProjectionSHA256 != "" {
		t.Fatal("oversized bundle listing truncated")
	}
}

func TestErrorsAreFixedAndDoNotClaimAbsence(t *testing.T) {
	for _, test := range []struct {
		err  error
		want string
	}{{errors.New("PRIVATE-ROOT PRIVATE-ACCOUNT"), "reader_refused"}, {presetworker.Code("PRIVATE-ROOT"), "reader_refused"}, {presetworker.Code("manifest_invalid"), "reader_refused_manifest_invalid"}, {presetworker.Code("source_unavailable"), "standard_system_source_unavailable"}, {context.DeadlineExceeded, "cancelled_or_timed_out"}} {
		b := fixture(t, 1, nil)
		b.run = func(context.Context, presetworker.Request) (presetworker.Response, error) {
			return presetworker.Response{}, test.err
		}
		r := inspect(context.Background(), "bambu", b)
		if r.Outcome != test.want || r.ProjectionSHA256 != "" || r.CompletedBundles != 0 {
			t.Fatal("error disclosed or overclaimed")
		}
	}
}

func TestUnexpectedUserSourceIsRefusedBeforeSelection(t *testing.T) {
	b := fixture(t, 1, nil)
	b.run = func(_ context.Context, req presetworker.Request) (presetworker.Response, error) {
		if req.Operation != "discover" {
			t.Fatal("selected unexpected user preset")
		}
		return presetworker.Response{Discovery: &presetfiles.BambuDiscovery{Selections: []printerpreset.Selection{{Name: "PRIVATE-USER", Kind: printerpreset.User}}}}, nil
	}
	r := inspect(context.Background(), "bambu", b)
	if r.Outcome != "unexpected_user_preset_refused" || r.Projected != 0 {
		t.Fatal("user source accepted")
	}
}

func TestPartialFailureIsNotSuccessfulDigest(t *testing.T) {
	b := fixture(t, 201, nil)
	run := b.run
	selections := 0
	b.run = func(ctx context.Context, req presetworker.Request) (presetworker.Response, error) {
		if req.Operation == "select" {
			selections++
			if selections == 2 {
				return presetworker.Response{}, presetworker.Code("source_changed")
			}
		}
		return run(ctx, req)
	}
	r := inspect(context.Background(), "bambu", b)
	if r.Outcome != "source_changed" || r.CompletedBundles != 0 || r.Projected != 100 || r.ProjectionSHA256 != "" {
		t.Fatal("partial read reported complete")
	}
}
