package presetimport

import (
	"context"
	"encoding/json"
	"net/url"
	"strings"
	"testing"
)

func TestPresetProtocolExactScope(t *testing.T) {
	for _, origin := range []string{"https://vault.example", "https://10.0.0.2:8443", "https://[::1]:9443"} {
		for _, adapter := range []string{"bambu", "orca", "prusa"} {
			r := fixtureRequest(t, origin, adapter)
			if r.Origin() != origin || r.Adapter() != adapter {
				t.Fatal("binding changed")
			}
			b, _ := json.Marshal(r)
			if string(b) != "{}" {
				t.Fatal("serialized capability")
			}
		}
	}
	good := requestURL(fixtureRequest(t, "https://vault.example", "orca"))
	for _, raw := range []string{" " + good, good + "#", good + "#secret", strings.Replace(good, "makersvault-open:", "makersvault-slicer:", 1), strings.Replace(good, "import-presets?", "open?", 1), strings.Replace(good, "import-presets?", "import-presets/?", 1), good + "&adapter=prusa", good + "&path=/private", good + "&v=2"} {
		if _, err := Parse(raw); err == nil {
			t.Fatal("bad protocol accepted")
		}
	}
	for _, endpoint := range []string{"http://vault.example/api/preset-imports/" + requestID, "https://VAULT.example/api/preset-imports/" + requestID, "https://vault.example:443/api/preset-imports/" + requestID, "https://vault.example:08443/api/preset-imports/" + requestID, "https://vault.example./api/preset-imports/" + requestID, "https://user:secret@vault.example/api/preset-imports/" + requestID, "https://vault.example/api/preset-imports/" + requestID + "?", "https://vault.example/api/preset-imports/" + requestID + "/submit", "https://vault.example/preset-imports/" + requestID, "https://vault.example/api/preset-imports/%61" + requestID[1:]} {
		u, _ := url.Parse(good)
		q := u.Query()
		q.Set("endpoint", endpoint)
		u.RawQuery = q.Encode()
		if _, err := Parse(u.String()); err == nil {
			t.Fatal("arbitrary endpoint accepted")
		}
	}
	if c, err := New(context.Background(), Request{}); c != nil || err == nil {
		t.Fatal("unparsed request accepted")
	}
}
func TestPresetJSONRejectsDuplicateAndExcessiveStructure(t *testing.T) {
	for _, raw := range []string{`{"id":"x","id":"y"}`, `{"ID":"x"}`, `{"id":"x"} {}`, strings.Repeat("[", 18) + "0" + strings.Repeat("]", 18), string([]byte{0xff}), `{"unknown":null}`} {
		var status Status
		if decode([]byte(raw), &status) == nil {
			t.Fatal("invalid JSON accepted")
		}
	}
}
func FuzzPresetImportProtocol(f *testing.F) {
	f.Add("makersvault-open://import-presets?v=1")
	f.Add("https://not-an-action.example")
	f.Fuzz(func(t *testing.T, raw string) {
		if len(raw) > 16384 {
			return
		}
		r, err := Parse(raw)
		if err == nil {
			again, err := Parse(requestURL(r))
			if err != nil || again != r {
				t.Fatal("noncanonical request")
			}
		}
	})
}
