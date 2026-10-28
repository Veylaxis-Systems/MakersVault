package presetworker

import (
	"context"
	"testing"

	"makersvault/slicer-bridge/internal/presetfiles"
)

func TestAdapterLocationHintsAreUnobservedAndExact(t *testing.T) {
	for _, platform := range []string{"linux", "windows"} {
		base, separator := "/synthetic/config", "/"
		if platform == "windows" {
			base, separator = `C:\synthetic\config`, `\`
		}
		hints := presetfiles.LocationHints{Platform: platform, ConfigHome: base, RoamingAppData: base}
		bambu, err := presetfiles.PlanBambuLocations(hints)
		if err != nil {
			t.Fatal(err)
		}
		for adapter, name := range map[string]string{"orca": "OrcaSlicer", "prusa": "PrusaSlicer"} {
			locations, err := adapterLocations(platform, adapter, bambu)
			if err != nil || len(locations) != 1 || locations[0].ID != name || locations[0].DataRoot != base+separator+name {
				t.Fatal(locations, err)
			}
			for _, invalid := range [][]presetfiles.BambuLocation{nil, bambu[:1], {{ID: "custom", DataRoot: bambu[0].DataRoot}, bambu[1], bambu[2]}, {bambu[0], bambu[0], bambu[2]}} {
				if got, err := adapterLocations(platform, adapter, invalid); got != nil || err == nil {
					t.Fatal("invalid hint plan accepted")
				}
			}
		}
	}
	if got, err := NativeAdapterLocations(context.Background(), "unknown"); got != nil || err != Code("worker_request_invalid") {
		t.Fatal("unknown adapter reached native provider")
	}
}
