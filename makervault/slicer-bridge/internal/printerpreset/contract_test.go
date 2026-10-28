package printerpreset

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

func TestAPIWireGolden(t *testing.T) {
	for _, adapter := range []string{"bambu", "orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			var projection Candidate
			var err error
			switch adapter {
			case "bambu":
				projection = resolve(t, fixture(t), "Fixture P1S 0.4")
			case "orca":
				projection, err = orcaFixture(t).Resolve("fixture", System, "Fixture Orca 0.6")
			case "prusa":
				projection, err = prusaFixture(t).Resolve("fixture", System, "Fixture Prusa 0.4")
			}
			if err != nil {
				t.Fatal(err)
			}
			// The optional bridge fingerprint is separately checked against exact Go
			// encoding by TestInheritedProjectionAndPrivacy. The server assigns its own
			// digest to the complete submitted preview and stored immutable snapshot.
			projection.Fingerprint = ""
			data, err := json.Marshal(projection)
			if err != nil {
				t.Fatal(err)
			}
			golden, err := os.ReadFile("testdata/preset-" + adapter + "-v1.json")
			if err != nil {
				t.Fatal(err)
			}
			var got, want any
			if json.Unmarshal(data, &got) != nil || json.Unmarshal(golden, &want) != nil || !reflect.DeepEqual(got, want) {
				t.Fatal("API wire fixture differs from the actual adapter projection")
			}
		})
	}
}
