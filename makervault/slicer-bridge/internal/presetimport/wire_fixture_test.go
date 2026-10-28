package presetimport

import (
	"context"
	"crypto/x509"
	"encoding/json"
	"io"
	"os"
	"testing"
	"time"
)

// Test executable only. The private parent pipe supplies synthetic API authority
// and a disposable CA; production exposes no CA override or fixture dispatch.
func TestMain(m *testing.M) {
	if len(os.Args) == 2 && os.Args[1] == "--preset-api-fixture" {
		os.Exit(serveAPIFixture())
	}
	os.Exit(m.Run())
}
func serveAPIFixture() int {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	var input struct {
		LaunchURL   string          `json:"launch_url"`
		RootCertPEM string          `json:"root_cert_pem"`
		Presets     json.RawMessage `json:"presets"`
	}
	decoder := json.NewDecoder(io.LimitReader(os.Stdin, MaxSubmissionBytes+8192))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&input) != nil {
		return 2
	}
	request, err := Parse(input.LaunchURL)
	if err != nil {
		return 2
	}
	client, err := New(ctx, request)
	if err != nil {
		return 2
	}
	defer client.Close()
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM([]byte(input.RootCertPEM)) {
		return 2
	}
	client.transport.TLSClientConfig.RootCAs = pool
	status, err := client.Claim(ctx)
	if err != nil {
		return 3
	}
	encoder := json.NewEncoder(os.Stdout)
	if encoder.Encode(struct {
		MatchingCode string `json:"matching_code"`
	}{status.MatchingCode}) != nil {
		return 3
	}
	var command string
	if decoder.Decode(&command) != nil || command != "submit-reviewed-fixture" {
		return 4
	}
	receipt, err := client.Submit(ctx, input.Presets)
	if err != nil {
		return 5
	}
	if encoder.Encode(receipt) != nil {
		return 5
	}
	return 0
}
