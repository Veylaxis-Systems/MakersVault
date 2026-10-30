//go:build makersvault_native_qualification

// Separately built qualification tool, never a shipping bridge or installer.
// Run only with explicit permission to read the current user's system presets.
package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/signal"
	"runtime"
	"strings"
	"time"

	"makersvault/slicer-bridge/internal/presetfiles"
	"makersvault/slicer-bridge/internal/presetworker"
	"makersvault/slicer-bridge/internal/printerpreset"
)

var sourceRevision = "unrecorded"

const inspectArgument = "--inspect-installed-system-presets"

type adapterReceipt struct {
	Adapter          string `json:"adapter"`
	Outcome          string `json:"outcome"`
	CompletedBundles int    `json:"completed_bundles"`
	Projected        int    `json:"projected"`
	GeometryComplete int    `json:"geometry_complete"`
	NeedsReview      int    `json:"needs_review"`
	ProjectionSHA256 string `json:"projection_sha256,omitempty"`
}

type receipt struct {
	SchemaVersion  int              `json:"schema_version"`
	Scope          string           `json:"scope"`
	SourceRevision string           `json:"source_revision"`
	OS             string           `json:"os"`
	Architecture   string           `json:"architecture"`
	GoVersion      string           `json:"go_version"`
	Adapters       []adapterReceipt `json:"adapters"`
	GateQualified  bool             `json:"gate_qualified"`
}

type backend struct {
	locations func(context.Context, string) ([]presetfiles.BambuLocation, error)
	run       func(context.Context, presetworker.Request) (presetworker.Response, error)
}

// Even errors from an injected backend may never disclose a path or source value.
func outcome(err error) string {
	switch err {
	case presetworker.Code("source_unavailable"):
		return "standard_system_source_unavailable"
	case presetworker.Code("source_unsafe"):
		return "source_unsafe"
	case presetworker.Code("source_changed"):
		return "source_changed"
	case presetworker.Code("worker_timeout"), presetworker.Code("cancelled"), context.Canceled, context.DeadlineExceeded:
		return "cancelled_or_timed_out"
	default:
		// Named diagnostics only, never an arbitrary error or source value. Keep
		// the worker's refusal intact; this is not a permissive reader fallback.
		if code, ok := err.(presetworker.Code); ok {
			for _, known := range strings.Fields(`source_path_invalid source_selection_invalid
				source_filesystem_unsupported source_boundary_unavailable source_platform_unsupported
				source_entry_limit_exceeded source_file_limit_exceeded source_ambiguous_filename
				source_time_budget_exceeded source_cancelled file_bytes_exceeded total_bytes_exceeded
				file_count_exceeded missing_parent ambiguous_parent ambiguous_identity inheritance_cycle
				inheritance_depth_exceeded not_selectable preset_not_found catalog_incomplete
				worker_source_rejected worker_request_invalid worker_request_limit worker_response_limit
				worker_response_invalid worker_unavailable worker_busy manifest_invalid manifest_unsupported
				manifest_bytes_exceeded manifest_structure_limit manifest_entry_limit manifest_selection_invalid
				manifest_identity_mismatch invalid_instantiation invalid_machine_identity invalid_identity_field
				source_kind_mismatch unsupported_source_schema unsupported_include unsupported_user_version
				source_hint_unavailable invalid_ini ini_budget_exceeded invalid_ini_section ambiguous_ini_section
				invalid_ini_field unsupported_source_geometry unsupported_bundle_version no_printer_presets
				invalid_inheritance preset_count_exceeded`) {
				if string(code) == known {
					return "reader_refused_" + known
				}
			}
		}
		return "reader_refused"
	}
}

