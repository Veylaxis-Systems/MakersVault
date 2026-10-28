package presetimport

import (
	"context"
	"crypto/sha256"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

const requestID = "a110b286-106e-48e5-9f42-eef370d09062"

func fixtureRequest(t *testing.T, origin, adapter string) Request {
	t.Helper()
	r, err := Parse("makersvault-open://import-presets?" + url.Values{"v": {"1"}, "endpoint": {origin + "/api/preset-imports/" + requestID}, "adapter": {adapter}, "capability": {strings.Repeat("a", 64)}}.Encode())
	if err != nil {
		t.Fatal(err)
	}
	return r
}
func candidate(t *testing.T, adapter string) []byte {
	t.Helper()
	b, err := os.ReadFile(filepath.Join("../printerpreset/testdata", "preset-"+adapter+"-v1.json"))
	if err != nil {
		t.Fatal(err)
	}
	return append(append([]byte{'['}, b...), ']')
}

type remote struct {
	mu                                sync.Mutex
	adapter, origin, state, challenge string
	fault                             string
	expires                           int64
	claims, statuses, submits         int
	bytes                             []byte
	t                                 *testing.T
}

func (r *remote) code() string {
	b := sha256.Sum256([]byte(requestID + "\x00" + r.challenge))
	s := strings.ToUpper(hex.EncodeToString(b[:])[:12])
	return s[:4] + "-" + s[4:8] + "-" + s[8:]
}
func (r *remote) ServeHTTP(w http.ResponseWriter, q *http.Request) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if q.Header.Get("Authorization") != "Bearer "+strings.Repeat("a", 64) || q.Header.Get("X-MakersVault-Origin") != r.origin || q.Header.Get("Cookie") != "" {
		r.t.Error("wrong scoped headers")
	}
	w.Header().Set("Content-Type", "application/json")
	// Cookie must never be replayed by this scoped client.
	w.Header().Set("Set-Cookie", "session=FORBIDDEN; Secure")
	switch q.URL.Path {
	case "/api/preset-imports/" + requestID + "/claim":
		r.claims++
		if q.Method != "POST" || q.Header.Get("X-MakersVault-Verifier") != "" {
			r.t.Error("claim authority widened")
		}
		var body struct {
			SchemaVersion int    `json:"schema_version"`
			AdapterID     string `json:"adapter_id"`
			Challenge     string `json:"challenge"`
		}
		if json.NewDecoder(q.Body).Decode(&body) != nil || body.SchemaVersion != 1 || body.AdapterID != r.adapter || !secret.MatchString(body.Challenge) {
			r.t.Error("bad claim")
		}
		if r.challenge != "" && r.challenge != body.Challenge {
			r.t.Error("retry changed claimant")
		}
		r.challenge = body.Challenge
	case "/api/preset-imports/" + requestID + "/bridge-status":
		r.statuses++
		if q.Method != "GET" {
			r.t.Error("wrong status method")
		}
	case "/api/preset-imports/" + requestID + "/submit":
		r.submits++
		if q.Method != "POST" {
			r.t.Error("wrong submit method")
		}
		r.bytes, _ = io.ReadAll(q.Body)
		if r.state != "approved" && r.state != "staged" {
			r.t.Error("unapproved submission")
		}
		r.state = "staged"
	default:
		r.t.Error("unexpected endpoint")
		w.WriteHeader(404)
		return
	}
	if !strings.HasSuffix(q.URL.Path, "/claim") {
		b := sha256.Sum256([]byte(q.Header.Get("X-MakersVault-Verifier")))
		if hex.EncodeToString(b[:]) != r.challenge {
			r.t.Error("verifier mismatch")
		}
	}
	if strings.HasSuffix(q.URL.Path, "/submit") {
		json.NewEncoder(w).Encode(Receipt{requestID, r.state, strings.Repeat("b", 64)})
		return
	}
	status := Status{requestID, r.state, r.adapter, r.origin, r.expires, r.code()}
	switch r.fault {
	case "expiry":
		status.ExpiresAt = time.Now().Add(-time.Second).Unix()
	case "extended":
		status.ExpiresAt += 30
	case "adapter":
		status.AdapterID = "prusa"
	case "origin":
		status.Origin = "https://foreign.example"
	case "code":
		status.MatchingCode = "0000-0000-0000"
	}
	json.NewEncoder(w).Encode(status)
}
func clientFixture(t *testing.T, adapter string) (*Client, *remote) {
	t.Helper()
	remote := &remote{adapter: adapter, state: "claimed", expires: time.Now().Add(time.Minute).Unix(), t: t}
	server := httptest.NewTLSServer(remote)
	t.Cleanup(server.Close)
	remote.origin = server.URL
	client, err := New(context.Background(), fixtureRequest(t, server.URL, adapter))
	if err != nil {
		t.Fatal(err)
	}
	pool := x509.NewCertPool()
	pool.AddCert(server.Certificate())
	client.transport.TLSClientConfig.RootCAs = pool
	t.Cleanup(client.Close)
	return client, remote
}
func TestScopedClaimApprovalAndExactSubmission(t *testing.T) {
	for _, adapter := range []string{"bambu", "orca", "prusa"} {
		t.Run(adapter, func(t *testing.T) {
			c, r := clientFixture(t, adapter)
			if r.claims != 0 {
				t.Fatal("constructor made request")
			}
			if _, err := c.Submit(context.Background(), candidate(t, adapter)); err != Code("preset_import_not_claimed") {
				t.Fatal(err)
			}
			s, err := c.Claim(context.Background())
			if err != nil || s.MatchingCode != c.MatchingCode() {
				t.Fatal(err)
			}
			if _, err := c.Claim(context.Background()); err != nil {
				t.Fatal("claim retry failed", err)
			}
			if _, err := c.Submit(context.Background(), candidate(t, adapter)); err != Code("preset_import_not_approved") {
				t.Fatal(err)
			}
			r.mu.Lock()
			r.state = "approved"
			r.mu.Unlock()
			bytes := candidate(t, adapter)
			receipt, err := c.Submit(context.Background(), bytes)
			if err != nil || receipt.State != "staged" {
				t.Fatal(err)
			}
			if _, err := c.Submit(context.Background(), bytes); err != nil {
				t.Fatal("identical retry failed", err)
			}
			if _, err := c.Submit(context.Background(), append(bytes, ' ')); err != Code("preset_import_replay_mismatch") {
				t.Fatal("changed bytes replayed", err)
			}
			r.mu.Lock()
			defer r.mu.Unlock()
			if string(r.bytes) != `{"schema_version":1,"presets":`+string(bytes)+`}` || r.submits != 2 || r.claims != 2 {
				t.Fatal("review bytes or request count changed")
			}
		})
	}
}
func TestScopedStatusBindingAndRevocation(t *testing.T) {
	for _, fault := range []string{"cancelled", "expiry", "extended", "adapter", "origin", "code", "unclaimed-staging"} {
		t.Run(fault, func(t *testing.T) {
			c, r := clientFixture(t, "orca")
			if _, err := c.Claim(context.Background()); err != nil {
				t.Fatal(err)
			}
			r.mu.Lock()
			r.fault = fault
			switch fault {
			case "cancelled":
				r.state = "cancelled"
			case "unclaimed-staging":
				r.state = "staged"
			}
			r.mu.Unlock()
			if _, err := c.Submit(context.Background(), candidate(t, "orca")); err == nil {
				t.Fatal("bad state shared presets")
			}
			r.mu.Lock()
			defer r.mu.Unlock()
			if r.submits != 0 {
				t.Fatal("revoked submission reached server")
			}
		})
	}
}
func TestScopedTransportRefusesRedirectCookiesAndBadResponses(t *testing.T) {
	for _, fault := range []string{"redirect", "duplicate", "unknown", "case-alias", "trailing", "oversize", "encoding", "content-type", "html-error"} {
		t.Run(fault, func(t *testing.T) {
			var other atomic.Int32
			foreign := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { other.Add(1) }))
			defer foreign.Close()
			server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				w.Header().Set("Content-Type", "application/json")
				switch fault {
				case "redirect":
					http.Redirect(w, r, foreign.URL, 307)
				case "duplicate":
					io.WriteString(w, `{"state":"claimed","state":"approved"}`)
				case "unknown":
					io.WriteString(w, `{"private":"value"}`)
				case "case-alias":
					io.WriteString(w, `{"State":"claimed"}`)
				case "trailing":
					io.WriteString(w, `{} {}`)
				case "oversize":
					io.WriteString(w, strings.Repeat(" ", maxResponseBytes+1))
				case "encoding":
					w.Header().Set("Content-Encoding", "gzip")
					io.WriteString(w, `{}`)
				case "content-type":
					w.Header().Set("Content-Type", "text/plain")
					io.WriteString(w, `{}`)
				case "html-error":
					w.WriteHeader(403)
					io.WriteString(w, "PRIVATE_SECRET_PATH")
				}
			}))
			defer server.Close()
			c, err := New(context.Background(), fixtureRequest(t, server.URL, "bambu"))
			if err != nil {
				t.Fatal(err)
			}
			defer c.Close()
			pool := x509.NewCertPool()
			pool.AddCert(server.Certificate())
			pool.AddCert(foreign.Certificate())
			c.transport.TLSClientConfig.RootCAs = pool
			if c.client.Jar != nil || c.transport.Proxy != nil || !c.transport.DisableCompression {
				t.Fatal("transport inherited ambient authority")
			}
			if _, err := c.Claim(context.Background()); err == nil || strings.Contains(err.Error(), "PRIVATE") || strings.Contains(err.Error(), server.URL) {
				t.Fatal("invalid response accepted or leaked", err)
			}
			if other.Load() != 0 {
				t.Fatal("redirect followed")
			}
		})
	}
}
func TestScopedTLSAndCancellation(t *testing.T) {
	c, r := clientFixture(t, "bambu")
	c.transport.TLSClientConfig.RootCAs = x509.NewCertPool()
	if _, err := c.Claim(context.Background()); err != Code("preset_import_transport_failed") {
		t.Fatal("untrusted TLS accepted", err)
	}
	if r.claims != 0 {
		t.Fatal("untrusted server received capability")
	}
	c.Close()
	if _, err := c.Claim(context.Background()); err != Code("preset_import_closed") {
		t.Fatal("closed operation revived")
	}
	started := make(chan struct{})
	release := make(chan struct{})
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { close(started); <-release }))
	defer server.Close()
	defer close(release)
	c, err := New(context.Background(), fixtureRequest(t, server.URL, "bambu"))
	if err != nil {
		t.Fatal(err)
	}
	pool := x509.NewCertPool()
	pool.AddCert(server.Certificate())
	c.transport.TLSClientConfig.RootCAs = pool
	done := make(chan error, 1)
	go func() { _, err := c.Claim(context.Background()); done <- err }()
	<-started
	c.Close()
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("cancelled request passed")
		}
	case <-time.After(time.Second):
		t.Fatal("cancel did not interrupt HTTP")
	}
}
