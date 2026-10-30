//go:build makersvault_profile_sources && (linux || windows) && (amd64 || arm64)

package presetfiles

import (
	"context"
	"crypto/sha256"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"testing"
)

// Explicit offline public-source qualification, not an installed-user scan.
// The operator stages the hash-recorded Bambu Studio 2.8.2.61 AppImage's index
// and referenced machine files as system/BBL.json and system/BBL/machine/.
// No vendor script, include, application or filament/process profile is executed.
func TestPinnedPublicBambuFullBundle(t *testing.T) {
	root := os.Getenv("MAKERSVAULT_PUBLIC_BAMBU_LOCATION")
	if root == "" {
		t.Fatal("explicit captured public system location required")
	}
	file, err := os.Open(filepath.Join(root, "system", "BBL.json"))
	if err != nil {
		t.Fatal("captured public index unavailable")
	}
	defer file.Close()
	index, err := io.ReadAll(io.LimitReader(file, 8<<20+1))
	if err != nil || fmt.Sprintf("%x", sha256.Sum256(index)) != "45388356d3ce39367177919082736f678f3d05e91233dac900a0f0e5add5f473" {
		t.Fatal("captured public index identity mismatch")
	}
	d, err := DiscoverBambu(context.Background(), root, "")
	if err != nil || d == nil || len(d.Selections) == 0 || d.UserIncluded {
		t.Fatal("full public machine discovery failed", err)
	}
	complete, review := 0, 0
	for start := 0; start < len(d.Selections); start += MaxSelected {
		picks := d.Selections[start:min(start+MaxSelected, len(d.Selections))]
		candidates, err := SelectBambu(context.Background(), root, "", picks)
		if err != nil || len(candidates) != len(picks) {
			t.Fatal("full public machine projection failed", err)
		}
		for _, c := range candidates {
			if c.Complete() {
				complete++
			} else {
				review++
			}
		}
	}
	t.Logf("public bundle: selectable=%d hidden=%d excluded_scripts=%d geometry_complete=%d needs_review=%d", len(d.Selections), d.HiddenMachines, d.ExcludedScripts, complete, review)
}