func inspect(ctx context.Context, adapter string, b backend) adapterReceipt {
	r := adapterReceipt{Adapter: adapter}
	locations, err := b.locations(ctx, adapter)
	if err != nil {
		r.Outcome = outcome(err)
		return r
	}
	// Exactly the ordinary stable location. Never probe Beta/Internal, custom,
	// portable, other users, installation roots, account settings or user presets.
	expected := map[string]string{"bambu": "BambuStudio", "orca": "OrcaSlicer", "prusa": "PrusaSlicer"}[adapter]
	if expected == "" || len(locations) == 0 || locations[0].ID != expected {
		r.Outcome = "location_hint_invalid"
		return r
	}
	root := locations[0].DataRoot
	bundles := []string{""}
	if adapter != "bambu" {
		response, err := b.run(ctx, presetworker.Request{AdapterID: adapter, Operation: "adapter-bundles", Root: root})
		if err != nil {
			r.Outcome = outcome(err)
			return r
		}
		bundles = response.Names
	}
	// Qualification-specific total limits supplement the per-worker limits. A
	// refusal is recorded, not hidden by selecting the first N entries.
	if len(bundles) == 0 || len(bundles) > 32 {
		r.Outcome = "bundle_count_outside_qualification_limit"
		return r
	}
	digest := sha256.New()
	for _, bundle := range bundles {
		req := presetworker.Request{Operation: "discover", Root: root}
		if adapter != "bambu" {
			req.AdapterID, req.Bundle, req.Operation = adapter, bundle, "adapter-discover"
		}
		response, err := b.run(ctx, req)
		if err != nil {
			r.Outcome = outcome(err)
			return r
		}
		var picks []printerpreset.Selection
		if adapter == "bambu" && response.Discovery != nil {
			picks = response.Discovery.Selections
		} else if adapter != "bambu" && response.AdapterDiscovery != nil {
			picks = response.AdapterDiscovery.Selections
		} else {
			r.Outcome = "reader_response_invalid"
			return r
		}
		if len(picks)+r.Projected > 1000 {
			r.Outcome = "preset_count_outside_qualification_limit"
			return r
		}
		for _, pick := range picks {
			if pick.Kind != printerpreset.System {
				r.Outcome = "unexpected_user_preset_refused"
				return r
			}
		}
		req.Operation = "select"
		if adapter != "bambu" {
			req.Operation = "adapter-select"
		}
		for start := 0; start < len(picks); start += presetworker.MaxSelected {
			req.Picks = picks[start:min(start+presetworker.MaxSelected, len(picks))]
			response, err = b.run(ctx, req)
			if err != nil {
				r.Outcome = outcome(err)
				return r
			}
			if len(response.Candidates) != len(req.Picks) {
				r.Outcome = "reader_response_invalid"
				return r
			}
			for _, candidate := range response.Candidates {
				if candidate.Source.Kind != printerpreset.System || candidate.AdapterID != adapter {
					r.Outcome = "reader_response_invalid"
					return r
				}
				if err := json.NewEncoder(digest).Encode(candidate); err != nil {
					r.Outcome = "reader_response_invalid"
					return r
				}
				r.Projected++
				if candidate.Complete() {
					r.GeometryComplete++
				} else {
					r.NeedsReview++
				}
			}
		}
		r.CompletedBundles++
	}
	r.Outcome = "system_presets_projected"
	r.ProjectionSHA256 = hex.EncodeToString(digest.Sum(nil))
	return r
}

func command(args []string, out io.Writer, platform string, b backend) int {
	if len(args) != 1 || args[0] != inspectArgument {
		fmt.Fprintln(out, "Qualification only. Explicit permission is required for --inspect-installed-system-presets. No UI, user presets or installation changes.")
		return 2
	}
	if platform != "windows" {
		fmt.Fprintln(out, "This installed-source qualification is scoped to Windows only.")
		return 2
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt)
	defer cancel()
	ctx, stop := context.WithTimeout(ctx, 3*time.Minute)
	defer stop()
	r := receipt{SchemaVersion: 1, Scope: "read-only-standard-system-printer-presets", SourceRevision: sourceRevision,
		OS: platform, Architecture: runtime.GOARCH, GoVersion: runtime.Version()}
	for _, adapter := range []string{"bambu", "orca", "prusa"} {
		r.Adapters = append(r.Adapters, inspect(ctx, adapter, b))
	}
	if json.NewEncoder(out).Encode(r) != nil {
		return 1
	}
	// An observation receipt is not qualification, even if all reads succeeded.
	return 0
}

func main() {
	// Only this separately tagged tool has the private file-worker dispatch.
	// A local private pipe is not an authentication or OS sandbox boundary.
	if len(os.Args) == 2 && os.Args[1] == presetworker.Argument {
		os.Exit(presetworker.Serve(os.Stdin, os.Stdout))
	}
	os.Exit(command(os.Args[1:], os.Stdout, runtime.GOOS, backend{presetworker.NativeAdapterLocations, presetworker.Run}))
}
