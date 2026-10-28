package printerpreset

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

func TestAPIWireGolden(t *testing.T) {
	projection := resolve(t, fixture(t), "Fixture P1S 0.4")
	// The optional bridge fingerprint is separately checked against exact Go
	// encoding by TestInheritedProjectionAndPrivacy. The server assigns its own
	// digest to the complete submitted preview and stored immutable snapshot.
	projection.Fingerprint = ""
	data, err := json.Marshal(projection)
	if err != nil {
		t.Fatal(err)
	}
	golden, err := os.ReadFile("testdata/preset-bambu-v1.json")
	if err != nil {
		t.Fatal(err)
	}
	var got, want any
	if json.Unmarshal(data, &got) != nil || json.Unmarshal(golden, &want) != nil || !reflect.DeepEqual(got, want) {
		t.Fatal("API wire fixture differs from the actual Bambu projection")
	}
}
