package main

import (
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"testing"
)

// Isolated test executable only: never added to production main/CLI dispatch.
// Authority and the temporary CA arrive over stdin, not argv/logs/config files.
func TestMain(m *testing.M) {
	if handled, code := dispatchPresetHelper(os.Args[1:], os.Stdin, os.Stdout); handled {
		os.Exit(code)
	}
	if len(os.Args) == 2 && os.Args[1] == "--preset-owner-fixture" {
		os.Exit(presetOwnerFixture())
	}
	if len(os.Args) == 2 && os.Args[1] == "--plate-api-fixture" {
		os.Exit(plateWireFixture())
	}
	os.Exit(m.Run())
}

func plateWireFixture() int {
	var input struct {
		URL      string `json:"url"`
		RootCert string `json:"root_cert"`
	}
	decoder := json.NewDecoder(io.LimitReader(os.Stdin, 16385))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&input) != nil {
		return 2
	}
	request, err := parseProtocolRequest(input.URL)
	if err != nil || request.ContentRole != generatedPlateRole {
		return 2
	}
	request.Adapter, _ = builtInAdapter(request.AppID)
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM([]byte(input.RootCert)) {
		return 2
	}
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.TLSClientConfig = &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12}
	http.DefaultTransport = transport
	dir, err := os.MkdirTemp("", "mv-plate-wire-")
	if err != nil {
		return 2
	}
	defer os.RemoveAll(dir) // Only the exact directory created by this test.
	path, downloadErr := downloadGrantedFile(request, Config{MaxDownloadMB: 1}, dir)
	result := map[string]any{"accepted": downloadErr == nil}
	if downloadErr == nil {
		data, err := os.ReadFile(path)
		if err != nil {
			return 3
		}
		result["sha256"], result["bytes"] = fmt.Sprintf("%x", sha256.Sum256(data)), len(data)
	} else {
		entries, err := os.ReadDir(dir)
		if err != nil || len(entries) != 0 {
			return 3
		}
		result["partial_files"] = 0
	}
	if json.NewEncoder(os.Stdout).Encode(result) != nil {
		return 3
	}
	return 0
}
