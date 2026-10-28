//go:build makersvault_profile_sources

package printerpreset

import (
	"bytes"
	"context"
	"crypto/sha256"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"testing"
)

func capturedProfile(t *testing.T, root, name string) *bytes.Reader {
	t.Helper()
	expected := map[string]string{
		"bambu-base.json":   "26ef8ee697849323e67d8e1a9026c175cebe3397e38c5091dddb5cd3fc52e94c",
		"bambu-common.json": "2ca207f457c1f9b3eb25a1801adb2eaa8ddc5620f5a8945abb51a3fcddab5e47",
		"bambu-child.json":  "ce54a60c2b4677f6f64286e26967f133e2b54a91e2375cb5923940071ddee526",
		"orca-base.json":    "cdcaa5e5061934a9b960c94e203cc7d1e3b869a407182644f2dda9fdcbf5c2b3",
		"orca-common.json":  "e90597a202d5461a2f8636a06c35409cffc79a2c1991bb726c6e465e9a0bd26c",
		"orca-child.json":   "3e72ef1682406940986edb1ebd7d3b2c99afe59789b9c9389ffbdf6831e07b6a",
		"prusa-bundle.ini":  "a6155d92471d3b0ae11bed051bb04a4c1157fd6b05fef22416eafd12bce9c839",
	}
	file, err := os.Open(filepath.Join(root, name))
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, MaxFileBytes+1))
	if err != nil || len(data) > MaxFileBytes || fmt.Sprintf("%x", sha256.Sum256(data)) != expected[name] {
		t.Fatal("captured public source hash/size mismatch")
	}
	return bytes.NewReader(data)
}

// Explicit offline qualification only: the operator supplies independently
// captured, hash-recorded public source bytes. This test never downloads, executes
// vendor code, reads an installed profile root or qualifies a slicer binary.
func TestPinnedPublicProfileSources(t *testing.T) {
	root := os.Getenv("MAKERSVAULT_PUBLIC_PROFILE_FIXTURES")
	if root == "" {
		t.Fatal("explicit captured-source directory required")
	}
	for _, adapter := range []string{"bambu", "orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			var result Candidate
			var err error
			if adapter == "prusa" {
				c := NewPrusa(context.Background())
				file := capturedProfile(t, root, "prusa-bundle.ini")
				if err = c.AddBundle(Source{Namespace: "public", Kind: System}, file); err != nil {
					t.Fatal(err)
				}
				if _, err = c.Selections("public"); err != nil {
					t.Fatal(err)
				}
				result, err = c.Resolve("public", System, "Original Prusa MK4S 0.4 nozzle")
				if err == nil && (result.Height == nil || *result.Height != 220 || len(result.Bed) != 4 || result.Bed[2] != (Point{250, 210})) {
					t.Fatalf("Prusa expected layout differs: %+v", result)
				}
			} else {
				c := NewBambu(context.Background())
				if adapter == "orca" {
					c = NewOrca(context.Background())
				}
				for _, suffix := range []string{"base", "common", "child"} {
					file := capturedProfile(t, root, adapter+"-"+suffix+".json")
					err = c.Add(Source{Namespace: "public", Kind: System}, file)
					if err != nil {
						t.Fatal(err)
					}
				}
				result, err = c.Resolve("public", System, "Bambu Lab P1S 0.4 nozzle")
				if err == nil && (result.Height == nil || *result.Height != 250 || len(result.Bed) != 4 || result.Bed[2] != (Point{256, 256}) || len(result.Exclusions) != 1 || result.Exclusions[0][2] != (Point{18, 28})) {
					t.Fatalf("JSON adapter expected layout differs: %+v", result)
				}
			}
			if err != nil || !result.Complete() || result.AdapterID != adapter || *result.Nozzle != 0.4 {
				t.Fatalf("public-source projection failed: %v %+v", err, result)
			}
		})
	}
}
