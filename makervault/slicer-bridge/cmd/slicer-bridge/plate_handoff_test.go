package main

import (
	"crypto/sha256"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
)

func plateQuery(adapter, origin string, data []byte) url.Values {
	identity := strings.Repeat("a", 64)
	return url.Values{"redeem": {origin + "/api/plates/handoff/redeem"}, "grant": {testGrant}, "filename": {"plate-" + identity + ".3mf"},
		"adapter": {adapter}, "role": {generatedPlateRole}, "sha256": {fmt.Sprintf("%x", sha256.Sum256(data))}, "size": {strconv.Itoa(len(data))}, "artifact": {identity}}
}

func TestGeneratedPlateProtocolStrictIdentity(t *testing.T) {
	for _, adapter := range []string{"bambu", "orca", "prusa"} {
		query := plateQuery(adapter, "https://vault.example", []byte("fixture"))
		request, err := parseProtocolRequest("makersvault-open://open?" + query.Encode())
		if err != nil || request.ExpectedSize != 7 || request.AppID != adapter || request.ExpectedSHA != query.Get("sha256") {
			t.Fatalf("valid plate refused: %v", err)
		}
	}
	patches := map[string]string{"filename": "../plate.3mf", "adapter": "cura", "role": "primary", "sha256": "bad", "size": "0", "artifact": "b"}
	for field, value := range patches {
		t.Run(field, func(t *testing.T) {
			query := plateQuery("bambu", "https://vault.example", []byte("fixture"))
			query.Set(field, value)
			if _, err := parseProtocolRequest("makersvault-open://open?" + query.Encode()); err == nil {
				t.Fatal("invalid field accepted")
			}
		})
	}
	for _, size := range []string{"+7", "07", "7.0", "-1", "268435457", "9223372036854775808"} {
		query := plateQuery("bambu", "https://vault.example", []byte("fixture"))
		query.Set("size", size)
		if _, err := parseProtocolRequest("makersvault-open://open?" + query.Encode()); err == nil {
			t.Fatal("invalid size accepted")
		}
	}
	for field := range plateQuery("bambu", "https://vault.example", []byte("fixture")) {
		query := plateQuery("bambu", "https://vault.example", []byte("fixture"))
		query.Add(field, query.Get(field))
		if _, err := parseProtocolRequest("makersvault-open://open?" + query.Encode()); err == nil {
			t.Fatal("duplicate field accepted: " + field)
		}
		query.Del(field)
		if _, err := parseProtocolRequest("makersvault-open://open?" + query.Encode()); err == nil {
			t.Fatal("missing field accepted: " + field)
		}
	}
	query := plateQuery("bambu", "https://vault.example", []byte("fixture"))
	for _, raw := range []string{"makersvault-open://user@open?" + query.Encode(), "makersvault-open://open/path?" + query.Encode(),
		"makersvault-open://open?" + query.Encode() + "#fragment", "makersvault-open://open?" + query.Encode() + "&extra=field", "makersvault-open://open?" + query.Encode() + "&bad=%zz"} {
		if _, err := parseProtocolRequest(raw); err == nil {
			t.Fatal("malformed protocol accepted")
		}
	}
}

func TestGeneratedPlateCatalogDoesNotWidenLegacyOrCustom(t *testing.T) {
	for _, adapter := range builtInAdapterCatalog {
		if err := validateAdapterManifest(adapter); err != nil {
			t.Fatal(err)
		}
		if adapterAllows(adapter, generatedPlateRole, "plate.3mf") != plateAdapter(adapter.ID) {
			t.Fatal("wrong generated plate allowlist: " + adapter.ID)
		}
		for _, filename := range []string{"plate.stl", "plate.gcode", "plate.3MF"} {
			if adapterAllows(adapter, generatedPlateRole, filename) {
				t.Fatal("widened generated plate extension")
			}
		}
	}
	_, err := customAdapterDefinition("bambu", CustomAdapterConfig{ContentRoles: []string{generatedPlateRole}}, "linux")
	if err == nil {
		t.Fatal("custom adapter claimed generated plate role")
	}
}

func TestGeneratedPlateDownloadRejectsChangedMetadataAndBytesAndCleansUp(t *testing.T) {
	for _, fault := range []string{"none", "checksum", "length", "truncated", "mime", "filename", "identity", "header-digest", "duplicate", "redirect", "missing"} {
		t.Run(fault, func(t *testing.T) {
			data := []byte("unsliced exact fixture bytes")
			query := plateQuery("orca", "http://fixture", data)
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Header.Get("Authorization") != "MakerVault-Handoff "+testGrant || r.Header.Get("X-MakerVault-Handoff-Adapter") != "orca" ||
					r.Header.Get("X-MakerVault-Handoff-Tool") != "open" || r.Header.Get("X-MakerVault-Handoff-Role") != generatedPlateRole {
					t.Error("grant headers not bound")
				}
				w.Header().Set("Content-Disposition", `attachment; filename="`+query.Get("filename")+`"`)
				w.Header().Set("Content-Type", "model/3mf")
				w.Header().Set("Content-Length", query.Get("size"))
				w.Header().Set("X-MakersVault-Content-SHA256", query.Get("sha256"))
				w.Header().Set("X-MakersVault-Plate-Identity", query.Get("artifact"))
				actual := append([]byte{}, data...)
				switch fault {
				case "checksum":
					actual[0] ^= 1
				case "length":
					w.Header().Set("Content-Length", "1")
					actual = actual[:1]
				case "truncated":
					actual = actual[:1]
				case "mime":
					w.Header().Set("Content-Type", "text/html")
				case "filename":
					w.Header().Set("Content-Disposition", `attachment; filename="../`+query.Get("filename")+`"`)
				case "identity":
					w.Header().Set("X-MakersVault-Plate-Identity", strings.Repeat("b", 64))
				case "header-digest":
					w.Header().Set("X-MakersVault-Content-SHA256", strings.Repeat("b", 64))
				case "duplicate":
					w.Header().Add("X-MakersVault-Content-SHA256", query.Get("sha256"))
				case "redirect":
					http.Redirect(w, r, "/elsewhere", http.StatusFound)
					return
				case "missing":
					w.Header().Del("X-MakersVault-Plate-Identity")
				}
				w.Write(actual)
			}))
			defer server.Close()
			query.Set("redeem", server.URL+"/api/plates/handoff/redeem")
			request, err := parseProtocolRequest("makersvault-open://open?" + query.Encode())
			if err != nil {
				t.Fatal(err)
			}
			request.Adapter, _ = builtInAdapter("orca")
			dir := t.TempDir()
			sentinel := filepath.Join(dir, query.Get("filename"))
			if err := os.WriteFile(sentinel, []byte("existing"), 0600); err != nil {
				t.Fatal(err)
			}
			path, err := downloadGrantedFile(request, Config{}, dir)
			if fault == "none" {
				if err != nil {
					t.Fatal(err)
				}
				actual, err := os.ReadFile(path)
				if err != nil || string(actual) != string(data) || path == sentinel {
					t.Fatal("exact output missing or overwritten")
				}
			} else {
				if err == nil || path != "" {
					t.Fatal("invalid download accepted")
				}
				entries, _ := os.ReadDir(dir)
				if len(entries) != 1 {
					t.Fatal("partial download leaked")
				}
			}
			prior, _ := os.ReadFile(sentinel)
			if string(prior) != "existing" {
				t.Fatal("existing file was changed")
			}
		})
	}
}
