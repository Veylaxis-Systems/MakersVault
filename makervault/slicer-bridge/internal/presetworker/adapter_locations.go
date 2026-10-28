package presetworker

import (
	"context"
	"runtime"
	"strings"

	"makersvault/slicer-bridge/internal/presetfiles"
)

// NativeAdapterLocations reuses the existing bounded current-user base lookup,
// not any Bambu profile content. The returned locations are unobserved hints,
// never an installation/version claim or an automatically selected root.
func NativeAdapterLocations(ctx context.Context, adapter string) ([]presetfiles.BambuLocation, error) {
	if adapter != "bambu" && adapter != "orca" && adapter != "prusa" {
		return nil, Code("worker_request_invalid")
	}
	locations, err := NativeLocations(ctx)
	if err != nil || adapter == "bambu" {
		return locations, err
	}
	return adapterLocations(runtime.GOOS, adapter, locations)
}

func adapterLocations(platform, adapter string, locations []presetfiles.BambuLocation) ([]presetfiles.BambuLocation, error) {
	name := map[string]string{"orca": "OrcaSlicer", "prusa": "PrusaSlicer"}[adapter]
	if name == "" || len(locations) != 3 || locations[0].ID != "BambuStudio" {
		return nil, Code("worker_response_invalid")
	}
	separator := "/"
	if platform == "windows" {
		separator = `\`
	}
	base := strings.TrimSuffix(locations[0].DataRoot, separator+"BambuStudio")
	if base == locations[0].DataRoot {
		return nil, Code("worker_response_invalid")
	}
	hints := presetfiles.LocationHints{Platform: platform, RoamingAppData: base, ConfigHome: base}
	expected, err := presetfiles.PlanBambuLocations(hints)
	if err != nil {
		return nil, Code("worker_response_invalid")
	}
	for i, location := range locations {
		if location != expected[i] {
			return nil, Code("worker_response_invalid")
		}
	}
	root := base + separator + name
	if _, err := presetfiles.PlanBambuLocations(presetfiles.LocationHints{Platform: platform, CustomDataRoot: root}); err != nil {
		return nil, Code("worker_response_invalid")
	}
	// Portable/Flatpak/custom/channel-specific locations require local selection;
	// never probe sibling directories or guess a selected installation.
	return []presetfiles.BambuLocation{{ID: name, DataRoot: root}}, nil
}
